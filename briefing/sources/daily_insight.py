"""Tab: 주요 경제뉴스 — 기존 daily-insight 앱 데이터 동기화.

우선순위:
  1) DAILY_INSIGHT_JSON_URL (원본 앱이 JSON 을 노출하면 가장 안정적)
  2) 페이지 내 __NEXT_DATA__ / application/json 스크립트
  3) HTML 휴리스틱 (섹션 제목 h2/h3 아래의 카드/리스트)
당일 판정: 페이지(또는 JSON)에 당일 날짜가 표시되어 있는지로 판단.
"""
from __future__ import annotations

import json
import os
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


_NUM_PREFIX = re.compile(r"^\s*\d{1,3}\s*\.\s*")
_META_DATE = re.compile(r"20\d{2}\.\d{1,2}\.\d{1,2}(\s+\d{1,2}:\d{2})?")


def _from_category_cards(soup: BeautifulSoup, base: str) -> list[dict]:
    """daily-insight 전용: '카테고리별 주요 뉴스' 의 <article><h3>카테고리</h3><ul><li><a> 구조."""
    wanted = [c.strip() for c in config.ECONOMY_CATEGORIES.split(",") if c.strip()]
    arts: list[dict] = []
    for card in soup.find_all("article"):
        h3 = card.find("h3")
        if not h3 or not card.find("ul"):
            continue
        cat = clean_text(h3.get_text(" "))
        if wanted and cat not in wanted:
            continue
        n = 0
        for li in card.find("ul").find_all("li", recursive=False):
            a = li.find("a", href=True)
            if not a:
                continue
            ps = a.find_all("p")
            meta = next((clean_text(p.get_text(" ")) for p in ps if _META_DATE.search(p.get_text())), "")
            title_p = next((p for p in reversed(ps) if not _META_DATE.search(p.get_text())), None)
            if title_p is None:
                continue
            title = _NUM_PREFIX.sub("", clean_text(title_p.get_text("")))
            if len(title) < 4:
                continue
            m = _META_DATE.search(meta)
            arts.append({"title": title, "url": urljoin(base, a["href"]), "category": cat,
                         "date": m.group(0) if m else ""})
            n += 1
            if n >= config.ECONOMY_PER_CATEGORY:
                break
    if wanted:
        arts.sort(key=lambda x: wanted.index(x["category"]))
    return arts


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


MIN_ARTICLES = 3
_LOADING = re.compile(r"(불러오는 중|로딩 중|loading)", re.I)


def _result(arts: list[dict], date_text: str, today: date, base: str, meta: dict) -> SourceResult:
    if len(arts) < MIN_ARTICLES:
        raise FetchError(f"경제뉴스 기사를 충분히 찾지 못했습니다({len(arts)}건, via={meta.get('via')}).")
    dated = [a for a in arts if a.get("date")]
    is_today = today in find_dates(date_text, today) or any(today in find_dates(a["date"], today) for a in dated)
    if not is_today:
        return SourceResult(False, message="경제뉴스가 아직 당일 데이터로 갱신되지 않음", meta=meta)
    items = []
    for a in arts[:80]:
        s = a.get("summary")
        if isinstance(s, str):
            s = [truncate(clean_text(s), 400)]
        url = urljoin(base, a["url"]) if a.get("url") else ""
        items.append(make_item(a["title"], url, category=a.get("category", ""), summary=s,
                               press=a.get("press"), published=a.get("date")))
    return SourceResult(True, items, meta={**meta, "origin": base})


def extract(html: str, base: str) -> tuple[list[dict], str, str]:
    """정적/렌더링된 HTML 에서 (기사들, 날짜 판정용 텍스트, 방식)."""
    soup = BeautifulSoup(html, "html.parser")
    head_text = clean_text(soup.get_text(" "))[:3000]
    arts, script_head = _from_scripts(soup)
    if arts:
        return arts, head_text + " " + script_head, "next-data"
    arts = _from_category_cards(soup, base)
    if len(arts) >= MIN_ARTICLES:
        return arts, head_text, "category-cards"
    arts = _from_html(soup, base)
    arts = [a for a in arts if not _LOADING.search(a["title"])]
    return arts, head_text, "html"


