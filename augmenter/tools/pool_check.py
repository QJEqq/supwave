"""Проверка аккаунтов пула для Яндекс Досок — разово, из консоли. Для каждого аккаунта:
какие ключевые куки есть (только имена), что о нём записано в пуле (ответ Досок при
последнем создании доски или проверке слежением) и что Доски отвечают на init-csrf прямо
сейчас (с него начинается создание доски). Ничего не создаёт и не меняет, значений кук не
печатает. Первой строкой — тот же запрос без входа: он отличает отказ аккаунту от отказа
адресу панели. Записать свежие ответы в пул — кнопка «Проверить сейчас» в морде (или
слежение само, раз в WATCH_INTERVAL).
Запуск в контейнере аугментера (из папки репозитория на панели):
    docker exec -i augmenter python - < tools/pool_check.py

init-csrf «HTTP 403, код 210» = Доски отказывают аккаунту (под ним и сайт в браузере
отвечает «Forbidden»): так выглядит бан, свежие куки не помогут.
init-csrf «код 201» = Яндекс не видит в этих куках вход: сессия протухла или в выгрузке
нет кук домена .yandex.ru (вход был через ya.ru) — выгрузить заново (см. README, пул).
"""
import base64
import json
import time

import accounts
import boards_health as bh

KEY = ("Session_id", "sessionid2", "L", "yandex_login", "yandexuid")


def describe(status: int, data: dict) -> str:
    state = bh.account_state(status, data)
    if state == bh.OK:
        return "ок, вход живой"
    if state == bh.REFUSED:
        return "HTTP 403, код 210 — Доски отказывают аккаунту"
    if state == bh.SIGNED_OUT:
        return "код 201 — вход не виден (протухла сессия или нет кук .yandex.ru)"
    if status == 0:
        return f"не ответил: {data.get('_error')}"
    return f"HTTP {status}: {json.dumps(data, ensure_ascii=False)[:200]}"


def ago(ts: int) -> str:
    m = int(max(0, time.time() - ts) // 60)
    return f"{m} мин назад" if m < 120 else f"{m // 60} ч назад" if m < 2880 else f"{m // 1440} сут назад"


def stored(a) -> str:
    if not a.boards_state:
        return "Доски о нём не спрашивали"
    return f"записано: {bh.LABEL.get(a.boards_state, a.boards_state)} с {ago(a.boards_since)}"


status, data = bh.init_csrf(None)
print("без входа: " + {
    True: "Доски отвечают как обычно (HTTP 200) — адрес панели в порядке",
    False: "HTTP 403 и без входа — отказывают адресу панели, а не аккаунтам",
    None: f"не ответил ({data.get('_error') or f'HTTP {status}'}) — отказ аккаунту от отказа адресу не отличить",
}[bh.address_ok_status(status)])

for a in accounts.all():
    jar: dict = {}
    try:
        for d in json.loads(base64.b64decode(a.cookies)).values():
            if isinstance(d, dict):
                jar.update(d)
    except ValueError:
        print(f"#{a.id} {a.label}: куки в базе не читаются")
        continue
    have = [k for k in KEY if k in jar]
    lack = [k for k in KEY if k not in jar]
    status, data = bh.init_csrf(jar)
    print(f"#{a.id} {a.label or '—'} ({'в ротации' if a.healthy else 'прижат'}, каналов {a.active_docs}; {stored(a)}): "
          f"кук {len(jar)}, есть {', '.join(have) or '—'}" + (f", НЕТ {', '.join(lack)}" if lack else "")
          + f" → init-csrf сейчас: {describe(status, data)}")
