"""Уборка: доски и документы, которые каналам больше не нужны, удаляются с аккаунтов Яндекса.

Канал сняли насовсем или пересоздали — его доска остаётся в кабинете Досок, а документ на
Диске аккаунта. Провиженер ставит их сюда в очередь, и фон удаляет по одному: доску — как
кнопка в кабинете (boards_health.remove_board), документ — в корзину Диска (disk.remove_doc).
Удалено — значит, это видно снаружи, а не «Яндекс ответил ок». Не вышло — пробуем снова, всё
реже; через GIVE_UP бросаем и пишем в журнал, что осталось убрать руками.

Только что созданные доска и документ стоят здесь же (UNBORN), пока канал с ними не встал
(keep): сорвалось на полпути или панель убили — они не останутся на аккаунте навсегда.

В очередь попадает только то, что панель создала сама на аккаунте из пула. Общие доска и
документ из .env и всё, что есть в ссылке какого-нибудь канала, не удаляются. У встречи
Телемоста удаления нет, комнаты cups и Авито — ничьи.

Удаление, как и создание, — запрос от имени аккаунта, а пачку таких подряд Яндекс принимает
за бота. Поэтому за один проход (раз в TICK) аккаунт получает не больше одного.
DOC_CLEANUP=off — ничего не удалять: очередь копится и пойдёт, когда включат.
"""
from __future__ import annotations

import asyncio
import os
import sqlite3
import threading
import time

import accounts
import boards_health as bh
import disk
import store

ON = os.getenv("DOC_CLEANUP", "on").strip().lower() not in ("off", "0", "no", "false")
TICK = 60                       # проход раз в столько, с
DELAY = 120                     # не раньше, чем через столько после снятия канала, с
UNBORN = 3600                   # а созданное для канала, который ещё не встал, — через столько, с
RETRY = (600, 1800, 7200, 21600, 43200, 86400)  # паузы между попытками, с; последняя — и дальше
GIVE_UP = 14 * 86400            # столько пробуем, с

# носитель → (как назвать, номер из ссылки, чем удалить)
_KINDS = {"boards": ("доска", bh.board_hash, bh.remove_board),
          "vyandex": ("документ", disk.doc_id, disk.remove_doc)}

_DB = os.getenv("STORE_PATH", "/data/links.db")
_lock = threading.Lock()
_conn = sqlite3.connect(_DB, check_same_thread=False)
_conn.execute(
    """
    CREATE TABLE IF NOT EXISTS doc_cleanup (
        ref      TEXT PRIMARY KEY,   -- hash доски или номер документа
        type     TEXT NOT NULL,      -- boards / vyandex
        acc_id   INTEGER NOT NULL,   -- на каком аккаунте создано
        added    INTEGER NOT NULL,
        tries    INTEGER NOT NULL DEFAULT 0,
        next_try INTEGER NOT NULL,
        error    TEXT NOT NULL DEFAULT ''  -- почему не вышло в прошлый раз
    )
    """
)
_conn.commit()


def _refs(transports: list | None) -> dict[str, str]:
    """Доска и документ из носителей канала: {номер: носитель}."""
    out = {}
    for t in transports or []:
        if isinstance(t, dict) and t.get("type") in _KINDS and (ref := _KINDS[t["type"]][1](str(t.get("url") or ""))):
            out[ref] = t["type"]
    return out


def _shared() -> set[str]:
    """Общие доска и документ из .env."""
    return {ref for ref in (bh.board_hash(os.getenv("OPENFLUX_BOARDS_DOC", "")),
                            disk.doc_id(os.getenv("OPENFLUX_VOLGA_DOC", ""))) if ref}


def _used() -> set[str]:
    """Доски и документы из ссылок всех каналов — живых и на паузе."""
    links = [link for _, link in store.items()] + [rec["link"] for rec in store.paused().values()]
    return {ref for link in links for ref in _refs((store.link_cfg(link) or {}).get("transports"))}


