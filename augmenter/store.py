"""Склад каналов (SQLite): shortUuid → openflux-ссылка, а если канала сейчас нет — почему.

Пишет провиженер (через reconcile), читает аугментер (по shortUuid из пути
подписки). Нет ссылки для юзера → аугментер отдаёт ЧИСТЫЙ vless, т.е. «нет
доступа к обходу» (не тот сквад / не проведён). Это и есть squad-гейтинг:
доступ = наличие строки в links.

Канал юзеру положен, а завести его не вышло (или ему выключили все носители) — строка
в channel_down: с ней он остаётся в списке морды, а не пропадает. Канал юзеру больше не
положен (кончилась подписка) — строка в channel_paused: ссылка из подписки уходит, но не
забывается, с ней канал и вернётся. Юзер всегда только в одной из трёх таблиц: put()
переносит его в links, set_down() — в channel_down, pause() — в channel_paused, delete()
убирает отовсюду.
"""
from __future__ import annotations

import base64
import json
import os
import sqlite3
import threading
import time
import zlib

_DB = os.getenv("STORE_PATH", "/data/links.db")
LINK_PREFIX = "openflux://v1/"
_lock = threading.Lock()

_conn = sqlite3.connect(_DB, check_same_thread=False)
_conn.execute("CREATE TABLE IF NOT EXISTS links (short_uuid TEXT PRIMARY KEY, link TEXT NOT NULL)")
_conn.execute(
    """
    CREATE TABLE IF NOT EXISTS channel_down (
        short_uuid TEXT PRIMARY KEY,
        kind       TEXT NOT NULL,     -- carriers / wait / error, см. reconcile.mark_down
        why        TEXT NOT NULL,
        want       TEXT NOT NULL,     -- с какими носителями пробовали, JSON-список
        since      INTEGER NOT NULL,  -- с какого времени канала нет
        at         INTEGER NOT NULL,  -- последняя попытка
        tries      INTEGER NOT NULL,  -- попыток подряд с этими носителями
        next_try   INTEGER NOT NULL   -- раньше этого пробовать без толку
    )
    """
)
_conn.execute(
    """
    CREATE TABLE IF NOT EXISTS channel_paused (
        short_uuid TEXT PRIMARY KEY,
        link       TEXT NOT NULL,     -- ссылка канала: с ней он и вернётся
        since      INTEGER NOT NULL,  -- с какого времени на паузе
        why        TEXT NOT NULL,     -- почему не положен, см. remnawave.why_not
        why_since  INTEGER NOT NULL,  -- с какого времени именно поэтому
        error      TEXT NOT NULL      -- что не вышло в последний раз: снять с ноды или вернуть
    )
    """
)
_conn.commit()


def get(short_uuid: str) -> str | None:
    with _lock:
        row = _conn.execute("SELECT link FROM links WHERE short_uuid=?", (short_uuid,)).fetchone()
    return row[0] if row else None


def last_link(short_uuid: str) -> str | None:
    """Ссылка канала — живого или на паузе."""
    with _lock:
        row = _conn.execute("SELECT link FROM links WHERE short_uuid=? UNION ALL "
                            "SELECT link FROM channel_paused WHERE short_uuid=? LIMIT 1",
                            (short_uuid, short_uuid)).fetchone()
    return row[0] if row else None


def put(short_uuid: str, link: str) -> None:
    """Канал заведён: вот его ссылка."""
    with _lock:
        _conn.execute(
            "INSERT INTO links(short_uuid, link) VALUES(?,?) "
            "ON CONFLICT(short_uuid) DO UPDATE SET link=excluded.link",
            (short_uuid, link),
        )
        _conn.execute("DELETE FROM channel_down WHERE short_uuid=?", (short_uuid,))
        _conn.execute("DELETE FROM channel_paused WHERE short_uuid=?", (short_uuid,))
        _conn.commit()


def set_down(short_uuid: str, kind: str, why: str, want: list[str], tries: int, next_try: int) -> None:
    """Канала сейчас нет, но из списка он не уходит: почему и когда пробовать снова."""
    now = int(time.time())
    with _lock:
        _conn.execute(
            "INSERT INTO channel_down(short_uuid, kind, why, want, since, at, tries, next_try) VALUES(?,?,?,?,?,?,?,?) "
            "ON CONFLICT(short_uuid) DO UPDATE SET kind=excluded.kind, why=excluded.why, want=excluded.want, "
            "at=excluded.at, tries=excluded.tries, next_try=excluded.next_try",
            (short_uuid, kind, why[:1000], json.dumps(want), now, now, tries, int(next_try)),
        )
        _conn.execute("DELETE FROM links WHERE short_uuid=?", (short_uuid,))
        _conn.execute("DELETE FROM channel_paused WHERE short_uuid=?", (short_uuid,))
        _conn.commit()


