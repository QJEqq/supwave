"""Пул операторских Яндекс-аккаунтов для авто-создания доков/досок (SQLite).

Идея: «1 мульти-транспорт-канал = 1 юзер», и под каждый канал надо создать
boards-доску и volga-док НА ОПЕРАТОРСКОМ аккаунте (создание требует вход). Один
аккаунт на сотни доков Яндекс прижмёт → держим ПУЛ залитых аккаунтов и
размазываем нагрузку: `pick()` отдаёт самый ненагруженный годный аккаунт и
резервирует его (active_docs += 1), `release()` возвращает при deprovision/ошибке.

Годный — тот, кому Доски сейчас не отказывают: `boards_state` пишут провиженер
(ответ при создании доски) и слежение watch.py (перепроверка по расписанию).
Отказ 403/210 и «нет входа» 201 убирают аккаунт из выбора под доски, пока слежение
не увидит, что вход снова ок; «нет входа» — и из выбора под документ.

Под доску аккаунт берётся не чаще раза в board_gap(): пачку досок подряд с одного
аккаунта Яндекс принимает за бота (в 2026-12 второй createBoard через 12 с получил
отказ 210, а через ~11 минут аккаунт был забанен). Вернулся после отказа — пауза
отсчитывается заново.

Хранилище — та же SQLite, что у [store.py] (STORE_PATH, общий /data-том), но своя
таблица `accounts`. Оператор заливает куки (Ф5 admin-endpoint конвертит его
cookies.txt → base64 cookie-store ядра и кладёт сюда через `add()`); здесь —
только хранение и выбор, формат кук не трогаем.

cookies — base64 cookie-store JSON ядра ({docURL:{name:value}}), ровно то, что
принимают node.conf `cookies=` и `CreateBoard` в ядре.
"""
from __future__ import annotations

import base64
import json
import os
import sqlite3
import threading
import time
from dataclasses import dataclass

import boards_health as bh
import settings

_DB = os.getenv("STORE_PATH", "/data/links.db")
_lock = threading.Lock()

# Потолок живых доков на один аккаунт — чтобы не спалить его массовым созданием.
# 0 = без лимита.
MAX_DOCS_PER_ACCOUNT = int(os.getenv("POOL_MAX_DOCS_PER_ACCOUNT", "40"))


def board_gap() -> int:
    """Пауза между двумя досками на одном аккаунте, секунд (0 — без паузы): ручка режима
    разработчика Досок в «Настройках», пока там не задана — POOL_BOARD_GAP из .env."""
    return settings.knob("board_gap")


_conn = sqlite3.connect(_DB, check_same_thread=False)
_conn.execute(
    """
    CREATE TABLE IF NOT EXISTS accounts (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        label        TEXT,
        cookies      TEXT NOT NULL,
        active_docs  INTEGER NOT NULL DEFAULT 0,
        created_docs INTEGER NOT NULL DEFAULT 0,
        last_used    INTEGER NOT NULL DEFAULT 0
    )
    """
)
# Привязка канала к аккаунту, на котором созданы его boards/volga-доки — чтобы
# при deprovision вернуть аккаунту ёмкость (release). Отдельная таблица, чтобы не
# трогать store.py (links) и сигнатуры provision/deprovision.
_conn.execute(
    "CREATE TABLE IF NOT EXISTS channel_accounts "
    "(short_uuid TEXT PRIMARY KEY, acc_id INTEGER NOT NULL)"
)
# Что Доски отвечают аккаунту (boards_health: ok / refused / signed_out, "" — ещё не
# спрашивали), с какого времени и когда спрашивали; когда на нём последний раз заводили
# доску (от этого времени — пауза board_gap()). Колонки появились в 2026-12: в старой базе
# их нет, добавляем при старте (данные не трогаются). Колонка healthy (ручное «прижат») в
# старой базе остаётся, но не читается: аккаунт из выбора убирает только ответ Досок.
_have = {r[1] for r in _conn.execute("PRAGMA table_info(accounts)")}
for _col, _ddl in (("boards_state", "TEXT NOT NULL DEFAULT ''"),
                   ("boards_since", "INTEGER NOT NULL DEFAULT 0"),
                   ("boards_checked", "INTEGER NOT NULL DEFAULT 0"),
                   ("boards_last", "INTEGER NOT NULL DEFAULT 0")):
    if _col not in _have:
        _conn.execute(f"ALTER TABLE accounts ADD COLUMN {_col} {_ddl}")
# Чей это был вход. Куки обновляют так: аккаунт убрать из пула и залить заново — номер у него
# уже другой, а доски и документы каналов на нём те же. По логину их хозяин и находится.
_conn.execute("CREATE TABLE IF NOT EXISTS account_logins (acc_id INTEGER PRIMARY KEY, login TEXT NOT NULL)")
_conn.commit()


def jar(cookies_b64: str) -> dict | None:
    """Куки аккаунта {имя: значение} из base64 cookie-store ядра; None — не читаются."""
    try:
        raw = json.loads(base64.b64decode(cookies_b64))
    except ValueError:
        return None
    out: dict = {}
    if isinstance(raw, dict):
        for d in raw.values():
            if isinstance(d, dict):
                out.update(d)
    return out or None