def add(transports: list | None, acc_id: int, delay: int = DELAY) -> None:
    """Поставить на удаление доску и документ канала, созданные на аккаунте acc_id."""
    now = int(time.time())
    rows = [(ref, typ, acc_id, now, now + delay) for ref, typ in _refs(transports).items() if ref not in _shared()]
    if not rows:
        return
    with _lock:
        _conn.executemany("INSERT OR IGNORE INTO doc_cleanup(ref, type, acc_id, added, next_try) VALUES(?,?,?,?,?)", rows)
        _conn.commit()


def add_link(link: str | None, acc_id: int) -> None:
    """add() для ссылки канала."""
    add((store.link_cfg(link) or {}).get("transports"), acc_id)


def keep(transports: list) -> None:
    """Канал с этими носителями встал — удалять их не нужно."""
    with _lock:
        _conn.executemany("DELETE FROM doc_cleanup WHERE ref=?", [(ref,) for ref in _refs(transports)])
        _conn.commit()


def stats() -> dict:
    """Для /summary: сколько ждёт удаления, сколько из них уже не вышло и почему."""
    with _lock:
        # только что созданные для канала, который как раз заводится, — ещё не мусор
        queued, stuck = _conn.execute("SELECT COUNT(*), COALESCE(SUM(tries > 0), 0) FROM doc_cleanup "
                                      "WHERE tries > 0 OR next_try <= added + ?", (DELAY,)).fetchone()
        last = _conn.execute("SELECT error FROM doc_cleanup WHERE error != '' ORDER BY next_try LIMIT 1").fetchone()
    return {"on": ON, "queued": queued, "stuck": stuck, "error": last[0] if last else ""}


def _forget(ref: str) -> None:
    with _lock:
        _conn.execute("DELETE FROM doc_cleanup WHERE ref=?", (ref,))
        _conn.commit()


def _later(ref: str, tries: int, wait: int, error: str) -> None:
    with _lock:
        _conn.execute("UPDATE doc_cleanup SET tries=?, next_try=?, error=? WHERE ref=?",
                      (tries, int(time.time()) + wait, error[:300], ref))
        _conn.commit()


async def run_once() -> None:
    """Один проход: удалить то, чему подошёл срок, — не больше одного с каждого аккаунта."""
    with _lock:
        due = _conn.execute("SELECT ref, type, acc_id, added, tries FROM doc_cleanup WHERE next_try <= ? "
                            "ORDER BY next_try", (int(time.time()),)).fetchall()
    if not due:
        return
    used, asked = _used(), set()
    for ref, typ, acc_id, added, tries in due:
        name, _, remove = _KINDS[typ]
        what = f"{name} {ref[:8]}…"
        if ref in used:  # канал с ней ещё есть (или вернулся) — снимут его, поставят в очередь снова
            _forget(ref)
            continue
        acc = accounts.current(acc_id)
        if acc is not None and acc.id in asked:
            continue
        if acc is None:
            error = f"аккаунта #{acc_id} в пуле больше нет"
        else:
            asked.add(acc.id)
            what += f" на аккаунте #{acc.id} «{acc.label or '—'}»"
            try:
                gone = await asyncio.to_thread(remove, accounts.jar(acc.cookies) or {}, ref)
                print(f"[cleanup] {what}: " + ("удалено" if gone else "там уже нет"), flush=True)
                _forget(ref)
                continue
            except Exception as e:  # noqa: BLE001 — одна неудача не останавливает уборку
                error = str(e) or type(e).__name__
        if time.time() - added > GIVE_UP:
            print(f"[cleanup] {what}: не удаляется уже {GIVE_UP // 86400} дней ({error}) — больше не пробую, "
                  "убери вручную", flush=True)
            _forget(ref)
            continue
        wait = RETRY[min(tries, len(RETRY) - 1)]
        print(f"[cleanup] {what}: не вышло — {error}; ещё раз через "
              + (f"{wait // 60} мин" if wait < 7200 else f"{wait // 3600} ч"), flush=True)
        _later(ref, tries + 1, wait, error)


async def loop() -> None:
    while True:
        await asyncio.sleep(TICK)
        try:
            if ON:
                await run_once()
        except Exception as error:  # noqa: BLE001 — фон не должен падать
            print(f"[cleanup] проход не удался: {error}", flush=True)
