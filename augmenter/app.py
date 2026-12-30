"""AVACA openflux companion.

- GET /{shortUuid} — проксирует подписку Remnawave и, если юзер ПРОВЕДЁН (есть
  запись в складе), дописывает ЕГО персональную openflux://-строку. Нет записи →
  чистый vless (не тот сквад / не проведён). Это и есть squad-гейтинг.
- фон: reconcile — склад = eligible-юзеры (по целевому скваду), см. reconcile.py.

Зеро-вмешательство: Caddy шлёт сюда ВСЕ запросы на subs, а UA различаем ЗДЕСЬ —
openflux дописываем ТОЛЬКО если UA содержит одну из меток клиентов (settings.ua_markers:
по умолчанию AVACA-Pod от Avaca — правятся в морде). Голый Happ/браузер/боты получают тело апстрима
байт-в-байт. Гейт живёт в коде (в гите), а не в правке
Caddyfile — опечаткой в nano его не сломать, и openflux не утечёт чужим клиентам.

На время перехода, пока reconcile не наполнил склад, OPENFLUX_LINE работает как
общий фоллбэк (поведение MVP). Для строгого пер-юзер squad-гейтинга — очисти его.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import secrets
import time
import zlib
from collections import Counter
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request, Response

import accounts
import admin_ui
import boards_health as bh
import cleanup
import journal
import nodeapi
import nodes
import provisioner
import reconcile
import remnawave
import settings
import store
import updates
import watch

journal.install()  # хвост наших строк журнала — для веб-морды (/admin/log)

UPSTREAM = os.getenv("SUB_UPSTREAM", "http://remnawave-subscription-page:3010").rstrip("/")
FALLBACK = os.getenv("OPENFLUX_LINE", "").strip()  # общий лег, пока склад пуст (MVP)
# UA нашего Pod — только ему дописываем openflux (та же метка, что матчил Caddy-форк).
# Токен админ-эндпоинтов (заливка операторских кук в пул). ПУСТО = эндпоинты
# выключены (никакой открытой заливки кук). Требуем Authorization: Bearer <TOKEN>.
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "").strip()
# Префикс админки — и API, и веб-морды (страница на {ADMIN_PREFIX}/). На домене панели
# его отдаёт Caddy (handle /augmenter* → augmenter:8080), поэтому свой префикс, чтобы не
# пересекаться с путями самой Remnawave.
ADMIN_PREFIX = "/" + (os.getenv("ADMIN_PREFIX", "/admin").strip().strip("/") or "admin")
# Домены, на которых админка вообще отвечает (через запятую), например
# panel.example.com. Пусто — на любом. Задано — на прочих (subs) её «нет» (404).
# Запросы на сам аугментер (curl 127.0.0.1:8080 с панели) пускаются всегда.
ADMIN_HOSTS = {h.strip().lower() for h in os.getenv("ADMIN_HOSTS", "").split(",") if h.strip()}
_LOOPBACK = {"127.0.0.1", "localhost", "[::1]"}

# Страница подписки — за прозрачным прокси (serve): наверх уходит всё, кроме hop-by-hop
# (RFC 9110 §7.6.1) и того, что httpx выставит сам (host, длина), а accept-encoding
# заменяем на identity — тело должно прийти несжатым, чтобы в него можно было дописать.
_HOP_REQUEST = {b"connection", b"keep-alive", b"proxy-authenticate", b"proxy-authorization", b"te",
                b"trailer", b"transfer-encoding", b"upgrade", b"host", b"content-length", b"accept-encoding"}
# В ответе: hop-by-hop и content-encoding (httpx уже разжал тело, если апстрим сжал вопреки identity).
_HOP_RESPONSE = {b"connection", b"keep-alive", b"proxy-authenticate", b"proxy-authorization", b"te",
                 b"trailer", b"transfer-encoding", b"upgrade", b"content-encoding"}
_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
_MAX_BODY = 1 << 20  # странице подписки нечего принимать больше мегабайта


@asynccontextmanager
async def lifespan(app: FastAPI):
    tasks = [
        asyncio.create_task(reconcile.loop()),  # сверка в фоне (no-op при RECONCILE_MODE=off)
        asyncio.create_task(watch.loop()),  # слежение за Досками (спит, пока интервал 0)
        asyncio.create_task(cleanup.loop()),  # удаление ненужных досок и документов с аккаунтов
        asyncio.create_task(updates.loop()),  # не вышла ли новая версия (точка у значка Telegram)
    ]
    yield
    for task in tasks:
        task.cancel()


# Без /docs, /redoc и /openapi.json: домен подписки публичный, а схема API выдавала
# бы и название, и все админ-ручки.
app = FastAPI(title="AVACA openflux companion", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
async def health() -> dict:
    return {"ok": True, "provisioned": len(store.keys())}


# ── админ: пул операторских аккаунтов (Ф5) ──────────────────────────────────
# Объявлено ДО catch-all /{path:path} — иначе GET /admin/* уйдёт в него.
def _host_ok(request: Request) -> bool:
    if not ADMIN_HOSTS:
        return True
    host = (request.headers.get("host") or "").strip().lower()
    host = host[: host.find("]") + 1] if host.startswith("[") else host.split(":", 1)[0]
    return host in ADMIN_HOSTS or host in _LOOPBACK


def _admin_ok(request: Request) -> bool:
    if not ADMIN_TOKEN or not _host_ok(request):
        return False  # выключены (нет ADMIN_TOKEN) или чужой домен (ADMIN_HOSTS)
    auth = request.headers.get("authorization", "")
    tok = auth[7:] if auth[:7].lower() == "bearer " else ""
    return bool(tok) and secrets.compare_digest(tok, ADMIN_TOKEN)


def _netscape_to_jar(text: str) -> dict:
    """Netscape cookies.txt → {name: value} — ТОЛЬКО куки yandex.ru.

    Экспорт бывает полным (все сайты браузера, тысячи кук). Без фильтра в пул
    уехали бы сессии чужих сайтов (а нода слала бы их Яндексу), и одноимённые
    куки склеились бы как попало: Session_id есть и у .ya.ru, и у .yandex.cloud,
    с другими значениями. Поэтому: только домен yandex.ru и его поддомены,
    просроченные — мимо, при совпадении имён доменная .yandex.ru важнее
    поддоменной. Терпим к #HttpOnly_-строкам.
    """
    now = time.time()
    jar: dict = {}
    wide: set = set()  # имена, уже взятые с самого .yandex.ru
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        elif not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7 or not parts[5]:
            continue
        domain, expires, name, value = parts[0].lower(), parts[4], parts[5], parts[6]
        is_wide = domain.lstrip(".") == "yandex.ru"
        if not (is_wide or domain.endswith(".yandex.ru")):
            continue
        if expires.isdigit() and 0 < int(expires) < now:
            continue
        if name in wide and not is_wide:
            continue
        jar[name] = value
        if is_wide:
            wide.add(name)
    return jar


@app.get(ADMIN_PREFIX + "/accounts")
async def admin_list(request: Request):
    if not _admin_ok(request):
        return Response(status_code=404)
    return {
        "stats": accounts.stats(),
        "accounts": [
            {"id": a.id, "label": a.label, "active_docs": a.active_docs,
             "created_docs": a.created_docs, "last_used": a.last_used,
             # что Доски отвечают аккаунту (ok / refused / signed_out, "" — не спрашивали)
             "boards_state": a.boards_state, "boards_since": a.boards_since,
             "boards_checked": a.boards_checked,
             # когда заводили доску и когда кончится пауза между досками (0 — паузы нет)
             "boards_last": a.boards_last, "boards_free": accounts.board_free(a)}
            for a in accounts.all()
        ],
    }


@app.post(ADMIN_PREFIX + "/accounts")
async def admin_add(request: Request, label: str = ""):
    """Залить операторский аккаунт в пул. Тело запроса = Netscape cookies.txt
    (живой вход в Яндекс; годится и полный экспорт браузера — берём только
    yandex.ru), label — метка в query (по умолчанию = yandex_login). Куки кладём
    как base64 cookie-store {"_":{name:value}} — формат, который читают и ядро
    (cookiesUnion), и провиженер (_rekey_cookies)."""
    if not _admin_ok(request):
        return Response(status_code=404)
    raw = (await request.body()).decode("utf-8", "ignore")
    jar = _netscape_to_jar(raw)
    if "Session_id" not in jar:
        raise HTTPException(status_code=400, detail="в куках yandex.ru нет живого Session_id (не залогиненная/просроченная сессия Яндекса)")
    label = label or jar.get("yandex_login", "")
    cookies_b64 = base64.b64encode(json.dumps({"_": jar}).encode()).decode()
    acc_id = accounts.add(cookies_b64, label)
    print(f"[admin] + аккаунт #{acc_id} «{label}» в пул: кук yandex.ru {len(jar)}", flush=True)
    return {"ok": True, "id": acc_id, "label": label, "cookies": len(jar),
            "sessionid2": "sessionid2" in jar}


@app.delete(ADMIN_PREFIX + "/accounts/{acc_id}")
async def admin_delete(acc_id: int, request: Request):
    if not _admin_ok(request):
        return Response(status_code=404)
    accounts.remove(acc_id)
    print(f"[admin] - аккаунт #{acc_id} убран из пула", flush=True)
    return {"ok": True, "id": acc_id}


# ── админ: ноды-агенты (ofnode в Docker, как remnanode) ───────────────────────
@app.post(ADMIN_PREFIX + "/nodes")
async def admin_node_add(request: Request, address: str = "", name: str = "", port: int = 2223):
    """Завести ноду → compose для неё (SECRET_KEY внутри). На ноде
    `docker compose up -d`, дальше аугментер сам ходит к ней по HTTPS."""
    if not _admin_ok(request):
        return Response(status_code=404)
    try:
        node = nodes.create(name, address, port)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    print(f"[admin] + нода {node.name} ({node.address}:{node.port}) — выдан compose", flush=True)
    return {"ok": True, "id": node.id, "name": node.name, "address": node.address,
            "port": node.port, "compose": nodes.compose(node)}


@app.get(ADMIN_PREFIX + "/nodes")
async def admin_node_list(request: Request):
    """Ноды со статусом: отвечает ли агент, версия, ядро, сколько каналов."""
    if not _admin_ok(request):
        return Response(status_code=404)
    load = nodes.load()
    all_nodes = nodes.all()
    core = await asyncio.to_thread(provisioner.core_sha)  # на нодах должно быть оно (заливает reconcile)

    async def state(n):
        try:
            h = await nodeapi.health(n, timeout=4)
            return {"connected": True, "agent": h.get("agent"), "core": (h.get("core") or "")[:12],
                    "core_from": h.get("core_from", "image"), "core_current": h.get("core") == core,
                    "channels_on_node": h.get("channels")}
        except nodeapi.NodeError as error:
            return {"connected": False, "error": str(error)}

    states = await asyncio.gather(*(state(n) for n in all_nodes))
    return {"nodes": [{"id": n.id, "name": n.name, "address": n.address, "port": n.port, "created": n.created,
                       "channels": load.get(n.id, 0), "status": _node_status(st, n.created), **st}
                      for n, st in zip(all_nodes, states)]}


@app.get(ADMIN_PREFIX + "/nodes/{node_id}/compose")
async def admin_node_compose(node_id: int, request: Request):
    if not _admin_ok(request):
        return Response(status_code=404)
    node = nodes.get(node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="нет такой ноды")
    return Response(content=nodes.compose(node), media_type="text/yaml")


@app.delete(ADMIN_PREFIX + "/nodes/{node_id}")
async def admin_node_delete(node_id: int, request: Request):
    """Убрать ноду из панели, даже если она молчит. Её каналы переедут на другие ноды — в фоне,
    с прежними доской, документом и ключом."""
    if not _admin_ok(request):
        return Response(status_code=404)
    node = nodes.get(node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="нет такой ноды")
    left = sum(nid == node_id for su, nid in nodes.bindings().items() if su in store.keys())
    nodes.remove(node_id)
    print(f"[admin] - нода {node.name} убрана из панели" + (f", переношу её каналы: {left}" if left else ""), flush=True)
    _spawn(reconcile.rehome(), "перенос каналов с убранной ноды")
    return {"ok": True, "id": node_id, "channels": left}


# ── админ: сводка, каналы, сверка, журнал (для веб-морды) ────────────────────
_REPROVISIONING: set[str] = set()  # каналы, которые пересоздаются прямо сейчас
_TASKS: set[asyncio.Task] = set()  # держим ссылки, чтобы фоновые задачи не собрал GC


def _spawn(coro, what: str) -> None:
    async def run():
        try:
            await coro
        except Exception as error:  # noqa: BLE001 — фон не должен падать молча
            print(f"[admin] {what}: {error}", flush=True)
    task = asyncio.create_task(run())
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


NODE_FRESH = 15 * 60  # нода, заведённая так недавно, ещё «поднимается», а не offline


def _node_status(st: dict, created: int) -> str:
    """online — агент отвечает и ядро на нём наше; processing — поднимается (ядро
    ещё обновится на сверке, или ноду только завели и compose пока не запущен);
    offline — не отвечает."""
    if st.get("connected"):
        return "online" if st.get("core_current") else "processing"
    return "processing" if time.time() - created < NODE_FRESH else "offline"


# канала сейчас нет (store.down): ни один носитель не создался / ждёт доску / не завёлся
_DOWN_STATUS = {"carriers": "no_carriers", "wait": "processing", "error": "offline"}


def _channel_status(state, busy: bool, stats) -> str:
    """online — ядро канала работает и хоть один носитель поднят; processing —
    поднимается (пересоздаётся, перезапускается, носители ещё заходят);
    offline — канала нет на ноде, он остановлен или нода не отвечает."""
    if busy:
        return "processing"
    if state in ("restarting", "moving"):
        return "processing"
    if state != "running":
        return "offline"
    carriers = (stats or {}).get("carriers") or []
    if carriers and not any(c.get("up") for c in carriers):
        return "processing"
    return "online"


@app.get(ADMIN_PREFIX + "/summary")
async def admin_summary(request: Request):
    """Режимы и счётчики — шапка веб-морды."""
    if not _admin_ok(request):
        return Response(status_code=404)
    try:
        prios = provisioner._priorities()
        if not provisioner.DIRECT:
            prios.pop("direct", None)
    except RuntimeError as error:
        prios = {"error": str(error)}
    return {
        "reconcile": {"mode": reconcile.MODE, "interval": reconcile.INTERVAL, **reconcile.STATE},
        "provision_mode": "stub" if provisioner.STUB else "real",
        "node_mode": provisioner.NODE_MODE, "direct": provisioner.DIRECT, "priorities": prios,
        "node_image": nodes.NODE_IMAGE, "panel_ip": nodes.PANEL_IP,
        "squads": settings.squads(), "link_name": settings.link_name(), "ua_markers": settings.ua_markers(),
        "pool": accounts.stats(), "pool_max_docs": accounts.MAX_DOCS_PER_ACCOUNT,
        "pool_board_gap": accounts.board_gap(),
        "watch": watch.summary(),
        "nodes": len(nodes.all()), "channels": len(store.keys()),
        "channels_down": dict(Counter(rec["kind"] for rec in store.down().values())),
        "channels_paused": len(store.paused()),
        "cleanup": cleanup.stats(),
        "version": updates.state(),
        "core": (await asyncio.to_thread(provisioner.core_sha))[:12],
    }


@app.get(ADMIN_PREFIX + "/channels")
async def admin_channels(request: Request):
    """Каналы юзеров: где живут (нода, аккаунт пула) и что с ядром канала на ноде. Канал,
    которого сейчас нет (не завёлся или выключены все носители), тоже здесь — с причиной
    (down); на паузе, пока юзеру он не положен, — тоже (paused)."""
    if not _admin_ok(request):
        return Response(status_code=404)
    node_by_id = {n.id: n for n in nodes.all()}
    acc_by_id = {a.id: a for a in accounts.all()}

    async def on_node(n):
        try:
            return n.id, {c["channel"]: c for c in await nodeapi.channels(n, timeout=5)}
        except nodeapi.NodeError:
            return n.id, None  # нода не ответила: состояние неизвестно

    live = dict(await asyncio.gather(*(on_node(n) for n in node_by_id.values())))
    names = await remnawave.usernames()  # для поиска по имени юзера
    own = settings.channel_overrides()
    watched, down, paused = watch.boards(), store.down(), store.paused()
    rows = []
    for su in sorted(store.keys() | down.keys() | paused.keys() | _REPROVISIONING):
        busy = su in _REPROVISIONING
        gone = None if busy else down.get(su)  # пока пересоздаётся, ещё не ясно, вышло ли
        rest = paused.get(su)
        ch = provisioner._channel(su)
        link = rest["link"] if rest else store.get(su)
        nid, aid = nodes.bound(su), accounts.bound_acc(su)
        node, acc = node_by_id.get(nid), acc_by_id.get(aid)
        st, state = None, None
        if node is not None:
            if live.get(nid) is None:
                state = "unknown"
            else:
                st = live[nid].get(ch)
                state = st["state"] if st else "missing"
        elif nid is not None:
            state = "moving"  # его ноду убрали из панели, а на другую он ещё не встал
        rows.append({
            "short_uuid": su, "user": names.get(su) or None, "channel": ch,
            "node_id": nid, "node": node.name if node else None,
            "account_id": aid, "account": (acc.label or f"#{acc.id}") if acc else None,
            "state": state, "restarts": (st or {}).get("restarts", 0), "last_exit": (st or {}).get("last_exit"),
            "busy": busy,
            "status": "paused" if rest else _DOWN_STATUS[gone["kind"]] if gone
                      else _channel_status(state, busy, (st or {}).get("stats")),
            # канала сейчас нет: kind (reconcile.mark_down), why — почему, since — с какого времени,
            # at — последняя попытка, tries — сколько их, retry — когда сверка попробует сама
            "down": {**{k: gone[k] for k in ("kind", "why", "since", "at", "tries")},
                     "retry": reconcile.next_try(su, gone)} if gone else None,
            # канал на паузе: why — почему не положен ("" — снова положен, но ещё не вернулся),
            # since — с какого времени, error — что не вышло (снять с ноды или вернуть), delete_at —
            # когда снимется насовсем
            "paused": {"why": remnawave.WHY.get(rest["why"], ""), "since": rest["since"], "error": rest["error"],
                       "delete_at": reconcile.delete_at(rest)} if rest else None,
            # агент ≥ 0.3.0: снимок ядра канала (носители, трафик, клиент), вход
            # оператора на документах, CPU/память ядра, когда оно запущено
            "stats": (st or {}).get("stats"), "signin": (st or {}).get("signin") or [],
            "cpu": (st or {}).get("cpu"), "rss": (st or {}).get("rss"), "since": (st or {}).get("since"),
            # носители: что в ссылке канала сейчас, что выбрано ему в морде (None — по умолчанию)
            "carriers": _link_carriers(link), "own_carriers": own.get(su),
            # доска канала: {hash, state, since, checked, created, node} — что знает слежение и
            # сидит ли на ней сейчас ядро канала (node: up/down/unknown); None — доски нет
            "board": watch.channel_board(link, watched, watch.node_board(st)),
        })
    return {"channels": rows, "default_carriers": settings.carriers()["carriers"], "redo": dict(REDO)}


@app.get(ADMIN_PREFIX + "/channels/{short_uuid}/log")
async def admin_channel_log(short_uuid: str, request: Request):
    """Последние строки ядра канала (с агента ноды, ≥ 0.3.0)."""
    if not _admin_ok(request):
        return Response(status_code=404)
    node = nodes.get(nodes.bound(short_uuid) or 0)
    if node is None:
        raise HTTPException(status_code=404, detail="канал не на ноде-агенте")
    try:
        return {"lines": await nodeapi.channel_log(node, provisioner._channel(short_uuid))}
    except nodeapi.NodeError as error:
        if error.code in (404, 405) and "такого канала" not in str(error):
            raise HTTPException(status_code=409, detail="агент ноды старый — обнови образ ноды (docker compose pull)")
        raise HTTPException(status_code=502, detail=str(error))


@app.get(ADMIN_PREFIX + "/channels/{short_uuid}/link")
async def admin_channel_link(short_uuid: str, request: Request):
    if not _admin_ok(request):
        return Response(status_code=404)
    link = store.get(short_uuid)
    if not link:
        raise HTTPException(status_code=404, detail="нет такого канала")
    return {"link": link}


def _check_board_wait(short_uuid: str, want: list | None = None) -> None:
    """Канал с доской, а все годные аккаунты на паузе между досками → 409: пересоздать сейчас —
    снять рабочий канал и оставить юзера без него до конца паузы."""
    if (wait := provisioner.board_wait(short_uuid, want)):
        raise HTTPException(status_code=409, detail=provisioner.pause_text(wait) + " — пересоздай канал после паузы")


async def _check_place() -> None:
    """Канал снять можно, а завести негде: не отвечает ни одна нода → 502, рабочий канал не трогаем."""
    try:
        await provisioner._pick_agent()
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail=str(error))


def _check_listed(su: str) -> None:
    """Канал есть в списке морды и его можно пересоздать: заведён или не завёлся и ждёт
    (store.down). Нет — 404; на паузе — 409: юзеру он сейчас не положен."""
    if store.is_paused(su):
        raise HTTPException(status_code=409, detail="канал на паузе: он вернётся сам, когда снова будет положен юзеру")
    if su not in store.keys() and su not in store.down():
        raise HTTPException(status_code=404, detail="нет такого канала")


async def _reprovision(su: str) -> bool:
    """Снять канал и завести заново (под замком сверки). Не завёлся — остаётся в списке с
    причиной (reconcile.mark_down), дальше его пробует сверка. Все носители выключены — только
    снять. → False — заводить рано: каналу нужна доска, а все годные аккаунты на паузе между
    досками (паузу заняла сверка, пока ждали замка) — или уже незачем: канал встал на паузу.
    Работающий канал при этом не тронут."""
    try:
        async with reconcile.LOCK:
            if store.is_paused(su):  # пока ждали очереди, юзеру стало не положено
                print(f"[admin] {su}: не пересоздаю — канал встал на паузу", flush=True)
                return False
            alive = su in store.keys()
            # пока ждали очереди, паузу могла занять сверка — тогда старый канал не снимаем
            if (wait := provisioner.board_wait(su)):
                print(f"[admin] {su}: не пересоздаю — {provisioner.pause_text(wait)}", flush=True)
                if not alive:  # снимать нечего — пусть ждёт доску в списке, заведёт сверка
                    reconcile.mark_down(su, provisioner.Deferred(wait))
                return False
            print(f"[admin] {su}: пересоздаю канал", flush=True)
            if alive and provisioner.chosen(su):
                await provisioner._pick_agent()
            if alive or nodes.bound(su) is not None:
                await provisioner.deprovision(su, leave=True)
            # с этой строки канала нет, но он в списке — даже если панель прямо сейчас перезапустят
            reconcile.mark_down(su, RuntimeError("пересоздание прервалось"))
            try:
                link = await provisioner.provision(su)
            except Exception as error:
                reconcile.mark_down(su, error)
                if provisioner.chosen(su):
                    raise
                print(f"[admin] {su}: носители выключены, канал снят", flush=True)  # не сбой: так и выбрано
                return True
            store.put(su, link)
            print(f"[admin] {su}: канал пересоздан", flush=True)
            return True
    finally:
        _REPROVISIONING.discard(su)


# ── пересоздать разом каналы с удалённой доской ─────────────────────────────
# Кнопка в «Каналах»: каналы, чью доску удалил Яндекс (так её видело слежение), пересоздаются
# по одному, в фоне, с носителями, выбранными каналу сейчас. Нужна доска, а все годные аккаунты
# на паузе между досками — очередь ждёт паузу, а канал до своей очереди работает как был.
REDO: dict = {"running": False, "stopping": False, "total": 0, "done": 0, "failed": 0, "skipped": 0,
              "current": None, "wait_until": None, "started": None, "finished": None}
REDO_TICK = 30  # как часто очередь, ждущая паузу, перепроверяет пул и настройки, с


def _board_dead(su: str, known: dict | None = None) -> bool:
    """Доска канала удалена Яндексом (по слежению)."""
    board = watch.channel_board(store.get(su), known)
    return bool(board) and board["state"] == bh.DELETED


async def _nap(sec: float) -> None:
    """Подождать до sec секунд; «Остановить» будит сразу."""
    end = time.monotonic() + sec
    while not REDO["stopping"] and (left := end - time.monotonic()) > 0:
        await asyncio.sleep(min(1.0, left))


async def _redo_dead(queue: list[str]) -> None:
    print(f"[admin] пересоздаю каналы с удалённой доской: {len(queue)}", flush=True)
    try:
        for su in queue:
            if REDO["stopping"]:
                break
            # пока очередь шла, канал могли снять или пересоздать вручную
            if su not in store.keys() or su in _REPROVISIONING or not _board_dead(su):
                REDO["skipped"] += 1
                continue
            while not REDO["stopping"]:
                if (wait := provisioner.board_wait(su)):
                    REDO["wait_until"] = time.time() + wait
                    await _nap(min(wait, REDO_TICK))
                    continue
                REDO["wait_until"] = None
                if su not in store.keys() or su in _REPROVISIONING or not _board_dead(su):
                    REDO["skipped"] += 1  # пока ждали паузу, канал сняли или пересоздали вручную
                    break
                REDO["current"] = su
                _REPROVISIONING.add(su)
                try:
                    did = await _reprovision(su)
                except Exception as error:  # noqa: BLE001 — один канал не останавливает очередь
                    REDO["failed"] += 1
                    print(f"[admin] {su}: не пересоздался — {error}", flush=True)
                    break
                finally:
                    REDO["current"] = None
                if did:
                    REDO["done"] += 1
                    break
                await _nap(1)  # паузу заняла сверка, пока ждали замка, — ждём следующую
    finally:
        REDO.update(running=False, current=None, wait_until=None, finished=time.time())
        print(f"[admin] каналы с удалённой доской: пересоздано {REDO['done']} из {REDO['total']}"
              + (f", ошибок {REDO['failed']}" if REDO["failed"] else "")
              + (f", уже не нужно {REDO['skipped']}" if REDO["skipped"] else "")
              + (" — очередь остановлена" if REDO["stopping"] else ""), flush=True)


@app.post(ADMIN_PREFIX + "/redo-dead")
async def admin_redo_dead(request: Request):
    """Пересоздать разом каналы с удалённой доской (см. REDO). Ход — в /channels (redo) и в журнале."""
    if not _admin_ok(request):
        return Response(status_code=404)
    if REDO["running"]:
        return {"ok": True, "busy": True}
    known = watch.boards()
    queue = [su for su in sorted(store.keys()) if su not in _REPROVISIONING and _board_dead(su, known)]
    if not queue:
        raise HTTPException(status_code=409, detail="каналов с удалённой доской нет")
    REDO.update(running=True, stopping=False, total=len(queue), done=0, failed=0, skipped=0, current=None,
                wait_until=None, started=time.time(), finished=None)
    _spawn(_redo_dead(queue), "пересоздание каналов с удалённой доской")
    return {"ok": True, "started": True, "total": len(queue)}


@app.delete(ADMIN_PREFIX + "/redo-dead")
async def admin_redo_stop(request: Request):
    """Остановить очередь: канал, который пересоздаётся прямо сейчас, доделается."""
    if not _admin_ok(request):
        return Response(status_code=404)
    if REDO["running"] and not REDO["stopping"]:
        REDO["stopping"] = True
        print("[admin] очередь пересоздания каналов с удалённой доской: останавливаю", flush=True)
    return {"ok": True, "running": REDO["running"]}


@app.post(ADMIN_PREFIX + "/channels/{short_uuid}/reprovision")
async def admin_channel_reprovision(short_uuid: str, request: Request):
    """Снять канал и завести заново (новые доска/док, новый ключ — ссылка у юзера
    обновится со следующей подпиской). Не вышло — канал остаётся в списке с причиной, а
    пробовать дальше будет сверка."""
    if not _admin_ok(request):
        return Response(status_code=404)
    _check_listed(short_uuid)
    if short_uuid in store.keys():
        await _check_place()
    if short_uuid not in _REPROVISIONING:
        if short_uuid in store.keys():
            _check_board_wait(short_uuid)
        _REPROVISIONING.add(short_uuid)
        _spawn(_reprovision(short_uuid), f"{short_uuid}: не пересоздался")
    return {"ok": True, "busy": reconcile.LOCK.locked()}


@app.delete(ADMIN_PREFIX + "/channels/{short_uuid}")
async def admin_channel_delete(short_uuid: str, request: Request):
    """Снять канал на паузе насовсем, не дожидаясь срока: вместе с доской и документом.
    Работающий так не снять — сверка завела бы его снова."""
    if not _admin_ok(request):
        return Response(status_code=404)
    if reconcile.LOCK.locked():
        raise HTTPException(status_code=409, detail="идёт сверка — повтори, когда закончится")
    async with reconcile.LOCK:
        if not store.is_paused(short_uuid):
            raise HTTPException(status_code=409, detail="канал не на паузе")
        try:
            await reconcile.drop(short_uuid)
        except Exception as error:  # noqa: BLE001 — нода молчит: канал остаётся на паузе, как был
            raise HTTPException(status_code=502, detail=str(error) or type(error).__name__)
    print(f"[admin] - {short_uuid}: канал на паузе снят насовсем", flush=True)
    return {"ok": True}


def _carriers_body(body, empty_ok: bool = False) -> list[str]:
    """Тело {carriers: [тип, …]} → список носителей (хоть один, если direct выключен;
    empty_ok — можно и ни одного)."""
    raw = body.get("carriers") if isinstance(body, dict) else None
    if not isinstance(raw, list) or not all(isinstance(c, str) for c in raw):
        raise HTTPException(status_code=400, detail="carriers: список из " + ", ".join(settings.CARRIERS))
    bad = [c for c in raw if c not in settings.CARRIERS]
    if bad:
        raise HTTPException(status_code=400, detail=f"неизвестный носитель: {bad[0][:20]!r}")
    out = settings.clean_carriers(raw)
    if not out and not provisioner.DIRECT and not empty_ok:
        raise HTTPException(status_code=400, detail="без direct каналу нужен хоть один носитель")
    return out


@app.put(ADMIN_PREFIX + "/channels/{short_uuid}/carriers")
async def admin_channel_carriers(short_uuid: str, request: Request):
    """Свои носители канала: {carriers: [boards|telemost|vyandex|cupsonline|avito, …]} или
    {carriers: null} — как по умолчанию. Канал пересоздаётся с ними (новая ссылка
    уйдёт юзеру со следующей подпиской). {carriers: []} — выключить все: канал снимется с
    ноды и останется в списке без носителей."""
    if not _admin_ok(request):
        return Response(status_code=404)
    _check_listed(short_uuid)
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="тело — JSON")
    own = None if isinstance(body, dict) and body.get("carriers") is None else _carriers_body(body, empty_ok=True)
    if short_uuid in store.keys() and own != []:  # выключить все носители можно и на молчащей ноде
        await _check_place()
    if short_uuid in _REPROVISIONING:
        raise HTTPException(status_code=409, detail="канал уже пересоздаётся — дождись")
    if short_uuid in store.keys():  # канала и так нет — беречь нечего, пусть ждёт доску
        _check_board_wait(short_uuid, settings.carriers()["carriers"] if own is None else own)  # до записи выбора
    settings.set_channel_carriers(short_uuid, own)
    print(f"[admin] {short_uuid}: носители — "
          + ("по умолчанию" if own is None else ", ".join(own) or "выключены все"), flush=True)
    _REPROVISIONING.add(short_uuid)
    _spawn(_reprovision(short_uuid), f"{short_uuid}: не пересоздался")
    return {"ok": True, "carriers": settings.carriers_for(short_uuid), "own": own, "busy": reconcile.LOCK.locked()}


@app.put(ADMIN_PREFIX + "/channels/{short_uuid}/node")
async def admin_channel_node(short_uuid: str, request: Request):
    """Перенести канал на другую ноду: {node: id}. Доска, документ, комнаты и ключ едут с ним, поэтому
    без direct не меняется и ссылка. Не встал на новой — остаётся на прежней."""
    if not _admin_ok(request):
        return Response(status_code=404)
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="тело — JSON")
    nid = body.get("node") if isinstance(body, dict) else None
    node = nodes.get(nid) if type(nid) is int else None
    if node is None:
        raise HTTPException(status_code=404, detail="нет такой ноды")
    _check_listed(short_uuid)
    was = nodes.bound(short_uuid)
    if store.get(short_uuid) is None or was is None:
        raise HTTPException(status_code=409, detail="канал сейчас не на ноде — переносить нечего")
    if was == node.id:
        raise HTTPException(status_code=409, detail=f"канал и так на ноде {node.name}")
    if short_uuid in _REPROVISIONING:
        raise HTTPException(status_code=409, detail="канал пересоздаётся — дождись")
    if reconcile.LOCK.locked():
        raise HTTPException(status_code=409, detail="идёт сверка — повтори, когда закончится")
    async with reconcile.LOCK:
        try:
            await reconcile.move(short_uuid, node.id)
        except provisioner.Stale as stale:
            raise HTTPException(status_code=409, detail=f"{stale} — пересоздай канал")
        except Exception as error:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=str(error) or type(error).__name__)
    print(f"[admin] {short_uuid}: канал перенесён на {node.name}", flush=True)
    return {"ok": True, "node": node.name}


@app.post(ADMIN_PREFIX + "/reconcile")
async def admin_reconcile(request: Request):
    """Сверить сейчас, не дожидаясь RECONCILE_INTERVAL. Каналы, которые раньше не завелись,
    пробуются все, даже если их пауза между попытками ещё не прошла."""
    if not _admin_ok(request):
        return Response(status_code=404)
    if reconcile.MODE == "off":
        raise HTTPException(status_code=409, detail="сверка выключена (RECONCILE_MODE=off)")
    if reconcile.LOCK.locked():
        return {"ok": True, "busy": True}
    _spawn(reconcile.reconcile_once(force=True), "сверка")
    return {"ok": True, "started": True}


@app.post(ADMIN_PREFIX + "/watch/run")
async def admin_watch_run(request: Request):
    """Проверить доски каналов (сначала у нод, см. watch.py) и все аккаунты пула сейчас, не
    дожидаясь расписания (работает и при интервале 0). Итог — в журнале и в /summary (watch)."""
    if not _admin_ok(request):
        return Response(status_code=404)
    if watch.LOCK.locked():
        return {"ok": True, "busy": True}
    _spawn(watch.run_once(full=True), "проверка Досок")
    return {"ok": True, "started": True}


@app.get(ADMIN_PREFIX + "/settings")
async def admin_settings(request: Request):
    """Настройки из морды (поверх .env): кому openflux, имя ссылки, клиенты, носители и
    ручки Досок."""
    if not _admin_ok(request):
        return Response(status_code=404)
    return {"squads": settings.squads(), "link_name": settings.link_name(), "ua_markers": settings.ua_markers(),
            "carriers": settings.carriers(), "carrier_types": list(settings.CARRIERS), "direct": provisioner.DIRECT,
            "knobs": settings.knobs(),
            "env": {"squads": settings.ENV_SQUADS, "link_name": settings.ENV_LINK_NAME, "ua_markers": settings.ENV_UA,
                    "carriers": settings.ENV_CARRIERS}}


_PRINTABLE = re.compile(r"[^\x00-\x1f\x7f]+")
# Ручки, секунды: 0 — выключено, иначе от и до; подпись — для журнала.
_KNOB_RANGE = {"board_gap": (60, 86400, "пауза между досками"),
               "watch_interval": (60, 86400, "проверка досок"),
               "watch_account_interval": (300, 86400, "проверка аккаунтов"),
               "pause_keep": (86400, 365 * 86400, "хранить канал на паузе")}


def _span(sec: int) -> str:
    return "выкл." if not sec else f"{sec // 86400} дн" if sec % 86400 == 0 else f"{sec // 60} мин"


def _text(v, what: str, lo: int, hi: int) -> str:
    s = str(v if v is not None else "").strip()
    if not (lo <= len(s) <= hi) or (s and not _PRINTABLE.fullmatch(s)):
        raise HTTPException(status_code=400, detail=f"{what}: от {lo} до {hi} символов, без управляющих")
    return s


@app.put(ADMIN_PREFIX + "/settings")
async def admin_settings_put(request: Request):
    """Сохранить, что пришло: squads {mode: all|squads, squads: [uuid], names: [имя]},
    link_name (шаблон, {node} — имя ноды), ua_markers [метка], knobs {board_gap|watch_interval|
    watch_account_interval|pause_keep: с}, carriers [носитель] (носители новых каналов;
    заведённые каналы не трогаются)."""
    if not _admin_ok(request):
        return Response(status_code=404)
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="тело — JSON")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="тело — JSON-объект")
    done = []
    if "squads" in body:
        sq = body["squads"] if isinstance(body["squads"], dict) else {}
        mode = sq.get("mode")
        if mode not in ("all", "squads"):
            raise HTTPException(status_code=400, detail="squads.mode: all или squads")
        uuids = [_text(u, "сквад", 1, 100) for u in (sq.get("squads") or [])][:100]
        names = [_text(n, "имя сквада", 1, 100) for n in (sq.get("names") or [])][:100]
        settings.set_squads(mode, uuids, names)
        done.append("openflux — всем активным" if mode == "all" else "openflux — сквадам: " + (", ".join(names or uuids) or "никому"))
    if "link_name" in body:
        name = _text(body["link_name"], "имя ссылки", 0, 64)
        settings.set_link_name(name)
        done.append(f"имя ссылки «{name or 'как завёл провиженер'}»")
    if "ua_markers" in body:
        raw = body["ua_markers"] if isinstance(body["ua_markers"], list) else []
        markers = list(dict.fromkeys(_text(m, "метка клиента", 2, 64) for m in raw))[:20]
        settings.set_ua_markers(markers)
        done.append("клиенты: " + (", ".join(markers) or "никто"))
    if "knobs" in body:
        raw = body["knobs"]
        if not isinstance(raw, dict) or not raw or any(k not in _KNOB_RANGE for k in raw):
            raise HTTPException(status_code=400, detail="knobs: " + ", ".join(_KNOB_RANGE))
        for name, v in raw.items():  # сначала проверить все, потом сохранять
            lo, hi, _ = _KNOB_RANGE[name]
            if not isinstance(v, int) or isinstance(v, bool) or not (v == 0 or lo <= v <= hi):
                raise HTTPException(status_code=400, detail=f"{name}: 0 или от {lo} до {hi} с")
        for name, v in raw.items():
            settings.set_knob(name, v)
        done.append(", ".join(f"{_KNOB_RANGE[n][2]} — {_span(v)}" for n, v in raw.items()))
    if "carriers" in body:
        carriers = _carriers_body(body)
        settings.set_carriers(carriers)
        done.append("носители новых каналов: " + (", ".join(carriers) or "только direct"))
    if done:
        print("[admin] настройки: " + "; ".join(done), flush=True)
    return await admin_settings(request)


@app.get(ADMIN_PREFIX + "/squads")
async def admin_squads(request: Request):
    """Сквады из Remnawave — выбирать в морде, кому openflux."""
    if not _admin_ok(request):
        return Response(status_code=404)
    try:
        return {"squads": await remnawave.squads(), "selected": settings.squads()}
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail=f"Remnawave не отдал список: {error}")


@app.get(ADMIN_PREFIX + "/log")
async def admin_log(request: Request, n: int = 300):
    if not _admin_ok(request):
        return Response(status_code=404)
    return {"lines": [{"t": t, "line": line} for t, line in journal.tail(max(1, min(n, 500)))]}


# ── веб-морда: одна страница; данные она берёт из {ADMIN_PREFIX}/* по токену ──────
# Страница без данных и без токена внутри: токен вводится на ней и живёт только в
# браузере. Адрес — {ADMIN_PREFIX}/, API рядом под тем же префиксом (страница сама
# берёт его из своего адреса). Нет ADMIN_TOKEN — нет и её; чужой домен — 404.
_UI_PATH = ADMIN_PREFIX + "/"
_UI_HEADERS = {
    "Content-Security-Policy": ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; "
                                "frame-ancestors 'none'"),
    "Referrer-Policy": "no-referrer", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
}

if ADMIN_TOKEN:
    @app.get(_UI_PATH, include_in_schema=False)
    async def admin_ui_page(request: Request):
        if not _host_ok(request):
            return Response(status_code=404)
        return Response(content=admin_ui.PAGE, media_type="text/html; charset=utf-8", headers=_UI_HEADERS)

    @app.get(ADMIN_PREFIX, include_in_schema=False)
    async def admin_ui_redirect(request: Request):
        if not _host_ok(request):
            return Response(status_code=404)
        return Response(status_code=307, headers={"Location": _UI_PATH})


# Сканеры долбят /.env, /.git/config, /wp-login.php, *.php — таких путей у страницы
# подписки нет: сразу 404, не дёргая апстрим.
_JUNK = re.compile(r"(\.|wp-)|.*\.php$", re.IGNORECASE)


@app.api_route("/{path:path}", methods=_METHODS)
async def serve(path: str, request: Request):
    """Всё, что не админка, — к странице подписки Remnawave, как было до аугментера:
    любой метод, все заголовки клиента, редиректы и заголовки ответа — как есть.
    openflux дописывается только в ответ на GET /<shortUuid> клиентам с меткой в UA.

    Прозрачность — не украшение. Remnawave читает не только User-Agent: по x-hwid и
    x-device-* считает лимит устройств, и подписка юзера с лимитом без них приходит
    пустой — на любом устройстве и в любом клиенте. Страница в браузере ходит за
    данными не только GET'ом. Заголовок ответа с UTF-8 при пересборке через Starlette
    (latin-1) ронял ответ в 500. Всё это раньше и ломалось."""
    short_uuid = path.split("/", 1)[0]
    is_sub = bool(re.fullmatch(r"[A-Za-z0-9_-]{8,64}", short_uuid))
    if not is_sub and _JUNK.match(path):
        return Response(status_code=404)
    # UA-гейт ЗДЕСЬ, а не в Caddy: openflux дописываем только Pod'у, прочим —
    # тело апстрима как есть (зеро-вмешательство для чужих клиентов).
    ua = request.headers.get("user-agent", "")
    is_pod = any(m in ua for m in settings.ua_markers())

    # Наверх — всё, что прислал клиент, кроме hop-by-hop и того, что httpx ставит сам.
    headers = [(k, v) for k, v in request.headers.raw if k.lower() not in _HOP_REQUEST]
    headers.append((b"accept-encoding", b"identity"))  # без gzip — чтобы не разжимать тело
    content = None
    if request.method not in ("GET", "HEAD"):
        content = await _read_body(request)
        if content is None:
            return Response(status_code=413)
    # Путь и query — сырыми, как пришли: повторы ключей и %-кодировка не теряются.
    target = UPSTREAM + (request.scope.get("raw_path") or f"/{path}".encode()).decode("latin-1")
    if request.url.query:
        target += "?" + request.url.query
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            up = await client.request(request.method, target, headers=headers, content=content,
                                      follow_redirects=False)
    except httpx.TransportError:
        # апстрим (sub-page) оборвал соединение / не ответил — чистый 502 без трейсбека
        return Response(content=b"upstream unavailable", status_code=502)

    body = up.content
    if request.method == "GET" and is_sub and is_pod and up.status_code == 200:
        # пер-юзер из склада, иначе общий (MVP) — но не тому, чей канал на паузе
        link = store.get(short_uuid) or ("" if store.is_paused(short_uuid) else FALLBACK)
        link = _named(link, short_uuid) if link else link
        if link:
            body = _inject(body, link)

    # Заголовки ответа — сырыми байтами: каждый повтор (Set-Cookie) на месте и ничего не
    # перекодируется. Длину считаем заново (тело могло вырасти на строку openflux),
    # у HEAD — оставляем апстримную: тела нет, а длина должна быть как у GET.
    response = Response(content=b"" if request.method == "HEAD" else body, status_code=up.status_code)
    keep_length = request.method == "HEAD"
    raw = [(k.lower(), v) for k, v in up.headers.raw
           if k.lower() not in _HOP_RESPONSE and (keep_length or k.lower() != b"content-length")]
    if not keep_length and not (100 <= up.status_code < 200 or up.status_code in (204, 304)):
        raw.append((b"content-length", str(len(body)).encode()))
    response.raw_headers = raw
    return response


async def _read_body(request: Request) -> bytes | None:
    """Тело запроса к странице подписки, не больше _MAX_BODY; больше — None (413)."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > _MAX_BODY:
        return None
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > _MAX_BODY:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


