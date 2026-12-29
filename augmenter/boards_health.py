"""Что Яндекс Доски отвечают про аккаунт пула и про доску канала.

Аккаунт. Доска канала создаётся по кукам аккаунта пула (init-csrf → make-whiteboard →
…). На первый шаг, init-csrf, Доски отвечают:
- HTTP 200 {"csrf": …} — вход живой (OK);
- HTTP 200 {"error":{"code":201}} — Доски не видят в куках вход: сессия протухла или в
  выгрузке нет кук .yandex.ru (SIGNED_OUT). Лечится только свежей выгрузкой кук;
- HTTP 403 {"error":{"code":210}} — Доски отказывают аккаунту (REFUSED). Так выглядит
  бан: 2026-12-10 под таким аккаунтом сайт отвечал «Forbidden», а все его доски были
  удалены. Но раз отказ прошёл сам за 4 минуты, поэтому аккаунт не выводится насовсем:
  слежение (watch.py) перепроверяет его и возвращает, когда Доски снова пускают.

Доска. Гость входит так же, как ядро: GET /whiteboard/?hash= → POST request-guest-token:
- выдана кука token_<hash> — доска пускает гостей (OPEN);
- {"error":{"code":250}} — такой доски нет, Яндекс её удалил (DELETED). Ровно так же
  отвечает случайный несуществующий hash (проверено 2026-12-10). Участнику, который
  сидит на доске в момент удаления, сервер шлёт 213 «Presentation deleted» и 41;
- {"redirect": …} без токена — доска есть, но гостей не пускает (CLOSED).

Код 210 сайт Досок не расшифровывает (в cabinet/lib.cabinet.js его нет). Отказ аккаунту
от отказа адресу панели отличает контроль без кук (address_ok): init-csrf без входа с
того же адреса должен ответить HTTP 200.

Без зависимостей (urllib) — модулем пользуются провиженер, слежение и tools/pool_check.py.
"""
from __future__ import annotations

import base64
import http.cookiejar
import json
import random
import re
import time
import urllib.error
import urllib.request
from datetime import date

BASE = "https://boards.yandex.ru"
API = BASE + "/api"


def browser(today: date | None = None) -> dict[str, str]:
    """Заголовки, которыми браузер представляется в каждом запросе. Панель — самый
    распространённый, Chrome на Windows, тот же, которым ядро создаёт доски
    (commonBoardsBrowser в transport/yandex/boards_browser.go): одна учётка — один браузер.
    Версия растёт по календарю: 160 была у Chrome 2026-12-09, дальше +1 в три недели —
    медленнее настоящей, чтобы её не обогнать. Состав и порядок Sec-Ch-Ua следуют из
    версии, как у самого Chrome."""
    v = 160 + min(100, max(0, ((today or date.today()) - date(2026, 12, 9)).days // 21))
    signs = " (:-./);=?_"
    brands = ["", "", ""]
    for at, brand in zip(((0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0))[v % 6], (
            f'"Not{signs[v % 11]}A{signs[(v + 1) % 11]}Brand";v="{("8", "99", "24")[v % 3]}"',
            f'"Chromium";v="{v}"', f'"Google Chrome";v="{v}"')):
        brands[at] = brand
    return {
        "User-Agent": f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                      f"Chrome/{v}.0.0.0 Safari/537.36",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        "Sec-Ch-Ua": ", ".join(brands), "Sec-Ch-Ua-Mobile": "?0", "Sec-Ch-Ua-Platform": '"Windows"',
    }


# Под каким именем панель заходит на доску гостем, чтобы проверить её (guest_name).
GUEST_NAMES = ("Алексей", "Анастасия", "Антон", "Валентина", "Виктория", "Владимир", "Галина", "Григорий",
               "Диана", "Дмитрий", "Елена", "Иван", "Ирина", "Константин", "Кристина", "Лариса", "Леонид",
               "Мария", "Михаил", "Наталья", "Николай", "Павел", "Руслан", "Софья", "Станислав", "Татьяна")

# Что Доски отвечают аккаунту (accounts.boards_state; "" — ещё не спрашивали).
OK = "ok"
REFUSED = "refused"
SIGNED_OUT = "signed_out"
# Что Доски отвечают гостю про доску канала (watch.py).
OPEN = "open"
CLOSED = "closed"
DELETED = "deleted"

LABEL = {
    OK: "вход ок",
    REFUSED: "отказ (HTTP 403, код 210)",
    SIGNED_OUT: "нет входа (код 201)",
    OPEN: "пускает гостей",
    CLOSED: "не пускает гостей",
    DELETED: "удалена (код 250)",
}
# Почему аккаунт не берётся под доски — в журнал провиженера и в tools/pool_check.py.
REASON = {
    REFUSED: "Доски отказывают аккаунту (HTTP 403, код 210)",
    SIGNED_OUT: "Доски не видят вход (код 201): перезалей куки",
}


def _api(action: str, content: dict, *, referer: str, cookie: str = "", opener=None,
         timeout: float = 20) -> tuple[int, dict]:
    """POST /api {"action", "content": base64(JSON)} → (HTTP-статус, тело-JSON). Статус 0 —
    запрос не дошёл, тогда в теле {"_error": "…"}. Тело ответа с ошибкой (403) тоже
    читаем: в нём код."""
    headers = {
        **browser(), "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Origin": BASE, "Referer": referer,
    }
    if cookie:
        headers["Cookie"] = cookie
    packed = base64.b64encode(json.dumps(content, separators=(",", ":")).encode()).decode()
    req = urllib.request.Request(API, data=json.dumps({"action": action, "content": packed}).encode(),
                                 method="POST", headers=headers)
    open_ = opener.open if opener is not None else urllib.request.urlopen
    try:
        with open_(req, timeout=timeout) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
        e.close()
    except Exception as e:  # noqa: BLE001 — сеть, таймаут, DNS: «не дошло», а не ответ
        return 0, {"_error": str(e)}
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        data = None
    if not isinstance(data, dict):
        data = {"_raw": raw[:200].decode(errors="replace")}
    return status, data


def _code(data: dict):
    err = data.get("error")
    return err.get("code") if isinstance(err, dict) else None


def answer(status: int, data: dict) -> str:
    """Ответ Досок одной строкой — в журнал: «HTTP 403: {…}» или почему он не дошёл."""
    if status == 0:
        return str(data.get("_error") or "запрос не дошёл")
    return f"HTTP {status}: " + json.dumps({k: v for k, v in data.items() if k != "csrf"}, ensure_ascii=False)[:160]


def signed_in(jar: dict):
    """urllib-opener с куками аккаунта {имя: значение} на весь .yandex.ru; что Яндекс поставит
    в ответах, остаётся в нём до конца разговора — как в браузере."""
    cookies = http.cookiejar.CookieJar()
    for name, value in jar.items():
        cookies.set_cookie(http.cookiejar.Cookie(0, name, str(value), None, False, ".yandex.ru", True, True, "/", True,
                                                 False, None, True, None, None, {}))
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))


