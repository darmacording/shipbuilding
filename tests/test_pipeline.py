import json
from datetime import date, datetime

from briefing import pipeline
from briefing.sources import SourceResult
from briefing.timeutil import KST


def at(h, m=0):
    return datetime(2026, 12, 10, h, m, tzinfo=KST)


def fetchers(found: dict):
    def mk(key):
        def f(today: date):
            v = found.get(key)
            if isinstance(v, Exception):
                raise v
            return SourceResult(True, [{"title": key}]) if v else SourceResult(False, message="없음")
        return f
    return {k: mk(k) for k in pipeline.SOURCES}


def test_next_retry_slots():
    assert pipeline.next_retry(at(9, 2)).hour == 11
    assert pipeline.next_retry(at(15, 30)).hour == 17
    assert pipeline.next_retry(at(17, 5)) is None
    assert pipeline.next_retry(at(7)).hour == 9


def test_retry_loop_until_completed(tmp_path):
    calls = []
    fx = fetchers({"hd": True, "economy": True, "editorial": True, "hhiun": False})
    orig = fx["hhiun"]
    fx["hhiun"] = lambda d: (calls.append(1), orig(d))[1]

    doc = pipeline.run(now=at(9, 2), data_dir=tmp_path, fetchers=fx)
    s = doc["sources"]
    assert s["hd"]["status"] == "COMPLETED" and s["hd"]["completed_at"].startswith("2026-12-10T09:02")
    assert s["hhiun"]["status"] == "PENDING" and s["hhiun"]["next_retry"] == "2026-12-10T11:00+09:00"

    # 11시: 완료된 소스는 다시 호출하지 않음
    fx["hd"] = lambda d: (_ for _ in ()).throw(AssertionError("should not refetch"))
    doc = pipeline.run(now=at(11, 1), data_dir=tmp_path, fetchers=fx)
    assert doc["sources"]["hhiun"]["attempts"] == 2 and len(calls) == 2

    # 13시: 게시물 발견 → COMPLETED
    fx["hhiun"] = fetchers({"hhiun": True})["hhiun"]
    doc = pipeline.run(now=at(13, 4), data_dir=tmp_path, fetchers=fx)
    assert doc["sources"]["hhiun"]["status"] == "COMPLETED"
    assert not pipeline.needs_run(now=at(13, 5), data_dir=tmp_path)
    latest = json.loads((tmp_path / "latest.json").read_text())
    assert latest["date"] == "2026-12-10"
    assert json.loads((tmp_path / "index.json").read_text())["dates"] == ["2026-12-10"]


def test_timeout_marks_missed(tmp_path):
    fx = fetchers({"hd": True, "economy": True, "editorial": True, "hhiun": False})
    for h in (9, 11, 13, 15):
        doc = pipeline.run(now=at(h), data_dir=tmp_path, fetchers=fx)
        assert doc["sources"]["hhiun"]["status"] == "PENDING"
    doc = pipeline.run(now=at(17, 3), data_dir=tmp_path, fetchers=fx)
    st = doc["sources"]["hhiun"]
    assert st["status"] == "MISSED" and st["attempts"] == 5
    assert st["message"].startswith(pipeline.MISSED_MESSAGE)
    # MISSED 는 정기 실행에서 다시 시도하지 않지만, 수동 강제 실행은 가능
    fx["hhiun"] = fetchers({"hhiun": True})["hhiun"]
    doc = pipeline.run(now=at(18, 30), data_dir=tmp_path, fetchers=fx)
    assert doc["sources"]["hhiun"]["status"] == "MISSED"
    doc = pipeline.run(now=at(19), data_dir=tmp_path, fetchers=fx, force=True, only=["hhiun"])
    assert doc["sources"]["hhiun"]["status"] == "COMPLETED"


def test_error_is_retried_and_isolated(tmp_path):
    fx = fetchers({"hd": RuntimeError("403 차단"), "economy": True, "editorial": True, "hhiun": True})
    doc = pipeline.run(now=at(9), data_dir=tmp_path, fetchers=fx)
    assert doc["sources"]["hd"]["status"] == "ERROR"
    assert doc["sources"]["hd"]["message"] == "403 차단"
    assert doc["sources"]["economy"]["status"] == "COMPLETED"
    from briefing import notify
    assert "HD현대 그룹" in notify.report(doc)


def test_completed_items_survive_forced_failure(tmp_path):
    fx = fetchers({k: True for k in pipeline.SOURCES})
    pipeline.run(now=at(9), data_dir=tmp_path, fetchers=fx)
    fx["hd"] = fetchers({"hd": False})["hd"]
    doc = pipeline.run(now=at(10), data_dir=tmp_path, fetchers=fx, force=True, only=["hd"])
    # 강제 재수집이 실패해도 기존 항목은 보존
    assert doc["sources"]["hd"]["items"] == [{"title": "hd"}]
    assert doc["sources"]["hd"]["status"] == "COMPLETED"
    assert doc["sources"]["hd"]["message"].startswith("재수집 실패")