def _remember_login(acc_id: int, cookies_b64: str) -> None:
    if (login := (jar(cookies_b64) or {}).get("yandex_login")):
        _conn.execute("INSERT OR IGNORE INTO account_logins(acc_id, login) VALUES(?,?)", (acc_id, str(login)))


for _id, _cookies in _conn.execute("SELECT id, cookies FROM accounts").fetchall():
    _remember_login(_id, _cookies)  # аккаунты, залитые до появления таблицы
_conn.commit()

# Под доску не годится аккаунт, которому Доски отказывают или в котором не видят вход;
# под один документ (без доски) — только без входа: отказ Досок Документы не трогает.
_BAD_FOR_BOARDS = (bh.REFUSED, bh.SIGNED_OUT)
_BAD_ALWAYS = (bh.SIGNED_OUT,)


@dataclass
class Account:
    id: int
    label: str
    cookies: str
    active_docs: int
    created_docs: int
    last_used: int
    boards_state: str = ""   # ok / refused / signed_out ("" — Доски ещё не спрашивали)
    boards_since: int = 0    # с какого времени это состояние (unix-время)
    boards_checked: int = 0  # когда спрашивали последний раз
    boards_last: int = 0     # когда на нём последний раз заводили доску (0 — не заводили)


def _row(r) -> Account:
    return Account(
        id=r[0], label=r[1] or "", cookies=r[2],
        active_docs=r[3], created_docs=r[4], last_used=r[5],
        boards_state=r[6] or "", boards_since=r[7] or 0, boards_checked=r[8] or 0,
        boards_last=r[9] or 0,
    )


_COLS = ("id, label, cookies, active_docs, created_docs, last_used, "
         "boards_state, boards_since, boards_checked, boards_last")


def add(cookies: str, label: str = "") -> int:
    """Залить аккаунт в пул (cookies = base64 cookie-store). → id строки."""
    if not cookies:
        raise ValueError("пустые cookies")
    with _lock:
        cur = _conn.execute(
            "INSERT INTO accounts(label, cookies) VALUES(?,?)", (label, cookies)
        )
        _remember_login(int(cur.lastrowid), cookies)
        _conn.commit()
        return int(cur.lastrowid)


def _usable(need_boards: bool) -> tuple[str, list]:
    """WHERE годных аккаунтов (паузу между досками не считая) и его параметры."""
    bad = _BAD_FOR_BOARDS if need_boards else _BAD_ALWAYS
    where = "boards_state NOT IN (" + ",".join("?" * len(bad)) + ")"
    args: list = list(bad)
    if MAX_DOCS_PER_ACCOUNT > 0:
        where += " AND active_docs < ?"
        args.append(MAX_DOCS_PER_ACCOUNT)
    return where, args


def pick(need_boards: bool = True) -> Account | None:
    """Зарезервировать самый ненагруженный ГОДНЫЙ аккаунт под новый канал.

    Выбор: Доски не отказывают (need_boards=False — под один документ: хотя бы
    видят вход) и (лимит выключен или active_docs < лимита), сортировка по
    active_docs ASC, затем last_used ASC (честная ротация). Под доску — ещё и не на
    паузе: с прошлой доски на аккаунте прошло board_gap() секунд; время новой доски
    (boards_last) ставится тут же. Атомарно (под _lock) инкрементит
    active_docs/created_docs и ставит last_used=now, чтобы параллельные провижны не
    сели на один аккаунт. Нет годных → None (ждать ли паузу — скажет board_wait()).
    """
    now = int(time.time())
    gap = board_gap()
    where, args = _usable(need_boards)
    if need_boards and gap > 0:
        where += " AND boards_last <= ?"
        args.append(now - gap)
    with _lock:
        row = _conn.execute(
            f"SELECT {_COLS} FROM accounts WHERE {where} "
            "ORDER BY active_docs ASC, last_used ASC LIMIT 1",
            args,
        ).fetchone()
        if not row:
            return None
        acc = _row(row)
        if need_boards:
            acc.boards_last = now  # с этой минуты аккаунт на паузе под доски
        _conn.execute(
            "UPDATE accounts SET active_docs=active_docs+1, created_docs=created_docs+1, "
            "last_used=?, boards_last=? WHERE id=?",
            (now, acc.boards_last, acc.id),
        )
        _conn.commit()
    # Возвращаем уже с учётом резерва.
    acc.active_docs += 1
    acc.created_docs += 1
    acc.last_used = now
    return acc


def board_wait() -> int | None:
    """Сколько ждать аккаунт под новую доску: 0 — свободный есть сейчас (или пауза
    выключена); N — годные под доску есть, но все на паузе, ближайший освободится через
    N секунд; None — годных под доску нет вовсе (отказ, нет входа, заняты): ждать нечего."""
    gap = board_gap()
    where, args = _usable(True)
    with _lock:
        row = _conn.execute(f"SELECT MIN(boards_last) FROM accounts WHERE {where}", args).fetchone()
    if row is None or row[0] is None:
        return None
    return max(0, int(row[0]) + gap - int(time.time())) if gap > 0 else 0