def parse(html: str, base: str, today: date) -> SourceResult:
    arts, date_text, via = extract(html, base)
    return _result(arts, date_text, today, base, {"via": via})


def render(url: str) -> tuple[str, list[tuple[str, str]]]:
    """헤드리스 브라우저로 렌더링 — (최종 HTML, [(JSON 응답 URL, 본문)])."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise FetchError("경제뉴스 페이지가 JavaScript 로 로드되어 Playwright 가 필요합니다.") from e
    captured: list[tuple[str, str]] = []
    requests_seen: list[str] = []

    def on_response(resp):
        try:
            if resp.request.resource_type in ("xhr", "fetch", "document", "eventsource", "websocket"):
                requests_seen.append(f"{resp.status} {resp.request.resource_type} "
                                     f"{resp.headers.get('content-type', '')} {resp.url}")
            if "json" in (resp.headers.get("content-type") or "") and resp.request.method in ("GET", "POST"):
                captured.append((resp.url, resp.text()))
        except Exception:  # noqa: BLE001 — 스트리밍/리다이렉트 응답 등은 무시
            pass

    with sync_playwright() as pw:
        exe = os.environ.get("BRIEFING_CHROMIUM_PATH") or None  # 로컬 테스트용 (Actions 에선 불필요)
        browser = pw.chromium.launch(executable_path=exe)
        page = browser.new_page(user_agent=config.USER_AGENT, locale="ko-KR", timezone_id="Asia/Seoul")
        page.on("response", on_response)
        try:
            page.goto(url, wait_until="networkidle", timeout=60000)
        except Exception:  # noqa: BLE001 — networkidle 시간 초과여도 현재까지 렌더링된 내용 사용
            pass
        try:
            page.wait_for_function(
                "() => !/불러오는 중|로딩 중/.test(document.body.innerText)", timeout=90000)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(1500)
        html = page.content()
        text = page.inner_text("body")
        browser.close()
    debug_dir = os.environ.get("BRIEFING_DEBUG_DIR")
    if debug_dir:
        # 원본 앱 구조 분석용 스냅샷 (Actions 아티팩트로 업로드됨)
        from pathlib import Path
        d = Path(debug_dir)
        d.mkdir(parents=True, exist_ok=True)
        (d / "economy_rendered.html").write_text(html, encoding="utf-8")
        (d / "economy_text.txt").write_text(text, encoding="utf-8")
        (d / "economy_requests.txt").write_text("\n".join(requests_seen), encoding="utf-8")
    return html, captured


def from_render(html: str, captured: list[tuple[str, str]], base: str, today: date) -> SourceResult:
    best: list[dict] = []
    best_url, best_raw = "", ""
    for url, raw in captured:
        try:
            arts = find_articles(json.loads(raw))
        except (json.JSONDecodeError, ValueError):
            continue
        if len(arts) > len(best):
            best, best_url, best_raw = arts, url, raw
    dom_arts, dom_text, _ = extract(html, base)
    api_urls = [u for u, _ in captured][:10]
    if len(best) >= MIN_ARTICLES:
        # API 응답이 가장 정확함 — 날짜는 API 본문과 화면 텍스트 모두에서 판정
        return _result(best, best_raw[:5000] + " " + dom_text, today, base,
                       {"via": "render-json", "api_url": best_url, "api_urls": api_urls})
    return _result(dom_arts, dom_text, today, base, {"via": "render-html", "api_urls": api_urls})


def fetch(today: date) -> SourceResult:
    sess = session()
    base = config.DAILY_INSIGHT_URL
    if config.DAILY_INSIGHT_JSON_URL:
        raw = get_text(sess, config.DAILY_INSIGHT_JSON_URL)
        arts = find_articles(json.loads(raw))
        return _result(arts, raw[:5000], today, base, {"via": "json", "api_url": config.DAILY_INSIGHT_JSON_URL})
    html = get_text(sess, base)
    arts, date_text, via = extract(html, base)
    if len(arts) >= MIN_ARTICLES:
        return _result(arts, date_text, today, base, {"via": via})
    # 클라이언트 렌더링 페이지 → 브라우저로 렌더링하며 API 응답을 가로챔
    html, captured = render(base)
    return from_render(html, captured, base, today)
