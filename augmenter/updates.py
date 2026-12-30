"""Версия Supwave и вышла ли новее.

Панелей много, и стоят они у разных админов, поэтому каждая смотрит сама: раз в час спрашивает
у GitHub, какой релиз Supwave последний. Вышел новее — в шапке морды у значка Telegram горит
красная точка, пока панель не обновят. Черновики и предварительные релизы GitHub последними не
считает, так что пробная версия точку не зажжёт.
UPDATE_CHECK=off — не спрашивать.
"""
from __future__ import annotations

import asyncio
import os
import re

import httpx

VERSION = "1.3.1"  # меняется с каждым выпуском: метку v… release.yml сверяет с этой строкой
LATEST = "https://github.com/QJEqq/supwave/releases/latest"  # ведёт на …/releases/tag/v1.3.0
ON = os.getenv("UPDATE_CHECK", "on").strip().lower() not in ("off", "0", "no", "false")
EVERY = 3600  # с
_latest = VERSION


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in version.split("."))


def state() -> dict:
    """Для /summary: своя версия и та, что вышла новее (пусто — своя и есть последняя)."""
    return {"current": VERSION, "new": _latest if _key(_latest) > _key(VERSION) else ""}


async def check() -> None:
    """Узнать последний релиз. Берём только номер из адреса страницы, на которую привёл GitHub."""
    global _latest
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        r = await client.head(LATEST)
    m = r.is_success and re.search(r"/releases/tag/v(\d+\.\d+\.\d+)$", r.url.path)
    if not m:
        raise ValueError(f"HTTP {r.status_code}, {r.url.path}")
    if m[1] != _latest:
        _latest = m[1]
        if state()["new"]:
            print(f"[updates] вышла версия {_latest}, здесь {VERSION}", flush=True)


async def loop() -> None:
    failed = False
    while ON:
        try:
            await check()
            failed = False
        except Exception as error:  # noqa: BLE001 — фон не должен падать
            if not failed:  # раз на всю череду неудач, а не каждый час
                print(f"[updates] GitHub не сказал, какая версия последняя: {error or type(error).__name__}", flush=True)
            failed = True
        await asyncio.sleep(EVERY)
