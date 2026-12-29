"""Сверка: склад = eligible-юзеры (по целевому скваду). Декларативно.

Бэкбон пер-юзера (вебхук — быстрый добор сверху, добавим позже). Заводит канал
недостающим eligible-юзерам. cups-провижн медленный (~150c), поэтому делаем
это заранее в фоне, а не в момент запроса подписки. Канал, который завести не вышло,
остаётся в списке морды с причиной (mark_down), и сверка пробует его снова.

Канал того, кто больше не eligible (подписка истекла, сквад убрали, юзера отключили),
ставится на паузу: из подписки и с ноды он уходит, а доска, документ и ссылка остаются за
ним. Стал eligible снова — тот же канал возвращается, и телефон едет по прежней ссылке. Не
вернулся за pause_keep («Настройки») — канал снимается насовсем, с доской и документом.

RECONCILE_MODE:  off (по умолчанию, безопасно) | dryrun (только печать) | on
"""
from __future__ import annotations

import asyncio
import os
import time

import nodeapi
import nodes
import provisioner
import remnawave
import settings
import store
import watch

MODE = os.getenv("RECONCILE_MODE", "off")
INTERVAL = int(os.getenv("RECONCILE_INTERVAL", "600"))  # секунд между проверками
RETRY_MAX = 6 * 3600  # канал, чьи носители не создаются, пробуем всё реже, но не реже раза в это время, с
GONE_KEEP = 86400  # канал юзера, которого в Remnawave больше нет, храним не дольше, с
# Вернувшийся с паузы канал проверяем через столько, с: комнаты его носителей за это время
# могли закрыться. Меньше получаса нельзя: столько нода ждёт сама, когда cups ей отказал.
RESUME_CHECK = 2400

# Одна сверка или перезаведение канала за раз: фоновый цикл, «Сверить сейчас» и
# «Пересоздать» из веб-морды не должны заводить один и тот же канал параллельно.
LOCK = asyncio.Lock()
# Что было на последней сверке — для веб-морды. deferred — сколько каналов ждут аккаунт
# под доску (все годные на паузе между досками): заведутся на сверке после паузы.
# paused и resumed — сколько каналов встало на паузу и вернулось с неё.
STATE: dict = {"running": False, "started": None, "finished": None, "error": None, "note": None,
               "added": 0, "removed": 0, "failed": 0, "deferred": 0, "paused": 0, "resumed": 0}
_RESUMED: dict[str, float] = {}  # вернулись с паузы и ещё не проверены: {shortUuid: когда}


def mark_down(su: str, error: Exception) -> None:
    """Канал не завёлся (или снят): оставить его в списке морды с причиной — вместо ссылки.
    kind: carriers — ни один выбранный носитель не создался или не выбран ни один; wait — ждёт
    паузы аккаунтов под доску; error — остальное (нода не ответила и т.п.). Сервис носителя и
    так отказывает, поэтому после carriers каждая следующая попытка вдвое позже: от INTERVAL
    до RETRY_MAX. Остальные сверка пробует каждый раз: ждущий доску спрашивает только свой пул."""
    now, want = int(time.time()), settings.carriers_for(su)
    if isinstance(error, provisioner.NoCarriers):
        was = store.down().get(su) or {}
        tries = was["tries"] + 1 if was.get("kind") == "carriers" and was["want"] == want else 1
        pause = min(INTERVAL * 2 ** min(tries - 1, 10), RETRY_MAX)
        store.set_down(su, "carriers", str(error), want, tries, now + pause)
    elif isinstance(error, provisioner.Deferred):
        store.set_down(su, "wait", str(error), want, 1, now + error.wait)
    else:
        store.set_down(su, "error", str(error) or type(error).__name__, want, 1, now)


def _due(su: str, rec: dict | None, force: bool) -> bool:
    """Заводить ли канал на этой сверке. rec — чем кончилась прошлая попытка (store.down)."""
    if rec is None:
        return True
    if not provisioner.chosen(su):
        return False  # носители выключены нарочно — ждём, пока включат
    return (force or rec["kind"] != "carriers" or settings.carriers_for(su) != rec["want"]
            or time.time() >= rec["next_try"])


