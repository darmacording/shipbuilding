"""KST 시간 및 한국어 날짜 문자열 파싱 유틸."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

KST = timezone(timedelta(hours=9), "KST")


def now_kst() -> datetime:
    return datetime.now(KST)


def to_kst(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST)


def parse_rfc822(value: str) -> datetime | None:
    try:
        return to_kst(parsedate_to_datetime(value.strip()))
    except (TypeError, ValueError, IndexError):
        return None


def parse_iso(value: str) -> datetime | None:
    try:
        return to_kst(datetime.fromisoformat(value.strip().replace("Z", "+00:00")))
    except ValueError:
        return None


_FULL = re.compile(r"(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})")
_SHORT = re.compile(r"(?<![\d.])(\d{2})[.\-/](\d{1,2})[.\-/](\d{1,2})(?![\d])")
_MONTH_DAY = re.compile(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일")
# 주의: "오늘"/"today" 는 "오늘의 뉴스" 같은 제목에 흔해서 날짜로 보지 않음
_RELATIVE = re.compile(r"(\d+\s*(초|분|시간)\s*전|방금)")
_TIME_ONLY = re.compile(r"^\s*\d{1,2}:\d{2}(:\d{2})?\s*$")


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def find_dates(text: str, today: date) -> list[date]:
    """텍스트에 등장하는 날짜들을 찾는다.

    지원: 2026-12-10, 2026.12.10, 2026/12/10, 2026년 12월 10일, 26.12.10,
    12월 10일(올해로 간주), 'N시간 전'/'방금'(당일), '09:12' 단독(게시판의 당일 표기).
    """
    found: list[date] = []
    if not text:
        return found
    for m in _FULL.finditer(text):
        d = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            found.append(d)
    for m in _SHORT.finditer(text):
        d = _safe_date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            found.append(d)
    if not found:
        for m in _MONTH_DAY.finditer(text):
            d = _safe_date(today.year, int(m.group(1)), int(m.group(2)))
            if d:
                found.append(d)
    if _RELATIVE.search(text) or _TIME_ONLY.match(text):
        found.append(today)
    return found


def mentions_date(text: str, day: date) -> bool:
    return day in find_dates(text, day)


def korean_date_label(day: date) -> str:
    wd = "월화수목금토일"[day.weekday()]
    return f"{day.year}년 {day.month}월 {day.day}일 ({wd})"
