"""임의 JSON 구조에서 '기사 리스트'를 찾아내는 범용 워커 (Next.js __NEXT_DATA__ 등)."""
from __future__ import annotations

from typing import Any

TITLE_KEYS = ("title", "headline", "name", "subject", "제목")
URL_KEYS = ("url", "link", "href", "originalUrl", "originallink", "sourceUrl", "articleUrl")
SUMMARY_KEYS = ("summary", "summaries", "description", "insight", "content", "body", "text", "요약", "points", "bullets")
CATEGORY_KEYS = ("category", "section", "tag", "type", "카테고리")
DATE_KEYS = ("date", "publishedAt", "pubDate", "createdAt", "updatedAt", "published")
SOURCE_KEYS = ("source", "press", "publisher", "media", "언론사")
GENERIC_KEYS = {"items", "articles", "news", "data", "list", "props", "pageprops", "results", "entries", "posts", "children"}
GROUP_NAME_KEYS = ("category", "name", "title", "section", "label")


def _first(d: dict, keys) -> Any:
    lower = {k.lower(): v for k, v in d.items() if isinstance(k, str)}
    for k in keys:
        v = lower.get(k.lower())
        if v not in (None, "", [], {}):
            return v
    return None


def _as_text(v: Any) -> str | list[str]:
    if isinstance(v, list):
        return [str(x if not isinstance(x, dict) else _first(x, ("text", "content", "title")) or "") for x in v]
    if isinstance(v, dict):
        return str(_first(v, ("text", "content", "name")) or "")
    return str(v)


def _is_article(d: Any) -> bool:
    return isinstance(d, dict) and isinstance(_first(d, TITLE_KEYS), str) and (
        _first(d, URL_KEYS) is not None or _first(d, SUMMARY_KEYS) is not None
    )


def find_articles(data: Any, category: str = "") -> list[dict]:
    out: list[dict] = []

    def walk(node: Any, cat: str):
        if isinstance(node, list):
            arts = [x for x in node if _is_article(x)]
            if len(arts) >= 2 or (arts and len(node) == 1):
                for x in arts:
                    item = {
                        "title": str(_first(x, TITLE_KEYS)).strip(),
                        "url": str(_first(x, URL_KEYS) or ""),
                    }
                    s = _first(x, SUMMARY_KEYS)
                    if s is not None:
                        item["summary"] = _as_text(s)
                    c = _first(x, CATEGORY_KEYS)
                    item["category"] = str(c) if isinstance(c, str) else cat
                    d = _first(x, DATE_KEYS)
                    if isinstance(d, str):
                        item["date"] = d
                    src = _first(x, SOURCE_KEYS)
                    if isinstance(src, str):
                        item["press"] = src
                    out.append(item)
                return
            for x in node:
                walk(x, cat)
        elif isinstance(node, dict):
            name = _first(node, GROUP_NAME_KEYS)
            sub_cat = name if isinstance(name, str) and len(name) <= 30 else cat
            for k, v in node.items():
                if not isinstance(v, (list, dict)):
                    continue
                generic = k.startswith("_") or k.lower() in GENERIC_KEYS or len(k) > 20
                walk(v, sub_cat if generic or not isinstance(v, list) else k)

    walk(data, category)
    # 중복 제거
    seen, uniq = set(), []
    for a in out:
        key = (a["title"], a["url"])
        if key not in seen:
            seen.add(key)
            uniq.append(a)
    return uniq