_LINK_PREFIX = store.LINK_PREFIX
# разбор ссылки живёт в store: он нужен и слежению (watch.py)
_link_cfg = store.link_cfg


def _rename_link(link: str, name: str) -> str:
    """Имя профиля в openflux-ссылке. Ссылка — openflux://v1/ + base64url(raw
    DEFLATE(JSON конфига)), имя — поле "name" внутри; остальное (ключ, носители,
    контекст) не трогаем. Не разобралось — отдаём как было."""
    if not name:
        return link
    cfg = _link_cfg(link)
    if cfg is None or cfg.get("name") == name:
        return link
    cfg["name"] = name
    z = zlib.compressobj(9, zlib.DEFLATED, -15)
    packed = z.compress(json.dumps(cfg, ensure_ascii=False, separators=(",", ":")).encode()) + z.flush()
    return _LINK_PREFIX + base64.urlsafe_b64encode(packed).decode().rstrip("=")


def _link_carriers(link: str | None) -> list[str] | None:
    """Типы носителей в ссылке канала (без direct); None — ссылка не разобралась."""
    cfg = _link_cfg(link)
    if cfg is None:
        return None
    types = {t.get("type") for t in cfg.get("transports") or [] if isinstance(t, dict)}
    return [c for c in settings.CARRIERS if c in types] + sorted(t for t in types if t and t != "direct" and t not in settings.CARRIERS)