def down() -> dict[str, dict]:
    """Каналы, которых сейчас нет: {shortUuid: {kind, why, want, since, at, tries, next_try}}.
    Ссылка важнее: её могла записать прежняя версия панели, которая этой таблицы не знает."""
    with _lock:
        rows = _conn.execute(
            "SELECT short_uuid, kind, why, want, since, at, tries, next_try FROM channel_down "
            "WHERE short_uuid NOT IN (SELECT short_uuid FROM links)").fetchall()
    return {r[0]: {"kind": r[1], "why": r[2], "want": json.loads(r[3]), "since": r[4], "at": r[5],
                   "tries": r[6], "next_try": r[7]} for r in rows}


def pause(short_uuid: str, why: str) -> None:
    """Канал юзеру больше не положен (why — почему): в подписку он уже не идёт, но ссылка
    остаётся — resume() провиженера вернёт с ней тот же канал."""
    now = int(time.time())
    with _lock:
        _conn.execute(
            "INSERT OR REPLACE INTO channel_paused(short_uuid, link, since, why, why_since, error) "
            "SELECT short_uuid, link, ?, ?, ?, '' FROM links WHERE short_uuid=?", (now, why, now, short_uuid))
        _conn.execute("DELETE FROM links WHERE short_uuid=?", (short_uuid,))
        _conn.commit()


def set_paused(short_uuid: str, why: str, error: str) -> None:
    """Канал всё ещё на паузе: почему (why) и что не вышло в последний раз ("" — всё вышло)."""
    with _lock:
        # в SET справа — старые значения строки: CASE сравнивает с прежней причиной
        _conn.execute("UPDATE channel_paused SET why=?, error=?, "
                      "why_since=CASE WHEN why=? THEN why_since ELSE ? END WHERE short_uuid=?",
                      (why, error[:1000], why, int(time.time()), short_uuid))
        _conn.commit()


def is_paused(short_uuid: str) -> bool:
    with _lock:
        return _conn.execute("SELECT 1 FROM channel_paused WHERE short_uuid=?", (short_uuid,)).fetchone() is not None


def paused() -> dict[str, dict]:
    """Каналы на паузе: {shortUuid: {link, since, why, why_since, error}}. Ссылка в links
    важнее — см. down()."""
    with _lock:
        rows = _conn.execute(
            "SELECT short_uuid, link, since, why, why_since, error FROM channel_paused "
            "WHERE short_uuid NOT IN (SELECT short_uuid FROM links)").fetchall()
    return {r[0]: {"link": r[1], "since": r[2], "why": r[3], "why_since": r[4], "error": r[5]} for r in rows}


def delete(short_uuid: str) -> None:
    """Канала у юзера больше нет: ни ссылки, ни строки в списке."""
    with _lock:
        for table in ("links", "channel_down", "channel_paused"):
            _conn.execute(f"DELETE FROM {table} WHERE short_uuid=?", (short_uuid,))
        _conn.commit()


def keys() -> set[str]:
    """Юзеры, у которых канал есть."""
    with _lock:
        rows = _conn.execute("SELECT short_uuid FROM links").fetchall()
    return {r[0] for r in rows}


def items() -> list[tuple[str, str]]:
    """Все каналы одним запросом: [(shortUuid, ссылка)]."""
    with _lock:
        return [(r[0], r[1]) for r in _conn.execute("SELECT short_uuid, link FROM links ORDER BY short_uuid")]


def link_cfg(link: str | None) -> dict | None:
    """JSON конфига openflux-ссылки: openflux://v1/ + base64url(raw DEFLATE(JSON)), в нём
    name, key, transports [{type, url}] и т.д. None — не openflux://v1/ или не разобралось."""
    if not link or not link.startswith(LINK_PREFIX):
        return None
    body = link[len(LINK_PREFIX):]
    try:
        cfg = json.loads(zlib.decompress(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)), -15))
    except (ValueError, zlib.error):
        return None
    return cfg if isinstance(cfg, dict) else None