def board_free(acc: Account) -> int:
    """Когда у аккаунта кончится пауза между досками (unix-время); 0 — паузы нет (выключена
    или досок на нём ещё не заводили)."""
    gap = board_gap()
    return acc.boards_last + gap if gap > 0 and acc.boards_last else 0


def release(acc_id: int) -> None:
    """Вернуть аккаунт (канал снят / создание не удалось): active_docs -= 1."""
    with _lock:
        _conn.execute(
            "UPDATE accounts SET active_docs = MAX(active_docs-1, 0) WHERE id=?",
            (acc_id,),
        )
        _conn.commit()


def set_boards_state(acc_id: int, state: str) -> str | None:
    """Записать, что Доски ответили аккаунту (boards_health.OK / REFUSED / SIGNED_OUT).
    Время смены (boards_since) двигается, только если состояние поменялось.
    → прежнее состояние ("" — ещё не спрашивали); None — такого аккаунта нет."""
    now = int(time.time())
    with _lock:
        row = _conn.execute("SELECT boards_state FROM accounts WHERE id=?", (acc_id,)).fetchone()
        if row is None:
            return None
        # в SET справа — старые значения строки: CASE сравнивает с прежним состоянием
        _conn.execute(
            "UPDATE accounts SET boards_state=?, boards_checked=?, "
            "boards_since=CASE WHEN boards_state=? THEN boards_since ELSE ? END WHERE id=?",
            (state, now, state, now, acc_id),
        )
        if state == bh.OK and (row[0] or "") in _BAD_FOR_BOARDS:
            # снова пускают после отказа или «нет входа» — под доску не сразу, а после паузы
            _conn.execute("UPDATE accounts SET boards_last=MAX(boards_last, ?) WHERE id=?", (now, acc_id))
        _conn.commit()
    return row[0] or ""


def get(acc_id: int) -> Account | None:
    with _lock:
        row = _conn.execute(
            f"SELECT {_COLS} FROM accounts WHERE id=?", (acc_id,)
        ).fetchone()
    return _row(row) if row else None


def current(acc_id: int | None) -> Account | None:
    """Аккаунт с этим номером, а если его убрали и залили заново — он же под новым номером."""
    if acc_id is None:
        return None
    if (acc := get(acc_id)) is not None:
        return acc
    with _lock:
        row = _conn.execute(
            f"SELECT {_COLS} FROM accounts WHERE id = (SELECT MAX(a.id) FROM accounts a "
            "JOIN account_logins now ON now.acc_id = a.id JOIN account_logins was ON was.login = now.login "
            "WHERE was.acc_id = ?)", (acc_id,)).fetchone()
    return _row(row) if row else None


def all() -> list[Account]:
    """Все аккаунты (для админ-листинга)."""
    with _lock:
        rows = _conn.execute(
            f"SELECT {_COLS} FROM accounts ORDER BY id"
        ).fetchall()
    return [_row(r) for r in rows]


def remove(acc_id: int) -> None:
    with _lock:
        _conn.execute("DELETE FROM accounts WHERE id=?", (acc_id,))
        _conn.commit()


def stats() -> dict:
    """Сводка пула для /admin и health-checks. usable — годны под доски сейчас (Доски не
    отказывают и видят вход), paused — из них на паузе между досками; refused / signed_out —
    сколько получают отказ и сколько без входа; board_wait — см. board_wait()."""
    since = int(time.time()) - board_gap()  # без паузы boards_last > now не бывает: paused = 0
    with _lock:
        total, active, refused, signed_out, usable, paused = _conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(active_docs),0), "
            "COALESCE(SUM(boards_state=?),0), COALESCE(SUM(boards_state=?),0), "
            "COALESCE(SUM(boards_state NOT IN (?,?)),0), "
            "COALESCE(SUM(boards_state NOT IN (?,?) AND boards_last > ?),0) FROM accounts",
            (bh.REFUSED, bh.SIGNED_OUT, bh.REFUSED, bh.SIGNED_OUT, bh.REFUSED, bh.SIGNED_OUT, since),
        ).fetchone()
    return {"total": total, "active_docs": active, "refused": refused, "signed_out": signed_out,
            "usable": usable, "paused": paused, "board_wait": board_wait()}


# ── привязка канал ↔ аккаунт (для release при deprovision) ──────────────────
def bind(short_uuid: str, acc_id: int) -> None:
    with _lock:
        _conn.execute(
            "INSERT INTO channel_accounts(short_uuid, acc_id) VALUES(?,?) "
            "ON CONFLICT(short_uuid) DO UPDATE SET acc_id=excluded.acc_id",
            (short_uuid, acc_id),
        )
        _conn.commit()


def bound_acc(short_uuid: str) -> int | None:
    with _lock:
        row = _conn.execute(
            "SELECT acc_id FROM channel_accounts WHERE short_uuid=?", (short_uuid,)
        ).fetchone()
    return row[0] if row else None


def unbind(short_uuid: str) -> None:
    with _lock:
        _conn.execute("DELETE FROM channel_accounts WHERE short_uuid=?", (short_uuid,))
        _conn.commit()