# ── аккаунт ──────────────────────────────────────────────────────────────────
def init_csrf(jar: dict | None = None, timeout: float = 20) -> tuple[int, dict]:
    """POST init-csrf — первый шаг создания доски. jar — куки {имя: значение}, None —
    без входа. → (HTTP-статус, тело-JSON), см. _api."""
    cookie = "; ".join(f"{k}={v}" for k, v in jar.items()) if jar else ""
    return _api("init-csrf", {}, referer=BASE + "/cabinet/", cookie=cookie, timeout=timeout)


def account_state(status: int, data: dict) -> str | None:
    """Ответ init-csrf по кукам аккаунта → OK / REFUSED / SIGNED_OUT. None — ответ не про
    аккаунт (сеть, 5xx, капча, техработы): по нему ничего не меняем."""
    if status == 200 and data.get("csrf"):
        return OK
    code = _code(data)
    if status == 403 and code == 210:
        return REFUSED
    if status == 200 and code == 201:
        return SIGNED_OUT
    return None


# Шаги создания, которые идут С КУКАМИ владельца (boards_create.go). Гостевая
# самопроверка после них — анонимная, её отказ («…гостей не пускает: …») про аккаунт
# ничего не говорит и сюда не попадает.
_STATUS = re.compile(
    r"(?:init-csrf|make-whiteboard|start-whiteboard|update-dashboard-presentation): "
    r"status (\d{3}): (.*)", re.S)
_JSON_CODE = re.compile(r'"code"\s*:\s*(\d+)')
_API_CODE = re.compile(r"код (\d+)")


def verdict_from_wizard(error: str) -> str | None:
    """Ошибка визарда ядра (createBoard) → REFUSED / SIGNED_OUT / None (сбой не про аккаунт).

    Ядро пишет «не удалось создать доску Яндекса: init-csrf: status 403:
    {"error":{"code":210}}», когда ответ не 200 (на любом шаге владельца), и
    «…: init-csrf: код 201», когда 200 с ошибкой API."""
    error = error or ""
    state = None
    m = _STATUS.search(error)
    if m:
        body = m.group(2).strip()
        try:
            data = json.loads(body)
        except ValueError:  # тело ядро режет до 200 символов — код достанем регэкспом
            c = _JSON_CODE.search(body)
            data = {"error": {"code": int(c.group(1))}} if c else {}
        state = account_state(int(m.group(1)), data if isinstance(data, dict) else {})
    elif "init-csrf:" in error:
        c = _API_CODE.search(error.split("init-csrf:", 1)[1])
        if c:
            state = account_state(200, {"error": {"code": int(c.group(1))}})
    return state if state in (REFUSED, SIGNED_OUT) else None


def half_made(error: str) -> str:
    """URL доски, которую ядро создало, но в канал не отдало («доска <hash> создана, но гостей
    не пускает: …»); "" — такой нет. Каналу она не годится, но на аккаунте осталась."""
    m = re.search(r"доска ([0-9a-f]{32}) создана", error or "")
    return f"{BASE}/whiteboard/?hash={m.group(1)}" if m else ""