def _named(link: str, short_uuid: str) -> str:
    """Имя из настроек ({node} — имя ноды канала) — сразу у всех, без пересоздания каналов."""
    tmpl = settings.link_name()
    if not tmpl:
        return link
    node = nodes.get(nodes.bound(short_uuid) or 0)
    return _rename_link(link, tmpl.replace("{node}", node.name if node else "").strip())


def _inject(body: bytes, line: str) -> bytes:
    """Дописать openflux-строку. Remnawave для клиентских UA отдаёт base64(список
    ссылок). Другой формат / не наш — отдаём как есть, ничего не ломаем."""
    text = body.decode("utf-8", "ignore").strip()
    if text[:1] in ("[", "{"):
        return _inject_json(body, text, line)
    if "://" in text:
        return (text + "\n" + line).encode()
    try:
        decoded = base64.b64decode(text).decode("utf-8", "ignore")
    except Exception:
        return body
    if "://" not in decoded:
        return body
    decoded = decoded.rstrip("\n") + "\n" + line + "\n"
    return base64.b64encode(decoded.encode()).decode().encode()


def _inject_json(body: bytes, text: str, line: str) -> bytes:
    """JSON-документы Xray (формат XRAY_JSON, и `/<uuid>/json`): строка после JSON
    ломала разбор всего ответа — в документах тоже есть «://» (DoH, пути), и старая
    проверка принимала их за список ссылок. В массив документов ссылка ложится
    отдельным элементом-строкой: Avaca читает её как share-ссылку, ядро Xray её не
    видит. Одиночный документ — без вставки: ссылке в нём некуда встать."""
    try:
        doc = json.loads(text)
    except ValueError:
        return body
    if not isinstance(doc, list):
        return body
    doc.append(line)
    return json.dumps(doc, ensure_ascii=False, indent=2).encode()
