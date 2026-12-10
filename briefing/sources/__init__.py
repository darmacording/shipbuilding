"""데이터 소스 수집기.

각 수집기는 ``fetch(today) -> SourceResult`` 를 제공한다.
``found=False`` 는 '당일 게시물이 아직 없음(PENDING)'을 뜻하고,
접속 실패 등은 예외(FetchError)로 올려 파이프라인이 ERROR 로 기록한다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup


@dataclass
class SourceResult:
    found: bool
    items: list[dict] = field(default_factory=list)
    message: str = ""
    meta: dict = field(default_factory=dict)


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    value = value.replace("\xa0", " ")
    value = re.sub(r"[ \t\r\f\v]+", " ", value)
    value = re.sub(r"\n\s*\n+", "\n\n", value)
    return value.strip()


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html or "", "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for p in soup.find_all(["p", "div", "li", "h1", "h2", "h3", "h4", "tr"]):
        p.append("\n")
    return clean_text(soup.get_text())


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def make_item(title: str, url: str = "", **extra) -> dict:
    item = {"title": clean_text(title), "url": url}
    item.update({k: v for k, v in extra.items() if v not in (None, "", [], {})})
    return item
