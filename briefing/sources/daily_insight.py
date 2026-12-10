"""Tab: 주요 경제뉴스 — 기존 daily-insight 앱 데이터 동기화.

우선순위:
  1) DAILY_INSIGHT_JSON_URL (원본 앱이 JSON 을 노출하면 가장 안정적)
  2) 페이지 내 __NEXT_DATA__ / application/json 스크립트
  3) HTML 휴리스틱 (섹션 제목 h2/h3 아래의 카드/리스트)
당일 판정: 페이지(또는 JSON)에 당일 날짜가 표시되어 있는지로 판단.
"""
from __future__ import annotations

import json
import re
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .. import config
from ..http import FetchError, get_text, session
from ..timeutil import find_dates
from . import SourceResult, clean_text, make_item, truncate
from .jsonwalk import find_articles

KEY = "economy"
LABEL = "주요 경제뉴스"

_CARD_SEL = "article, li, [class*=card], [class*=Card], [class*=item], [class*=news]"


def _from_scripts(soup: BeautifulSoup) -> tuple[list[dict], str]:
    for script in soup.find_all("script"):
        t = (script.get("type") or "").lower()
        if script.get("id") == "__NEXT_DATA__" or t == "application/json":
            try:
                data = json.loads(script.string or "")
            except (json.JSONDecodeError, TypeError):
                continue
            arts = find_articles(data)
            if arts:
                return arts, script.string[:5000]
    return [], ""


def _section_of(el: Tag) -> str:
    h = el.find_previous(["h2", "h3"])
    return clean_text(h.get_text(" ")) if h else ""


def _from_html(soup: BeautifulSoup, base: str) -> list[dict]:
    for t in soup(["script", "style", "noscript", "nav", "footer"]):
        t.decompose()
    items: list[dict] = []
    seen = set()
    for card in soup.select(_CARD_SEL):
        # 가장 안쪽 카드만 사용
        if card.select_one(_CARD_SEL):
            inner = [c for c in card.select(_CARD_SEL) if c.get_text(strip=True)]
            if inner:
                continue
        head = card.find(["h3", "h4", "h2", "strong", "b"]) or card.find("a")
        if not head:
            continue
        title = clean_text(head.get_text(" "))
        if len(title) < 6 or title in seen:
            continue
        a = card.find("a", href=True)
        url = urljoin(base, a["href"]) if a else ""
        full = clean_text(card.get_text("\n"))
        summary = clean_text(full.replace(title, "", 1))
        lines = [ln.strip("•·-– ").strip() for ln in summary.split("\n") if len(ln.strip()) > 8]
        seen.add(title)
        items.append(make_item(title, url, category=_section_of(card), summary=lines[:4]))
    return items


def parse(html: str, base: str, today: date) -> SourceResult:
    soup = BeautifulSoup(html, "html.parser")
    page_text = clean_text(soup.get_text(" "))
    head_text = page_text[:3000]
    arts, script_head = _from_scripts(soup)
    head_text += " " + script_head
    via = "next-data"
    if not arts:
        arts = _from_html(soup, base)
        via = "html"
    if not arts:
        raise FetchError("경제뉴스 페이지에서 기사를 찾지 못했습니다(마크업 변경 가능성).")
    dated = [a for a in arts if a.get("date")]
    is_today = today in find_dates(head_text, today) or any(today in find_dates(a["date"], today) for a in dated)
    if not is_today:
        return SourceResult(False, message="경제뉴스 페이지가 아직 당일 데이터로 갱신되지 않음", meta={"via": via})
    items = []
    for a in arts[:40]:
        s = a.get("summary")
        if isinstance(s, str):
            s = [truncate(clean_text(s), 400)]
        items.append(make_item(a["title"], urljoin(base, a.get("url", "")) if a.get("url") else "",
                               category=a.get("category", ""), summary=s, press=a.get("press")))
    return SourceResult(True, items, meta={"via": via, "origin": base})


def fetch(today: date) -> SourceResult:
    sess = session()
    if config.DAILY_INSIGHT_JSON_URL:
        raw = get_text(sess, config.DAILY_INSIGHT_JSON_URL)
        data = json.loads(raw)
        arts = find_articles(data)
        txt = raw[:5000]
        if not arts:
            raise FetchError("DAILY_INSIGHT_JSON_URL 에서 기사를 찾지 못했습니다.")
        if today not in find_dates(txt, today):
            return SourceResult(False, message="경제뉴스 JSON 이 아직 당일 데이터가 아님")
        items = [make_item(a["title"], a.get("url", ""), category=a.get("category"), summary=a.get("summary"))
                 for a in arts[:40]]
        return SourceResult(True, items, meta={"via": "json", "origin": config.DAILY_INSIGHT_URL})
    html = get_text(sess, config.DAILY_INSIGHT_URL)
    return parse(html, config.DAILY_INSIGHT_URL, today)