def next_try(su: str, rec: dict) -> int | None:
    """Около какого времени сверка попробует завести канал снова (unix-время); None — сама не
    станет: сверка выключена или каналу не выбрано ни одного носителя."""
    if MODE != "on" or not provisioner.chosen(su):
        return None
    now = time.time()
    at = max(now, (STATE["finished"] or now) + INTERVAL)  # ближайшая сверка
    late = rec["next_try"] - at if settings.carriers_for(su) == rec["want"] else 0
    return int(at + -(-late // INTERVAL) * INTERVAL if late > 0 else at)


async def reconcile_once(force: bool = False) -> None:
    """Одна сверка. force («Сверить сейчас») — заводить и те каналы, чья пауза между попытками
    ещё не прошла."""
    if MODE == "off":
        return
    async with LOCK:
        STATE.update(running=True, started=time.time(), error=None, note=None, added=0, removed=0, failed=0,
                     deferred=0, paused=0, resumed=0)
        try:
            await _reconcile(force)
        except Exception as error:
            STATE["error"] = str(error)
            raise
        finally:
            STATE.update(running=False, finished=time.time())


def delete_at(rec: dict) -> int | None:
    """Когда канал на паузе снимется насовсем (unix-время); None — юзеру он снова положен и
    ждёт только возврата. rec — из store.paused()."""
    if not rec["why"]:
        return None
    end = rec["since"] + settings.knob("pause_keep")
    return min(end, rec["why_since"] + GONE_KEEP) if rec["why"] == remnawave.GONE else end


async def drop(su: str) -> None:
    """Снять канал насовсем: с ноды, из списка, а доску и документ — с аккаунта (cleanup)."""
    if su in store.keys() or su in store.paused() or nodes.bound(su) is not None:
        await provisioner.deprovision(su)  # иначе снимать нечего — только строку из списка
    store.delete(su)


async def _pause(su: str, why: str, rec: dict | None) -> None:
    """Юзеру канал не положен (why — почему, remnawave.WHY): на паузу; на ней и так (rec — из
    store.paused()) — доснять с ноды, если она молчала, а простоял своё — снять насовсем."""
    fresh = rec is None
    if fresh:
        store.pause(su, why)  # с этой строки в подписке его нет, даже если нода молчит
    else:
        store.set_paused(su, why, rec["error"])
    rec = store.paused()[su]
    if time.time() >= delete_at(rec):
        await drop(su)
        STATE["removed"] += 1
        print(f"[reconcile] - {su}: {remnawave.WHY[why]}", flush=True)
        return
    if fresh:
        STATE["paused"] += 1
        print(f"[reconcile] пауза {su}: {remnawave.WHY[why]}", flush=True)
    if fresh or rec["error"] or nodes.bound(su) is not None:
        await provisioner.off_node(su)
        store.set_paused(su, why, "")


async def _resume(su: str, link: str) -> None:
    """Юзеру канал снова положен: вернуть прежний, а если его не вернуть — убрать, чтобы
    сверка завела новый."""
    try:
        store.put(su, await provisioner.resume(su, link))
        _RESUMED[su] = time.time()
        STATE["resumed"] += 1
        print(f"[reconcile] с паузы {su}", flush=True)
    except provisioner.Stale as stale:
        print(f"[reconcile] {su}: прежний канал с паузы не вернуть ({stale}) — завожу заново", flush=True)
        await drop(su)


async def _check_resumed() -> None:
    """Канал, у которого после паузы так и не поднялся ни один носитель, — снять, чтобы
    сверка завела новый."""
    for su, at in list(_RESUMED.items()):
        if time.time() - at < RESUME_CHECK:
            continue
        node = nodes.get(nodes.bound(su) or 0)
        up = None
        if su in store.keys() and node is not None:
            try:
                live = {c["channel"]: c for c in await nodeapi.channels(node)}
            except nodeapi.NodeError:
                continue  # нода молчит — спросим на следующей сверке
            up = watch.carriers_up(live.get(provisioner._channel(su)))
            if up is False and provisioner.board_wait(su):
                continue  # новой доски сейчас не будет — подождём паузу аккаунтов
        if up is False:
            print(f"[reconcile] {su}: после паузы не поднялся ни один носитель — завожу заново", flush=True)
            await drop(su)
            mark_down(su, RuntimeError("после паузы не поднялся ни один носитель"))
        del _RESUMED[su]


async def _reconcile(force: bool) -> None:
    # Сначала ядро на нодах (новые каналы заведутся уже на нём). Сбой тут — не повод
    # пропускать сверку юзеров.
    try:
        await provisioner.sync_cores(dry=MODE == "dryrun")
    except Exception as error:  # noqa: BLE001
        print(f"[nodes] сверка ядра: {error}", flush=True)
    desired, why, seen = await remnawave.access()
    provisioned, down, paused = store.keys(), store.down(), store.paused()

    # Предохранитель: панель не вернула НИ ОДНОГО юзера, а склад не пуст — почти
    # всегда сбой API/токена/фильтра, не выпиливаем всё разом. Если юзеры есть, но
    # никто не положен (истёк последний, сквад сняли со всех) — снимаем как обычно:
    # раньше здесь проверялось «никто не положен», и канал последнего истёкшего
    # юзера не снимался никогда.
    if not seen and (provisioned or down or paused):
        STATE["note"] = "панель не вернула ни одного юзера — пропущено"
        print("[reconcile] панель не вернула ни одного юзера, а склад не пуст — пропускаю (похоже на сбой)", flush=True)
        return

    if MODE == "dryrun":
        for what, sus in (("поставил бы на паузу", provisioned - desired), ("вернул бы с паузы", paused.keys() & desired),
                          ("завёл бы", desired - provisioned - paused.keys())):
            for su in sus:
                print(f"[reconcile] DRYRUN: {what} {su}", flush=True)
        return

    # Сначала те, кому канал не положен: новые заводятся минутами, а доступ должен пропасть сразу.
    for su in (provisioned | down.keys() | paused.keys()) - desired:
        no = why.get(su, remnawave.GONE)
        try:
            if su in down:
                await drop(su)  # канала и так нет — уходит строка из списка
            else:
                await _pause(su, no, paused.get(su))
        except Exception as error:  # noqa: BLE001 — один юзер не должен ронять круг
            STATE["failed"] += 1
            store.set_paused(su, no, str(error) or type(error).__name__)
            print(f"[reconcile] ошибка снятия {su}: {error}", flush=True)
    for su in paused.keys() & desired:
        try:
            await _resume(su, paused[su]["link"])
        except Exception as error:  # noqa: BLE001
            STATE["failed"] += 1
            store.set_paused(su, "", str(error) or type(error).__name__)
            print(f"[reconcile] {su} не вернулся с паузы: {error}", flush=True)
    try:
        await _check_resumed()
    except Exception as error:  # noqa: BLE001
        print(f"[reconcile] проверка вернувшихся с паузы: {error}", flush=True)

    why_wait, down = "", store.down()
    for su in desired - store.keys() - store.paused().keys():
        if not _due(su, down.get(su), force):
            continue
        try:
            link = await provisioner.provision(su)
            store.put(su, link)
            STATE["added"] += 1
            print(f"[reconcile] + {su}", flush=True)
        except provisioner.Deferred as wait:  # не ошибка: ждёт паузы аккаунтов, одна строка на круг
            STATE["deferred"] += 1
            why_wait = str(wait)
            mark_down(su, wait)
        except Exception as error:  # noqa: BLE001 — один юзер не должен ронять круг
            STATE["failed"] += 1
            print(f"[reconcile] ошибка провижина {su}: {error}", flush=True)
            mark_down(su, error)
    if STATE["deferred"]:
        print(f"[reconcile] каналов ждут доску: {STATE['deferred']} — {why_wait}; заведутся на сверке "
              "после паузы", flush=True)


async def loop() -> None:
    while True:
        try:
            await reconcile_once()
        except Exception as error:  # noqa: BLE001 — крон не должен падать
            print(f"[reconcile] loop error: {error}", flush=True)
        await asyncio.sleep(INTERVAL)
