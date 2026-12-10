"""Tab: HD현대 및 주요 계열사 — 뉴스 검색 + 중복 제거 + AI 3줄 요약."""
from __future__ import annotations

import html as htmllib
import json
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from urllib.parse import quote

from bs4 import BeautifulSoup

from .. import config
from ..http import FetchError, get_text, session
from ..summarize import summarize_articles
from ..timeutil import now_kst, parse_rfc822
from . import SourceResult, clean_text, html_to_text, make_item

KEY = "hd"
LABEL = "HD현대 그룹"


def google_rss_url(keyword: str) -> str:
    q = quote(f'"{keyword}" when:1d')
    return f"https://news.google.com/rss/search?q={q}&hl=ko&gl=KR&ceid=KR:ko"


def parse_google_rss(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text.encode("utf-8"))
    out = []
    for it in root.iter("item"):
        title = clean_text(it.findtext("title"))
        src_el = it.find("source")
        press = clean_text(src_el.text) if src_el is not None else ""
        if press and title.endswith(f" - {press}"):
            title = title[: -len(press) - 3].strip()
        out.append({
            "title": title,
            "url": (it.findtext("link") or "").strip(),
            "press": press,
            "published": parse_rfc822(it.findtext("pubDate") or ""),
            "snippet": "",
            "origin": "google",
        })
    return out


def parse_naver_api(payload: str) -> list[dict]:
    data = json.loads(payload)
    out = []
    for it in data.get("items", []):
        title = htmllib.unescape(re.sub(r"</?b>", "", it.get("title", "")))
        desc = htmllib.unescape(re.sub(r"</?b>", "", it.get("description", "")))
        out.append({
            "title": clean_text(title),
            "url": it.get("originallink") or it.get("link", ""),
            "naver_url": it.get("link", ""),
            "press": "",
            "published": parse_rfc822(it.get("pubDate", "")),
            "snippet": clean_text(desc),
            "origin": "naver",
        })
    return out


def _norm(title: str) -> str:
    t = re.sub(r"\[[^\]]*\]|\([^)]*\)|<[^>]*>", " ", title)
    return re.sub(r"[^0-9A-Za-z가-힣]", "", t).lower()


def _bigrams(s: str) -> set[str]:
    return {s[i:i + 2] for i in range(len(s) - 1)} or {s}


def similar(a: str, b: str, threshold: float = 0.55) -> bool:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return False
    if na in nb or nb in na:
        return True
    ba, bb = _bigrams(na), _bigrams(nb)
    return len(ba & bb) / len(ba | bb) >= threshold


def dedupe(articles: list[dict]) -> list[dict]:
    # 스니펫이 있는(네이버) 기사를 우선 보존
    ordered = sorted(articles, key=lambda a: (not a.get("snippet"), -(a["published"].timestamp() if a.get("published") else 0)))
    kept: list[dict] = []
    for a in ordered:
        dup = next((k for k in kept if similar(k["title"], a["title"])), None)
        if dup is None:
            kept.append(a)
            continue
        # 같은 기사가 여러 검색어에 걸린 경우(같은 URL 또는 같은 언론사·제목)는 '같은 내용 기사'에 넣지 않음
        seen_urls = {dup["url"], *(r["url"] for r in dup.get("related", []))}
        seen_keys = {(_norm(dup["title"]), dup.get("press", ""))} | {
            (_norm(r["title"]), r["press"]) for r in dup.get("related", [])}
        if a["url"] not in seen_urls and (_norm(a["title"]), a.get("press", "")) not in seen_keys:
            dup.setdefault("related", []).append({"title": a["title"], "url": a["url"], "press": a.get("press", "")})
            if not dup.get("press") and a.get("press"):
                dup["press"] = a["press"]
    return kept


def tag_affiliates(title: str, snippet: str = "") -> list[str]:
    text = f"{title} {snippet}"
    tags = []
    for kw, label in config.HD_AFFILIATES:
        if kw in text and label not in tags:
            # 'HD현대' 는 더 구체적인 계열사명과 겹치므로 단독 등장일 때만 지주 태그
            if kw == "HD현대" and tags and not re.search(r"HD현대(?![가-힣A-Za-z])", text):
                continue
            tags.append(label)
    return tags or ["HD현대"]


def is_relevant(a: dict) -> bool:
    return "HD현대" in a["title"] or "HD한국조선해양" in a["title"] or "HD현대" in a.get("snippet", "")


def _article_snippet(sess, url: str) -> str:
    """원문에서 og:description + 본문 앞부분 (요약 품질용, best-effort)."""
    try:
        html = get_text(sess, url)
    except FetchError:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    og = soup.find("meta", attrs={"property": "og:description"}) or soup.find("meta", attrs={"name": "description"})
    parts = [og.get("content", "")] if og else []
    body = soup.select_one("article, #articleBodyContents, #dic_area, .article_body, #article-view-content-div, .news_body")
    if body:
        parts.append(clean_text(body.get_text(" "))[:1200])
    return clean_text(" ".join(parts))[:1500]


def collect(now: datetime) -> list[dict]:
    sess = session()
    cutoff = now - timedelta(hours=config.HD_LOOKBACK_HOURS)
    raw: list[dict] = []
    errors = []
    for kw in config.HD_SEARCH_KEYWORDS:
        try:
            raw.extend(parse_google_rss(get_text(sess, google_rss_url(kw))))
        except (FetchError, ET.ParseError) as e:
            errors.append(f"google:{kw}: {e}")
        if config.NAVER_CLIENT_ID and config.NAVER_CLIENT_SECRET:
            try:
                payload = get_text(
                    sess,
                    "https://openapi.naver.com/v1/search/news.json",
                    params={"query": kw, "display": 50, "sort": "date"},
                    headers={"X-Naver-Client-Id": config.NAVER_CLIENT_ID,
                             "X-Naver-Client-Secret": config.NAVER_CLIENT_SECRET},
                )
                raw.extend(parse_naver_api(payload))
            except (FetchError, ValueError) as e:
                errors.append(f"naver:{kw}: {e}")
    if not raw and errors:
        raise FetchError("뉴스 검색 실패: " + "; ".join(errors[:3]))
    fresh = [a for a in raw if a.get("published") and a["published"] >= cutoff and is_relevant(a)]
    return dedupe(fresh)


def build_items(articles: list[dict], enrich: bool = True) -> tuple[list[dict], str]:
    articles = sorted(articles, key=lambda a: a["published"], reverse=True)[: config.HD_MAX_ARTICLES]
    if enrich:
        sess = session()
        for a in articles:
            if not a.get("snippet") and a.get("origin") == "naver":
                a["snippet"] = _article_snippet(sess, a["url"])
    summaries, used = summarize_articles(articles)
    items = []
    for a, lines in zip(articles, summaries):
        items.append(make_item(
            a["title"], a["url"],
            press=a.get("press", ""),
            published=a["published"].isoformat(),
            tags=tag_affiliates(a["title"], a.get("snippet", "")),
            summary=lines,
            related=a.get("related", [])[:5],
        ))
    return items, used


def fetch(today: date) -> SourceResult:
    now = now_kst()
    articles = collect(now)
    if not articles:
        return SourceResult(False, message="최근 24시간 HD현대 관련 기사 없음")
    items, used = build_items(articles)
    return SourceResult(True, items, meta={"summarizer": used, "keywords": config.HD_SEARCH_KEYWORDS})
