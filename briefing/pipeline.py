"""상태 기반(Stateful) 수집 파이프라인.

일자별 문서 ``public/data/YYYY-MM-DD.json`` 에 소스별 상태를 기록한다.

상태:
  PENDING   당일 게시물 미확인 → 다음 재시도 슬롯에 재확인
  ERROR     접속/파싱 실패 → PENDING 과 동일하게 재시도 (알림 대상)
  COMPLETED 당일 데이터 확보 → 당일 재시도 종료
  MISSED    마지막 슬롯까지 미확보 → "금일 미발행 또는 업데이트 대기 중"

실행 시각과 무관하게 멱등(idempotent)이다: 이미 COMPLETED/MISSED 인 소스는
``force`` 없이는 건드리지 않으므로, GitHub Actions cron 이 지연·중복 실행돼도 안전하다.
"""
from __future__ import annotations

import json
import logging
import traceback
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from . import config
from .sources import SourceResult, daily_insight, hd_news, hhiun, naver_blog
from .timeutil import KST, korean_date_label, now_kst

log = logging.getLogger(__name__)

# 표시 순서 = 앱 탭 순서
SOURCES = {
    hd_news.KEY: (hd_news.LABEL, hd_news.fetch),
    hhiun.KEY: (hhiun.LABEL, hhiun.fetch),
    daily_insight.KEY: (daily_insight.LABEL, daily_insight.fetch),
    naver_blog.KEY: (naver_blog.LABEL, naver_blog.fetch),
}

PENDING, ERROR, COMPLETED, MISSED = "PENDING", "ERROR", "COMPLETED", "MISSED"
FINAL = {COMPLETED, MISSED}
MISSED_MESSAGE = "금일 미발행 또는 업데이트 대기 중"


def next_retry(now: datetime) -> datetime | None:
    """now 이후의 다음 재시도 슬롯. 마감(DEADLINE_HOUR) 이후면 None."""
    for h in config.SCHEDULE_HOURS:
        slot = now.replace(hour=h, minute=0, second=0, microsecond=0)
        if slot > now:
            return slot
    return None


def day_path(day: date, data_dir: Path | None = None) -> Path:
    return (data_dir or config.DATA_DIR) / f"{day.isoformat()}.json"


def new_doc(day: date) -> dict:
    return {
        "date": day.isoformat(),
        "date_label": korean_date_label(day),
        "generated_at": None,
        "sources": {
            key: {"key": key, "label": label, "status": PENDING, "attempts": 0, "items": [],
                  "last_checked": None, "completed_at": None, "next_retry": None, "message": "", "meta": {}}
            for key, (label, _) in SOURCES.items()
        },
    }


def load_doc(day: date, data_dir: Path | None = None) -> dict:
    p = day_path(day, data_dir)
    doc = new_doc(day)
    if p.exists():
        saved = json.loads(p.read_text(encoding="utf-8"))
        for key, st in saved.get("sources", {}).items():
            if key in doc["sources"]:
                doc["sources"][key].update(st)
        doc["generated_at"] = saved.get("generated_at")
    return doc


def _apply(st: dict, res: SourceResult | None, err: str | None, now: datetime) -> None:
    st["attempts"] += 1
    st["last_checked"] = now.isoformat(timespec="seconds")
    if err is None and res is not None and res.found:
        st.update(status=COMPLETED, items=res.items, completed_at=st["last_checked"],
                  next_retry=None, message=res.message, meta=res.meta)
        return
    if st["status"] == COMPLETED:
        # 수동 강제 재수집이 실패해도 이미 확보한 당일 데이터는 유지
        st["message"] = f"재수집 실패, 기존 데이터 유지: {err or (res.message if res else '')}"
        return
    st["status"] = ERROR if err else PENDING
    st["message"] = err or (res.message if res else "")
    if res is not None and res.meta:
        st["meta"] = res.meta
    nxt = next_retry(now)
    if nxt is None or now.hour >= config.DEADLINE_HOUR:
        st["status"] = MISSED
        st["next_retry"] = None
        st["message"] = f"{MISSED_MESSAGE} ({st['message']})" if st["message"] else MISSED_MESSAGE
    else:
        st["next_retry"] = nxt.isoformat(timespec="minutes")


def run(now: datetime | None = None, force: bool = False, only: list[str] | None = None,
        data_dir: Path | None = None,
        fetchers: dict[str, Callable[[date], SourceResult]] | None = None) -> dict:
    """한 번의 수집 패스. 갱신된 일자 문서를 반환하고 파일로 저장한다."""
    now = (now or now_kst()).astimezone(KST)
    today = now.date()
    doc = load_doc(today, data_dir)
    fetchers = fetchers or {k: f for k, (_, f) in SOURCES.items()}
    for key, st in doc["sources"].items():
        if only and key not in only:
            continue
        if st["status"] in FINAL and not force:
            continue
        res, err = None, None
        try:
            res = fetchers[key](today)
        except Exception as e:  # noqa: BLE001 — 한 소스 실패가 다른 소스를 막지 않도록
            err = str(e) or e.__class__.__name__
            log.error("[%s] 수집 실패: %s\n%s", key, err, traceback.format_exc())
        _apply(st, res, err, now)
        log.info("[%s] %s (%d건) %s", key, st["status"], len(st["items"]), st["message"])
    doc["generated_at"] = now.isoformat(timespec="seconds")
    save(doc, data_dir)
    return doc


def save(doc: dict, data_dir: Path | None = None) -> None:
    d = data_dir or config.DATA_DIR
    d.mkdir(parents=True, exist_ok=True)
    text = json.dumps(doc, ensure_ascii=False, indent=1)
    (d / f"{doc['date']}.json").write_text(text, encoding="utf-8")
    (d / "latest.json").write_text(text, encoding="utf-8")
    days = sorted((p.stem for p in d.glob("20??-??-??.json")), reverse=True)
    for old in days[config.KEEP_DAYS:]:
        (d / f"{old}.json").unlink()
    index = {"dates": days[: config.KEEP_DAYS], "latest": doc["date"], "updated_at": doc["generated_at"]}
    (d / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")


def needs_run(now: datetime | None = None, data_dir: Path | None = None) -> bool:
    """오늘 문서에 아직 최종 상태가 아닌 소스가 있는지."""
    now = (now or now_kst()).astimezone(KST)
    doc = load_doc(now.date(), data_dir)
    return any(st["status"] not in FINAL for st in doc["sources"].values())
