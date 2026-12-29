"""Документ волги на Диске аккаунта: найти по ссылке и убрать в корзину.

docs.yandex.ru — витрина Диска: документ канала — файл doc_<20 hex>.docx в корне Диска. В
ссылке канала от него только номер (docs.yandex.ru/edit/d/<номер>), а удаляет Диск по пути,
поэтому сначала читаем список файлов и ищем тот, что открыт по этой ссылке.

Запросы — те, что шлёт сама страница Диска (yastatic.net/s3/disk/_/_client.*.js), через тот
же адрес и под тем же браузером, что и создание документа в ядре (volga_create.go):
POST docs.yandex.ru/models-v2?m=<метод> {apiMethod, requestParams, sk}, где sk — токен со
страницы docs.yandex.ru/docs:
- mpfs/resources {idContext, sort, order, amount, offset} → {resources: [{id, name, meta}]};
- mpfs/bulk-async-delete {operations: [{src}]} → [{oid}] — в корзину, не насовсем;
- mpfs/bulk-operation-status {oids} → {oid: {status, state}};
- mpfs/info {path} → сам файл, а удалённого «нет» (HTTP 404, код 71).
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

import boards_health as bh

BASE = "https://docs.yandex.ru"
UA = ("Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/153.0.0.0 Mobile Safari/537.36")  # volgaCreateUA ядра: у аккаунта в Документах один браузер
PAGE = 40   # файлов за запрос — столько же берёт страница Диска
PAGES = 25  # дальше тысячи файлов не ищем
WAIT = 1.5  # между вопросами, закончил ли Диск удалять, с

_SK = re.compile(r'\\?"sk\\?"\s*:\s*\\?"([0-9a-f]{20,}(?::\d+)?)\\?"')  # страница бывает с \" внутри строки
_ID = re.compile(r"/edit/d/([A-Za-z0-9_-]{16,200})")
_OURS = re.compile(r"doc_[0-9a-f]{20}\.docx")  # так документ называет ядро


def doc_id(url: str | None) -> str | None:
    """Номер документа из его ссылки https://docs.yandex.ru/edit/d/<номер>?source=docs."""
    m = _ID.search(url or "")
    return m.group(1) if m else None


class DiskError(RuntimeError):
    def __init__(self, msg: str, missing: bool = False):
        super().__init__(msg)
        self.missing = missing  # файла с таким путём нет


class _Disk:
    """Один разговор с Диском от имени аккаунта (jar — его куки {имя: значение})."""

    def __init__(self, jar: dict):
        self.web = bh.signed_in(jar)
        status, where, raw = self._open(urllib.request.Request(BASE + "/docs", headers={
            "User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}))
        if "://passport." in where:
            raise DiskError("Документы не видят вход: перезалей куки")
        if "captcha" in where:
            raise DiskError("страница Документов ушла на капчу")
        m = _SK.search(raw.decode("utf-8", "replace"))
        if m is None:
            raise DiskError(f"на странице Документов нет токена sk (HTTP {status})")
        self.sk = m.group(1)

    def _open(self, req) -> tuple[int, str, bytes]:
        """→ (HTTP-статус, адрес после редиректов, тело)."""
        try:
            with self.web.open(req, timeout=25) as r:
                return r.status, r.geturl(), r.read(2 << 20)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.geturl() or "", e.read(4096)
        except Exception as e:  # noqa: BLE001 — сеть, таймаут, DNS
            raise DiskError(f"Документы не ответили: {e or type(e).__name__}") from None

    def call(self, method: str, params: dict):
        status, _, raw = self._open(urllib.request.Request(
            f"{BASE}/models-v2?m={method}", method="POST",
            data=json.dumps({"apiMethod": method, "requestParams": params, "sk": self.sk}).encode(),
            headers={"User-Agent": UA, "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest",
                     "Accept": "*/*", "Origin": BASE, "Referer": BASE + "/docs?type=docx"}))
        text = raw.decode("utf-8", "replace")
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if status == 200 and data is not None and not (isinstance(data, dict) and data.get("error")):
            return data
        missing = status == 404 or bool(re.search(r'"code"\s*:\s*71\b|"statusCode"\s*:\s*404\b', text[:4096]))
        raise DiskError(f"{method}: HTTP {status}: {text[:160]}", missing)

    def _files(self):
        """Файлы корня Диска: (путь, имя, номер документа из его общей ссылки или None)."""
        offset = 0
        for _ in range(PAGES):
            got = self.call("mpfs/resources", {"idContext": "/disk", "sort": "name", "order": "1",
                                               "amount": PAGE, "offset": offset}).get("resources") or []
            files = [r for r in got if str(r.get("id") or "").rstrip("/") != "/disk"]  # первым бывает сам корень
            for r in files:
                yield (str(r.get("id") or ""), str(r.get("name") or ""),
                       doc_id((r.get("meta") or {}).get("office_online_sharing_url")))
            if len(files) < PAGE - 1:
                return
            offset += len(files)

    def find(self, doc: str) -> str | None:
        """Путь файла, открытого по ссылке с этим номером; None — такого в корне Диска нет."""
        silent = []  # названы как наши, а ссылки в списке нет — спросим о каждом отдельно
        for path, name, link in self._files():
            if link == doc:
                return path
            if link is None and _OURS.fullmatch(name):
                silent.append(path)
        for path in silent[:PAGE]:
            info = self.call("mpfs/info", {"path": path})
            if doc_id(((info or {}).get("meta") or {}).get("office_online_sharing_url")) == doc:
                return path
        return None

    def delete(self, path: str) -> None:
        started = self.call("mpfs/bulk-async-delete", {"operations": [{"src": path}]})
        oid = started[0].get("oid") if isinstance(started, list) and started and isinstance(started[0], dict) else None
        if not oid:
            raise DiskError("Диск не взялся удалять: " + json.dumps(started, ensure_ascii=False)[:160])
        for _ in range(10):
            time.sleep(WAIT)
            now = self.call("mpfs/bulk-operation-status", {"oids": [oid]}).get(oid) or {}
            if now.get("status") == "DONE" or now.get("state") == "COMPLETED":
                break
            if now.get("error") or "FAILED" in (now.get("status"), now.get("state")):
                raise DiskError("Диск не удалил: " + json.dumps(now, ensure_ascii=False)[:160])
        try:
            left = self.call("mpfs/info", {"path": path})
        except DiskError as e:
            if e.missing:
                return
            raise
        if isinstance(left, dict) and left.get("id"):
            raise DiskError("файл всё ещё на Диске")


def remove_doc(jar: dict, doc: str) -> bool:
    """Убрать документ с этим номером в корзину Диска. → True — убран, False — его там и не
    было. Не вышло — DiskError, в тексте почему."""
    disk = _Disk(jar)
    path = disk.find(doc)
    if path is None:
        return False
    if not _OURS.fullmatch(path.rsplit("/", 1)[-1]):
        raise DiskError(f"файл {path} назван не так, как называет Supwave, — не трогаю")
    disk.delete(path)
    return True