def telemost_signed_out(error: str) -> bool:
    """Телемост не видит вход в аккаунт: ядро (createTelemost) пишет «не удалось создать
    встречу Телемоста: Телемост не видит вход в аккаунт: API returned status 401: …»."""
    return "встречу Телемоста" in (error or "") and "status 401" in error


def address_ok_status(status: int) -> bool | None:
    """Статус init-csrf БЕЗ кук → True: Доски с этого адреса отвечают как обычно (HTTP 200,
    код 201), значит 403/210 по кукам — отказ аккаунту; False: 403 и без входа —
    отказывают адресу; None: не дошло, 5xx, 429 — судить не по чему."""
    if status == 200:
        return True
    if status == 403:
        return False
    return None


def address_ok(timeout: float = 20) -> bool | None:
    """Контроль без входа с этого адреса (см. address_ok_status)."""
    return address_ok_status(init_csrf(None, timeout)[0])


# ── доска ────────────────────────────────────────────────────────────────────
_HASH = re.compile(r"[?&]hash=([0-9a-f]{32})\b")


def board_hash(url: str) -> str | None:
    """hash доски из её адреса https://boards.yandex.ru/whiteboard/?hash=<32 hex>."""
    m = _HASH.search(url or "")
    return m.group(1) if m else None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Редирект не идём: куда шлёт страница доски (на главную, на капчу) — уже ответ."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        return None


_names: dict[str, str] = {}  # hash доски → под каким именем панель на неё заходит


def guest_name(hash_: str) -> str:
    """Имя проверяющего для доски: случайное, но одно и то же, пока панель работает."""
    return _names.setdefault(hash_, random.choice(GUEST_NAMES))


def guest_check(hash_: str, timeout: float = 20) -> tuple[int, dict, bool]:
    """Войти на доску гостем так же, как ядро: GET /whiteboard/?hash= (куки страницы) →
    POST request-guest-token. → (HTTP-статус запроса токена, тело, выдана ли кука
    token_<hash>). Статус 0 — не дошло или страница доски ушла на капчу ({"_error"})."""
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), _NoRedirect())
    page = urllib.request.Request(f"{BASE}/whiteboard/?hash={hash_}", headers={
        **browser(), "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})
    try:
        with opener.open(page, timeout=timeout) as r:
            r.read()
    except urllib.error.HTTPError as e:  # 3xx тоже сюда: редиректы не идём
        where = (e.headers.get("Location") or "") if e.headers else ""
        e.close()
        if "captcha" in where:
            return 0, {"_error": "страница доски ушла на капчу"}, False
    except Exception as e:  # noqa: BLE001
        return 0, {"_error": str(e)}, False
    status, data = _api("request-guest-token", {"name": guest_name(hash_), "hash": hash_},
                        referer=f"{BASE}/guest/?hash={hash_}", opener=opener, timeout=timeout)
    return status, data, any(c.name == f"token_{hash_}" for c in jar)


def board_state(status: int, data: dict, got_token: bool) -> str | None:
    """Ответ guest_check → OPEN / DELETED / CLOSED; None — судить не по чему (сеть, капча,
    5xx, незнакомый ответ)."""
    if got_token:
        return OPEN
    if _code(data) == 250:
        return DELETED
    if status == 200 and data.get("redirect"):
        return CLOSED
    return None


REMOVED_WAIT = 3.0  # сколько ждать между проверками, что доска и правда закрылась, с


def remove_board(jar: dict, hash_: str) -> bool:
    """Удалить доску с аккаунта, на котором она создана (jar — его куки {имя: значение}), — так
    же, как кнопка в кабинете (lib.cabinet.js, requestRemoveWhiteboard): init-csrf →
    remove-whiteboard {hash}. → True — удалена, False — её и не было. Не вышло — RuntimeError,
    в тексте почему.

    Удалена — когда это видит гость (код 250), одному ответу «ок» не верим. С гостя и
    начинаем: доски забаненного аккаунта Яндекс уже удалил сам, трогать его незачем."""
    if board_state(*guest_check(hash_)) == DELETED:
        return False
    owner, cabinet = signed_in(jar), BASE + "/cabinet/"
    status, data = _api("init-csrf", {}, referer=cabinet, opener=owner)
    state = account_state(status, data)
    if state != OK:
        raise RuntimeError(REASON.get(state) or "вход в Доски: " + answer(status, data))
    status, data = _api("remove-whiteboard", {"hash": hash_, "csrf": data["csrf"]}, referer=cabinet, opener=owner)
    if status != 200 or data.get("error"):
        raise RuntimeError("Доски не удалили: " + answer(status, data))
    seen = None
    for _ in range(3):
        time.sleep(REMOVED_WAIT)
        seen = board_state(*guest_check(hash_))
        if seen == DELETED:
            return True
    if seen is not None:
        raise RuntimeError("Доски ответили «удалено», но доска ещё " + LABEL[seen])
    return True  # гостю не ответили (капча, сеть) — верим ответу владельцу
