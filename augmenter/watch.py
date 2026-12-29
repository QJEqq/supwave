"""Слежение: живы ли доски каналов и пускают ли Доски аккаунты пула.

С 2026-12 Яндекс банит аккаунт-владельца доски и удаляет ВСЕ его доски (свежий аккаунт
с одной почтой продержался ~11 минут). Ядро на ноде бесконечно переподключается к
удалённой доске, и канал в морде выглядел живым. Поэтому слежение:
- раз в interval() узнаёт про каждую доску из ссылок каналов. Сначала — у ноды: ядро
  канала сидит на доске (носитель boards поднят) — доска жива, и Яндекс ни о чём не
  спрашиваем. На удалённой доске ядро не сидит: сервер шлёт ему 213 и рвёт связь. К
  самим Доскам с адреса панели идём, только когда на ноде доска не поднята или нода про
  неё не знает, — без входа, как гость (boards_health.guest_check): пускает гостей / не
  пускает / удалена. Молчит сама нода — не спрашиваем: канал всё равно не работает;
- раз в account_interval() и сразу, как удалена доска аккаунта, спрашивает Доски про
  аккаунты пула, по их кукам (init-csrf): вход ок / отказ 403-210 / нет входа 201. Это
  запрос от имени владельца, поэтому аккаунт, на котором прямо сейчас живёт доска
  канала, по расписанию не трогаем: у забаненного Яндекс удаляет все доски.
Так обычный проход не делает к Яндексу ни одного запроса: раньше панель каждые 10 минут
заходила новым гостем на каждую доску.
Смены пишет в журнал ([watch]; у удалённой доски — сколько она прожила), а состояние
аккаунта двигает ротацию (accounts.pick): под новые доски не берётся аккаунт, которому
Доски отказывают, и возвращается сам, когда его снова пускают.

Запросы идут по одному, с паузой GAP: по два на доску (страница + гостевой токен) и по
одному на аккаунт. Удалённая доска больше не проверяется — не воскресает. Точный момент
удаления — в журнале ядра канала на ноде: «Presentation deleted» (код 213).
Оба интервала — ручки Досок в «Настройках» (пока там не заданы — WATCH_INTERVAL и
WATCH_ACCOUNT_INTERVAL из .env), меняются без перезапуска. Интервал досок 0 — фоновое
слежение выключено; кнопка «Проверить сейчас» в морде проверяет всё сразу: доски — так
же, сначала у нод, аккаунты — все.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import threading
import time

import accounts
import boards_health as bh
import nodeapi
import nodes
import settings
import store


def interval() -> int:
    """Как часто само проверять доски каналов, с (0 — фон выключен)."""
    return settings.knob("watch_interval")


def account_interval() -> int:
    """Как часто проверять аккаунты пула, с (0 — кнопкой и когда удалена их доска)."""
    return settings.knob("watch_account_interval")


GAP = 1.0         # пауза между запросами одного прохода, с
FIRST_DELAY = 30  # первый проход — через полминуты после старта
IDLE = 30         # как часто фон перечитывает настройки, пока ждёт (включили доски, сменили интервал), с
STATS_FRESH = 180  # статистика ядра с ноды годится, если она не старше, с (ядро пишет её раз в 20 с)

# Что нода знает про доску канала (node_board): ядро на ней сидит; не сидит; не сказала
# (старый агент, канал не на ноде-агенте, статистика устарела); сама нода не ответила.
UP, DOWN, UNKNOWN, SILENT = "up", "down", "unknown", "silent"

_DB = os.getenv("STORE_PATH", "/data/links.db")
_lock = threading.Lock()
_conn = sqlite3.connect(_DB, check_same_thread=False)
# Доска по hash: что Доски ответили гостю, с какого времени и когда проверено. created и
# acc_id пишет провиженер при создании; у досок, заведённых раньше, — 0 и аккаунт канала.
_conn.execute(
    """
    CREATE TABLE IF NOT EXISTS board_watch (
        hash    TEXT PRIMARY KEY,
        state   TEXT NOT NULL DEFAULT '',
        since   INTEGER NOT NULL DEFAULT 0,
        checked INTEGER NOT NULL DEFAULT 0,
        created INTEGER NOT NULL DEFAULT 0,
        acc_id  INTEGER
    )
    """
)
_conn.commit()

# Один проход за раз: фоновый цикл и кнопка «Проверить сейчас».
LOCK = asyncio.Lock()
STATE: dict = {"running": False, "started": None, "finished": None, "error": None, "last": None,
               "accounts_at": None}
_last_pass: float | None = None  # time.monotonic() конца последнего прохода — по нему расписание


def link_boards(link: str | None) -> list[str]:
    """hash досок из openflux-ссылки канала ([] — досок нет или ссылка не разобралась)."""
    cfg = store.link_cfg(link)
    out: list[str] = []
    for t in (cfg or {}).get("transports") or []:
        if isinstance(t, dict) and t.get("type") == "boards":
            h = bh.board_hash(str(t.get("url") or ""))
            if h and h not in out:
                out.append(h)
    return out


def board_created(url: str, acc_id: int | None) -> None:
    """Провиженер создал доску (её гостевую проверку ядро уже прошло): запомнить время
    создания и аккаунт — для журнала («прожила N мин») и морды. Проверять её слежение
    начнёт, когда она окажется в ссылке канала."""
    h = bh.board_hash(url)
    if not h:
        return
    now = int(time.time())
    with _lock:
        _conn.execute(
            "INSERT INTO board_watch(hash, state, since, checked, created, acc_id) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(hash) DO UPDATE SET created=excluded.created, acc_id=excluded.acc_id",
            (h, bh.OPEN, now, now, now, acc_id),
        )
        _conn.commit()


def boards() -> dict[str, dict]:
    """Все записи слежения: hash → {state, since, checked, created, acc_id}."""
    with _lock:
        rows = _conn.execute("SELECT hash, state, since, checked, created, acc_id FROM board_watch").fetchall()
    return {r[0]: {"state": r[1], "since": r[2], "checked": r[3], "created": r[4], "acc_id": r[5]} for r in rows}


def channel_board(link: str | None, known: dict | None = None, on_node: str = UNKNOWN) -> dict | None:
    """Доска канала для морды: {hash, state, since, checked, created, node} (state "" — ещё
    не проверялась). None — доски в канале нет. known — boards(), чтобы не читать базу на
    каждый канал; on_node — что о доске говорит ядро канала (node_board): сидит на ней —
    она жива, что бы ни помнило слежение (оно может быть и выключено)."""
    hashes = link_boards(link)
    if not hashes:
        return None
    rec = (boards() if known is None else known).get(hashes[0]) or {}
    out = {"hash": hashes[0], "state": rec.get("state", ""), "since": rec.get("since", 0),
           "checked": rec.get("checked", 0), "created": rec.get("created", 0), "node": on_node}
    if on_node == UP:
        out.update(state=bh.OPEN, checked=int(time.time()))
    return out


def node_board(status: dict | None, now: float | None = None) -> str:
    """Что ядро канала на ноде говорит о своей доске: UP / DOWN / UNKNOWN. status — запись
    канала из nodeapi.channels(); доска — носитель boards в статистике ядра."""
    stats = (status or {}).get("stats") or {}
    if (status or {}).get("state") != "running" or abs((now or time.time()) - (stats.get("at") or 0)) > STATS_FRESH:
        return UNKNOWN
    up = [bool(c.get("up")) for c in stats.get("carriers") or [] if str(c.get("name") or "").startswith("boards")]
    return UNKNOWN if not up else UP if any(up) else DOWN


def carriers_up(status: dict | None) -> bool | None:
    """Поднят ли у канала на ноде хоть один носитель; None — судить не по чему (ядро не
    запущено, статистики ещё нет или агент старый). status — запись из nodeapi.channels()."""
    stats = (status or {}).get("stats") or {}
    if (status or {}).get("state") != "running" or abs(time.time() - (stats.get("at") or 0)) > STATS_FRESH:
        return None
    return any(c.get("up") for c in stats.get("carriers") or [])


async def _ask_nodes(users: dict[str, list[str]]) -> dict[str, str]:
    """hash доски → что про неё знают ноды её каналов (UP / DOWN / UNKNOWN / SILENT)."""
    from provisioner import _channel  # не вверху: провиженер сам импортирует слежение

    live: dict[int, dict | None] = {}

    async def ask(node) -> None:
        try:
            live[node.id] = {c.get("channel"): c for c in await nodeapi.channels(node)}
        except nodeapi.NodeError:
            live[node.id] = None

    await asyncio.gather(*(ask(n) for n in nodes.all()))
    out: dict[str, str] = {}
    for h, sus in users.items():
        said = set()
        for su in sus:
            nid = nodes.bound(su)
            on_node = live.get(nid, {}) if nid is not None else {}
            said.add(SILENT if on_node is None else node_board(on_node.get(_channel(su))))
        # доска одна на несколько каналов (общая из env): хватит одного, кто на ней сидит
        out[h] = next((x for x in (UP, DOWN, UNKNOWN, SILENT) if x in said), UNKNOWN)
    return out


def _users() -> dict[str, list[str]]:
    """hash доски → каналы, в ссылке которых она есть."""
    users: dict[str, list[str]] = {}
    for su, link in store.items():
        for h in link_boards(link):
            users.setdefault(h, []).append(su)
    return users


def summary() -> dict:
    """Для /summary: интервалы, идёт ли проход, итог последнего и сколько досок из ссылок
    каналов в каждом состоянии (unknown — ещё не проверялась)."""
    known = boards()
    counts: dict[str, int] = {}
    for h in _users():
        state = (known.get(h) or {}).get("state") or "unknown"
        counts[state] = counts.get(state, 0) + 1
    return {"interval": interval(), "account_interval": account_interval(), **STATE, "boards": counts}


def _set_board(h: str, state: str, acc_id: int | None) -> dict | None:
    """Записать ответ про доску; since двигается, только если состояние поменялось.
    → прежняя запись (None — доски в слежении ещё не было)."""
    now = int(time.time())
    with _lock:
        row = _conn.execute(
            "SELECT state, since, checked, created, acc_id FROM board_watch WHERE hash=?", (h,)
        ).fetchone()
        if row is None:
            _conn.execute(
                "INSERT INTO board_watch(hash, state, since, checked, created, acc_id) VALUES(?,?,?,?,0,?)",
                (h, state, now, now, acc_id),
            )
        else:
            # в SET справа — старые значения строки: CASE сравнивает с прежним состоянием
            _conn.execute(
                "UPDATE board_watch SET state=?, checked=?, since=CASE WHEN state=? THEN since ELSE ? END, "
                "acc_id=COALESCE(acc_id, ?) WHERE hash=?",
                (state, now, state, now, acc_id, h),
            )
        _conn.commit()
    if row is None:
        return None
    return {"state": row[0], "since": row[1], "checked": row[2], "created": row[3], "acc_id": row[4]}


def _prune(keep: set[str]) -> None:
    """Забыть доски, которых нет ни в одной ссылке, живой или на паузе (канал снят или
    пересоздан). Созданные меньше часа назад не трогаем: канал мог ещё не записаться в склад."""
    cutoff = int(time.time()) - 3600
    with _lock:
        rows = _conn.execute("SELECT hash, created FROM board_watch").fetchall()
        gone = [(h,) for h, created in rows if h not in keep and created < cutoff]
        if gone:
            _conn.executemany("DELETE FROM board_watch WHERE hash=?", gone)
            _conn.commit()


def _age(sec: float) -> str:
    sec = max(0, int(sec))
    if sec < 90:
        return f"{sec} с"
    if sec < 2 * 3600:
        return f"{round(sec / 60)} мин"
    if sec < 2 * 86400:
        return f"{sec // 3600} ч {sec % 3600 // 60} мин"
    return f"{sec // 86400} сут {sec % 86400 // 3600} ч"


def _board_line(h: str, sus: list[str], prev: dict | None, state: str, acc_id: int | None) -> str:
    chans = ", ".join(sus[:3]) + (f" и ещё {len(sus) - 3}" if len(sus) > 3 else "")
    acc = accounts.get(acc_id) if acc_id else None
    owner = (f"аккаунт #{acc.id} «{acc.label or '—'}»" if acc
             else f"аккаунт #{acc_id}, уже не в пуле" if acc_id else "общая доска из env")
    was = bh.LABEL.get(prev["state"], "не проверялась") if prev else "не проверялась"
    tail = ""
    if state == bh.DELETED and prev:
        now = time.time()
        if prev["created"]:
            # жила как минимум до последней проверки, где пускала гостей, и не дольше, чем до сих пор
            lo = prev["checked"] - prev["created"] if prev["state"] == bh.OPEN else 0
            hi = now - prev["created"]
            tail = (f"; прожила от {_age(lo)} до {_age(hi)}" if lo > 0 else f"; прожила меньше {_age(hi)}") \
                + " с создания"
        elif prev["state"] == bh.OPEN:
            tail = f"; {_age(now - prev['checked'])} назад ещё пускала гостей"
    return f"[watch] доска {h[:8]}… (канал {chans}; {owner}): {was} → {bh.LABEL[state]}{tail}"


async def run_once(full: bool = False) -> dict:
    """Один проход: доски каналов, затем аккаунты пула — если подошёл их срок
    (account_interval()) или full (кнопка), а иначе только владельцы досок, удалённых
    в этом проходе. → {"accounts": {состояние: n}, "boards": {состояние: n}, "unknown": n}."""
    global _last_pass
    async with LOCK:
        STATE.update(running=True, started=time.time(), error=None)
        try:
            STATE["last"] = await _run(full)
            return STATE["last"]
        except Exception as error:
            STATE["error"] = str(error) or type(error).__name__
            raise
        finally:
            STATE.update(running=False, finished=time.time())
            _last_pass = time.monotonic()


async def _run(full: bool) -> dict:
    out: dict = {"accounts": {}, "boards": {}, "unknown": 0, "asked": 0}
    misses: list[str] = []
    owners, alive = await _boards(out, misses)
    now = time.time()
    every = account_interval()
    due = full or (every > 0 and now - (STATE["accounts_at"] or 0) >= every)
    # по расписанию не спрашиваем про аккаунт с живой доской (см. вверху) — кроме тех, кому
    # Доски отказали в прошлый раз: вдруг снова пускают. Кнопкой — всех
    accs = [a for a in accounts.all() if a.id in owners or full
            or (due and (a.id not in alive or a.boards_state in (bh.REFUSED, bh.SIGNED_OUT)))]
    if accs:
        await _accounts(accs, out, misses)
    if due:
        STATE["accounts_at"] = now
    if misses:
        out["unknown"] = len(misses)
        print(f"[watch] без ответа {len(misses)}: " + "; ".join(misses[:3]) + (" …" if len(misses) > 3 else ""),
              flush=True)
    return out


async def _boards(out: dict, misses: list[str]) -> tuple[set[int], set[int]]:
    """Узнать про доски из ссылок каналов — у нод, а где нода доску не держит, гостем у
    самих Досок — и записать ответы. out["asked"] — сколько раз пришлось идти к Яндексу.
    → (аккаунты, чьи доски удалены в этом проходе; аккаунты, на которых доска жива)."""
    users = _users()
    # доски каналов на паузе не проверяем (на них никто не сидит), но и не забываем
    _prune(set(users).union(*(link_boards(rec["link"]) for rec in store.paused().values())))
    known = boards()
    said = await _ask_nodes(users) if users else {}
    owners: set[int] = set()
    alive: set[int] = set()
    for h, sus in users.items():
        before = known.get(h)
        if before and before["state"] == bh.DELETED:  # удалённая доска не воскресает
            out["boards"][bh.DELETED] = out["boards"].get(bh.DELETED, 0) + 1
            continue
        if said[h] == UP:
            state = bh.OPEN
        elif said[h] == SILENT:
            misses.append(f"доска {h[:8]}…: нода не отвечает")
            continue
        else:
            status, data, got = await asyncio.to_thread(bh.guest_check, h)
            out["asked"] += 1
            await asyncio.sleep(GAP)
            state = bh.board_state(status, data, got)
            if state is None:
                misses.append(f"доска {h[:8]}…: {bh.answer(status, data)}")
                continue
        acc_id = (before or {}).get("acc_id") or accounts.bound_acc(sus[0])
        prev = _set_board(h, state, acc_id)
        # смену пишем всегда, первое знакомство — только если с доской беда
        if (prev is None and state != bh.OPEN) or (prev is not None and prev["state"] != state):
            print(_board_line(h, sus, prev, state, acc_id), flush=True)
        if acc_id and state == bh.DELETED:
            owners.add(acc_id)
        elif acc_id and state == bh.OPEN:
            alive.add(acc_id)
        out["boards"][state] = out["boards"].get(state, 0) + 1
    return owners, alive - owners


async def _accounts(accs: list, out: dict, misses: list[str]) -> None:
    """Спросить Доски про аккаунты (init-csrf по их кукам) и записать ответы в пул."""
    address: list = []  # контроль без входа — один на проход, и только если был отказ

    async def address_refused() -> bool:
        if not address:
            address.append(await asyncio.to_thread(bh.address_ok))
            if address[0] is False:
                print("[watch] Доски отвечают 403 и без входа: похоже, отказывают адресу панели, а не "
                      "аккаунтам — их состояние не трогаю", flush=True)
        return address[0] is False

    for acc in accs:
        jar = accounts.jar(acc.cookies)
        if jar is None:
            misses.append(f"аккаунт #{acc.id}: куки в базе не читаются")
            continue
        status, data = await asyncio.to_thread(bh.init_csrf, jar)
        state = bh.account_state(status, data)
        if state == bh.REFUSED and await address_refused():
            misses.append(f"аккаунт #{acc.id}: 403 и без входа — отказ адресу панели")
        elif state is None:
            misses.append(f"аккаунт #{acc.id}: {bh.answer(status, data)}")
        else:
            prev = accounts.set_boards_state(acc.id, state)
            # смену пишем всегда, первое знакомство — только если с аккаунтом беда
            if prev is not None and prev != state and (prev or state != bh.OK):
                print(f"[watch] аккаунт #{acc.id} «{acc.label or '—'}»: Доски — "
                      f"{bh.LABEL.get(prev, 'не проверялся')} → {bh.LABEL[state]}", flush=True)
            out["accounts"][state] = out["accounts"].get(state, 0) + 1
        await asyncio.sleep(GAP)


async def loop() -> None:
    """Фоновое слежение раз в interval() секунд (0 — выключено). Интервал перечитывается не
    реже раза в IDLE секунд: сменили его в «Настройках» — действует без перезапуска."""
    await asyncio.sleep(FIRST_DELAY)
    while True:
        every = interval()
        if not every:
            await asyncio.sleep(IDLE)
            continue
        # проход кнопкой «Проверить сейчас» тоже считается — сразу за ним не повторяем
        if _last_pass is not None and (wait := every - (time.monotonic() - _last_pass)) > 0:
            await asyncio.sleep(min(wait, IDLE))
            continue
        try:
            await run_once()
        except Exception as error:  # noqa: BLE001 — фон не должен падать
            print(f"[watch] проход не удался: {error}", flush=True)
