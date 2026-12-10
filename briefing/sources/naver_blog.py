"""Tab: 주요 사설 요약 — 네이버 블로그 (RSS + 모바일 본문)."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date

from bs4 import BeautifulSoup

from .. import config
from ..http import FetchError, get_text, session
from ..timeutil import parse_rfc822
from . import SourceResult, clean_text, html_to_text, make_item, truncate

KEY = "editorial"
LABEL = "주요 사설"


def rss_url(blog_id: str) -> str:
    return f"https://rss.blog.naver.com/{blog_id}.xml"


def parse_rss(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    posts = []
    for it in root.iter("item"):
        title = clean_text(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        pub = parse_rfc822(it.findtext("pubDate") or "")
        desc = html_to_text(it.findtext("description") or "")
        posts.append({
            "title": title,
            "url": link.split("?")[0],
            "published": pub,
            "description": desc,
            "category": clean_text(it.findtext("category")),
        })
    return posts


def log_no(url: str) -> str | None:
    m = re.search(r"/(\d{9,})", url) or re.search(r"logNo=(\d+)", url)
    return m.group(1) if m else None


def parse_post_body(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    root = soup.select_one(".se-main-container") or soup.select_one("#postViewArea") or soup.select_one("#viewTypeSelector")
    if root is None:
        return ""
    paras = []
    for el in root.select(".se-text-paragraph, .se-module-text p, p"):
        t = clean_text(el.get_text(" "))
        if t and (not paras or paras[-1] != t):
            paras.append(t)
    text = "\n".join(paras) if paras else clean_text(root.get_text("\n"))
    return re.sub(r"\n{3,}", "\n\n", text)


def select_today(posts: list[dict], today: date, keyword: str) -> list[dict]:
    todays = [p for p in posts if p["published"] and p["published"].date() == today]
    if keyword:
        tagged = [p for p in todays if keyword in p["title"] or keyword in p["category"]]
        if tagged:
            return tagged
    return todays


def fetch(today: date) -> SourceResult:
    sess = session({"Referer": f"https://m.blog.naver.com/{config.NAVER_BLOG_ID}"})
    posts = parse_rss(get_text(sess, rss_url(config.NAVER_BLOG_ID)))
    if not posts:
        raise FetchError("블로그 RSS 에 글이 없습니다.")
    todays = select_today(posts, today, config.BLOG_TITLE_KEYWORD)
    if not todays:
        return SourceResult(False, message=f"당일 포스팅 없음 (최신: {posts[0]['title']})")
    items = []
    for p in todays[:5]:
        body = ""
        no = log_no(p["url"])
        if no:
            try:
                html = get_text(sess, f"https://m.blog.naver.com/PostView.naver?blogId={config.NAVER_BLOG_ID}&logNo={no}")
                body = parse_post_body(html)
            except FetchError:
                body = ""
        mobile = f"https://m.blog.naver.com/{config.NAVER_BLOG_ID}/{no}" if no else p["url"]
        items.append(make_item(
            p["title"], p["url"],
            mobile_url=mobile,
            published=p["published"].isoformat() if p["published"] else "",
            summary=truncate(p["description"], 500),
            body=truncate(body or p["description"], 12000),
        ))
    return SourceResult(True, items, meta={"blog_url": f"https://blog.naver.com/{config.NAVER_BLOG_ID}"})
