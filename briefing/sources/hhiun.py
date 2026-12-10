"""Tab: 일간조선해양 — hhiun.or.kr SilBoard 게시판.

게시판 마크업을 특정 CSS 클래스에 의존하지 않고 휴리스틱으로 파싱한다:
  1) 목록 페이지에서 게시글 링크(같은 게시판 경로 + 글 번호) 를 모으고,
  2) 링크가 속한 행(tr/li) 텍스트에서 게시일을 찾아 당일 글을 고른 뒤,
  3) 상세 페이지 본문과 첨부파일 링크를 추출한다.
"""
from __future__ import annotations

import re
from datetime import date
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from .. import config
from ..http import FetchError, get_text, session
from ..timeutil import find_dates
from . import SourceResult, clean_text, make_item, truncate

KEY = "hhiun"
LABEL = "일간조선해양"

_ATTACH_RE = re.compile(r"(download|filedown|file_down|attach|\.(pdf|hwp|hwpx|docx?|xlsx?|pptx?|zip|jpg|png)(\?|$))", re.I)
_DETAIL_HINT = re.compile(r"(view|read|detail|wr_id=|idx=|no=|seq=|num=|/\d{2,}/?$|/\d{2,}\?)", re.I)
_BODY_SELECTORS = [
    "#bo_v_con", ".view_content", ".view-content", ".board_view .content", ".board-view-content",
    ".bbs_view", ".bbs-view", ".viewContent", ".view_cont", ".board_view", ".view",
    "article", "td.content", ".content",
]


def _row_of(a: Tag) -> Tag:
    for parent in a.parents:
        if parent.name in ("tr", "li"):
            return parent
        if parent.name == "div" and parent.get("class") and len(parent.get_text(strip=True)) < 400:
            # 카드형 목록 대응: 작은 div 블록
            if any(c for c in parent.get("class") if re.search(r"(item|row|list|card|subject)", c, re.I)):
                return parent
    return a.parent or a


def parse_list(html: str, base_url: str, today: date) -> list[dict]:
    """목록 페이지에서 게시글(제목, url, 날짜 후보)을 추출."""
    soup = BeautifulSoup(html, "html.parser")
    base_path = urlparse(base_url).path.rstrip("/")
    posts: dict[str, dict] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("#", "javascript:", "mailto:")):
            continue
        url = urljoin(base_url, href)
        path = urlparse(url).path
        same_board = base_path and base_path.lower() in path.lower()
        if not same_board or not _DETAIL_HINT.search(url):
            continue
        if urlparse(url).query and re.search(r"(page|pg)=\d+$", url) and not re.search(r"(wr_id|idx|no|seq)=", url):
            continue  # 페이지네이션 링크
        title = clean_text(a.get_text(" "))
        if len(title) < 4 or title.isdigit():
            continue
        row = _row_of(a)
        row_text = clean_text(row.get_text(" "))
        dates = find_dates(row_text.replace(title, " "), today) or find_dates(title, today)
        prev = posts.get(url)
        if prev and len(prev["title"]) >= len(title):
            continue
        posts[url] = {"title": title, "url": url, "dates": dates}
    return list(posts.values())


def pick_today(posts: list[dict], today: date) -> list[dict]:
    return [p for p in posts if today in p["dates"]]


def parse_detail(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript", "nav", "header", "footer", "form"]):
        t.decompose()
    # 선택자는 구체적인 것부터: 처음으로 의미 있는 본문(30자+)을 가진 요소를 채택
    best: Tag | None = None
    for sel in _BODY_SELECTORS:
        cands = [el for el in soup.select(sel) if len(el.get_text(strip=True)) >= 30]
        if cands:
            best = max(cands, key=lambda el: len(el.get_text(strip=True)))
            break
    attachments = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = urljoin(url, a["href"])
        if _ATTACH_RE.search(href) and href not in seen:
            seen.add(href)
            name = clean_text(a.get_text(" ")) or href.rsplit("/", 1)[-1]
            attachments.append({"name": truncate(name, 80), "url": href})
    body = ""
    images = []
    if best is not None:
        for img in best.find_all("img", src=True):
            images.append(urljoin(url, img["src"]))
        for br in best.find_all("br"):
            br.replace_with("\n")
        for p in best.find_all(["p", "div", "li", "tr"]):
            p.append("\n")
        body = clean_text(best.get_text())
    if images and len(body) < 300 and re.search(r"(조회|댓글)\s*\d+", body):
        # 스크랩 이미지가 본문인 게시글: 남은 텍스트는 제목·작성자·조회수 같은 메타정보뿐
        body = ""
    return {"body": truncate(body, 8000), "attachments": attachments[:20], "images": images[:40]}


def _needs_login(html: str) -> bool:
    return bool(re.search(r'type=["\']password["\']', html, re.I)) and not re.search(r"SilBoard", html)


def fetch(today: date) -> SourceResult:
    headers = {"Referer": config.HHIUN_LIST_URL}
    if config.HHIUN_COOKIE:
        headers["Cookie"] = config.HHIUN_COOKIE
    sess = session(headers)
    html = get_text(sess, config.HHIUN_LIST_URL)
    if _needs_login(html):
        raise FetchError("일간조선해양 게시판이 로그인을 요구합니다. HHIUN_COOKIE 를 설정하세요.")
    posts = parse_list(html, config.HHIUN_LIST_URL, today)
    if not posts:
        raise FetchError("게시판 목록에서 게시글을 찾지 못했습니다(마크업 변경 가능성).")
    todays = pick_today(posts, today)
    if not todays:
        latest = posts[0]["title"] if posts else ""
        return SourceResult(False, message=f"당일 게시물 없음 (최신: {latest})")
    items = []
    for p in todays[:3]:
        try:
            detail = parse_detail(get_text(sess, p["url"]), p["url"])
        except FetchError as e:
            detail = {"body": "", "note": str(e)}
        items.append(make_item(p["title"], p["url"], date=today.isoformat(), **detail))
    return SourceResult(True, items, meta={"board_url": config.HHIUN_LIST_URL})
