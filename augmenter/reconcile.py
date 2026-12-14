"""Сверка: склад = eligible-юзеры (по целевому скваду). Декларативно.

Бэкбон пер-юзера (вебхук — быстрый добор сверху, добавим позже). Заводит канал
недостающим eligible-юзерам, снимает у тех, кто больше не eligible (сквад убрали,
подписка истекла, юзера удалили). cups-провижн медленный (~150c), поэтому делаем
это заранее в фоне, а не в момент запроса подписки. Канал, который завести не вышло,
остаётся в списке морды с причиной (mark_down), и сверка пробует его снова.

RECONCILE_MODE:  off (по умолчанию, безопасно) | dryrun (только печать) | on
"""
from __future__ import annotations

import asyncio
import os
import time

import nodes
import provisioner
import remnawave
import settings
import store

MODE = os.getenv("RECONCILE_MODE", "off")
INTERVAL = int(os.getenv("RECONCILE_INTERVAL", "600"))  # секунд между проверками
RETRY_MAX = 6 * 3600  # канал, чьи носители не создаются, пробуем всё реже, но не реже раза в это время, с

# Одна сверка или перезаведение канала за раз: фоновый цикл, «Сверить сейчас» и
# «Пересоздать» из веб-морды не должны заводить один и тот же канал параллельно.
LOCK = asyncio.Lock()
# Что было на последней сверке — для веб-морды. deferred — сколько каналов ждут аккаунт
# под доску (все годные на паузе между досками): заведутся на сверке после паузы.
STATE: dict = {"running": False, "started": None, "finished": None, "error": None, "note": None,
               "added": 0, "removed": 0, "failed": 0, "deferred": 0}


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
                     deferred=0)
        try:
            await _reconcile(force)
        except Exception as error:
            STATE["error"] = str(error)
            raise
        finally:
            STATE.update(running=False, finished=time.time())


async def _reconcile(force: bool) -> None:
    # Сначала ядро на нодах (новые каналы заведутся уже на нём). Сбой тут — не повод
    # пропускать сверку юзеров.
    try:
        await provisioner.sync_cores(dry=MODE == "dryrun")
    except Exception as error:  # noqa: BLE001
        print(f"[nodes] сверка ядра: {error}", flush=True)
    desired, seen = await remnawave.eligible_short_uuids()
    provisioned, down = store.keys(), store.down()

    # Предохранитель: панель не вернула НИ ОДНОГО юзера, а склад не пуст — почти
    # всегда сбой API/токена/фильтра, не выпиливаем всё разом. Если юзеры есть, но
    # никто не положен (истёк последний, сквад сняли со всех) — снимаем как обычно:
    # раньше здесь проверялось «никто не положен», и канал последнего истёкшего
    # юзера не снимался никогда.
    if not seen and (provisioned or down):
        STATE["note"] = "панель не вернула ни одного юзера — пропущено"
        print("[reconcile] панель не вернула ни одного юзера, а склад не пуст — пропускаю (похоже на сбой)", flush=True)
        return

    why_wait = ""
    for su in desired - provisioned:
        if MODE == "dryrun":
            print(f"[reconcile] DRYRUN: завёл бы {su}", flush=True)
            continue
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

    for su in (provisioned | down.keys()) - desired:
        if MODE == "dryrun":
            print(f"[reconcile] DRYRUN: снял бы {su}", flush=True)
            continue
        try:
            if su in provisioned or nodes.bound(su) is not None:  # иначе снимать нечего — только строку из списка
                await provisioner.deprovision(su)
            store.delete(su)
            STATE["removed"] += 1
            print(f"[reconcile] - {su}", flush=True)
        except Exception as error:  # noqa: BLE001
            STATE["failed"] += 1
            print(f"[reconcile] ошибка снятия {su}: {error}", flush=True)


async def loop() -> None:
    while True:
        try:
            await reconcile_once()
        except Exception as error:  # noqa: BLE001 — крон не должен падать
            print(f"[reconcile] loop error: {error}", flush=True)
        await asyncio.sleep(INTERVAL)
