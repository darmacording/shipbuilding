import json
from datetime import date, datetime

from briefing.sources import daily_insight, hd_news, hhiun, naver_blog
from briefing.timeutil import KST, find_dates

TODAY = date(2026, 12, 10)
BOARD = "https://www.hhiun.or.kr/board/SilBoard/"


def test_find_dates_variants():
    assert TODAY in find_dates("작성일 2026-12-10", TODAY)
    assert TODAY in find_dates("2026.12.10", TODAY)
    assert TODAY in find_dates("2026년 12월 10일 (목)", TODAY)
    assert TODAY in find_dates("26.12.10", TODAY)
    assert TODAY in find_dates("12월 10일 사설", TODAY)
    assert TODAY in find_dates("3시간 전", TODAY)
    assert TODAY in find_dates("08:41", TODAY)
    assert find_dates("2026-12-09", TODAY) == [date(2026, 12, 9)]


def test_hhiun_list_picks_today(fixture_text):
    posts = hhiun.parse_list(fixture_text("hhiun_list.html"), BOARD, TODAY)
    assert len(posts) == 3  # 메뉴/페이지네이션 링크 제외
    todays = hhiun.pick_today(posts, TODAY)
    assert [p["title"] for p in todays] == ["[일간조선해양] 2026년 12월 10일자"]
    assert todays[0]["url"].startswith("https://www.hhiun.or.kr/board/SilBoard/view?idx=1532")


def test_hhiun_list_time_only_means_today(fixture_text):
    posts = hhiun.parse_list(fixture_text("hhiun_list_timeonly.html"), BOARD, TODAY)
    todays = hhiun.pick_today(posts, TODAY)
    assert [p["url"] for p in todays] == ["https://www.hhiun.or.kr/board/SilBoard/1600"]


def test_hhiun_detail(fixture_text):
    d = hhiun.parse_detail(fixture_text("hhiun_view.html"), BOARD + "view?idx=1532")
    assert d["body"].splitlines() == ["HD현대중공업, LNG선 4척 수주", "조선 3사 연간 수주 목표 초과 달성 전망"]
    assert d["attachments"][0]["name"] == "20261210_일간조선해양.pdf"
    assert d["images"] == ["https://www.hhiun.or.kr/upload/a.jpg"]


def test_insight_next_data(fixture_text):
    res = daily_insight.parse(fixture_text("insight_next.html"), "https://x.vercel.app/", TODAY)
    assert res.found and len(res.items) == 3
    assert res.items[0]["category"] == "거시경제"
    assert res.items[0]["summary"] == ["금리 2.50% 동결", "물가 안정세"]
    assert res.items[2]["category"] == "산업"


def test_insight_next_data_stale(fixture_text):
    res = daily_insight.parse(fixture_text("insight_next.html"), "https://x.vercel.app/", date(2026, 12, 11))
    assert not res.found


def test_insight_html(fixture_text):
    res = daily_insight.parse(fixture_text("insight_html.html"), "https://x.vercel.app/", TODAY)
    assert res.found
    titles = [i["title"] for i in res.items]
    assert titles == ["코스피 2,700 회복", "원·달러 환율 1,380원대", "HD현대, 美 조선소 협력 확대"]
    assert res.items[2]["category"] == "산업"
    assert res.items[0]["summary"] == ["외국인 순매수 전환으로 상승 마감"]


def test_blog_rss_today(fixture_text):
    posts = naver_blog.parse_rss(fixture_text("blog_rss.xml"))
    todays = naver_blog.select_today(posts, TODAY, "사설")
    assert [p["title"] for p in todays] == ["12월 10일 주요 신문 사설 요약"]
    assert todays[0]["url"] == "https://blog.naver.com/kimbob0821/224100000001"
    assert naver_blog.log_no(todays[0]["url"]) == "224100000001"
    assert not naver_blog.select_today(posts, date(2026, 12, 11), "사설")


def test_blog_body(fixture_text):
    body = naver_blog.parse_post_body(fixture_text("blog_post.html"))
    assert body.splitlines() == ["[조선일보] 반도체 특별법 처리 서둘러야", "- 주 52시간 예외 필요"]


def test_google_rss_dedupe_and_tags(fixture_text):
    arts = hd_news.parse_google_rss(fixture_text("google_rss.xml"))
    assert arts[0]["title"] == "HD현대중공업, 1.2조 LNG선 4척 수주" and arts[0]["press"] == "한국경제"
    now = datetime(2026, 12, 10, 9, 5, tzinfo=KST)
    fresh = [a for a in arts if a["published"] >= now.replace(day=9)]
    kept = hd_news.dedupe(fresh)
    assert len(kept) == 2
    lng = next(k for k in kept if "LNG" in k["title"])
    assert len(lng["related"]) == 1
    assert hd_news.tag_affiliates(lng["title"]) == ["HD현대중공업"]
    assert hd_news.tag_affiliates("HD현대, 그룹 인사") == ["HD현대"]
    assert hd_news.tag_affiliates("HD현대 정기선 부회장, HD현대미포 방문") == ["HD현대미포", "HD현대"]


def test_naver_api_parse():
    payload = '{"items":[{"title":"<b>HD현대</b>마린솔루션 상장","originallink":"https://a.com/1","link":"https://n.news.naver.com/1","description":"&quot;AM&quot; 사업 확대","pubDate":"Thu, 10 Dec 2026 08:00:00 +0900"}]}'
    a = hd_news.parse_naver_api(payload)[0]
    assert a["title"] == "HD현대마린솔루션 상장" and a["snippet"] == '"AM" 사업 확대'
    assert a["url"] == "https://a.com/1"


def test_build_items_extractive(monkeypatch):
    from briefing import config
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    arts = [{"title": "HD현대삼호 컨테이너선 인도", "url": "u", "press": "p", "origin": "google",
             "published": datetime(2026, 12, 10, 8, tzinfo=KST),
             "snippet": "HD현대삼호가 컨테이너선을 인도했다. 올해 누적 20척째다. 내년에도 증가 전망이다. 추가 문장이다."}]
    items, used = hd_news.build_items(arts, enrich=False)
    assert used == "extractive"
    assert len(items[0]["summary"]) == 3 and items[0]["tags"] == ["HD현대삼호"]


def test_today_word_is_not_a_date():
    assert find_dates("오늘의 경제 뉴스", TODAY) == []


def test_insight_loading_placeholder_is_not_completed():
    import pytest
    from briefing.http import FetchError
    html = '<html><body><h1>DAILY INSIGHT</h1><div class="card"><h3>뉴스를 불러오는 중</h3><p>DAILY INSIGHT</p></div></body></html>'
    arts, _, _ = daily_insight.extract(html, "https://x.vercel.app/")
    assert arts == []
    with pytest.raises(FetchError):
        daily_insight.parse(html, "https://x.vercel.app/", TODAY)


def test_insight_from_rendered_api_json():
    api = '{"date":"2026-12-10","news":[{"title":"A 기사","url":"https://a/1","summary":"s1","category":"증시"},' \
          '{"title":"B 기사","url":"https://a/2","summary":"s2","category":"증시"},' \
          '{"title":"C 기사","url":"https://a/3","summary":"s3","category":"산업"}]}'
    res = daily_insight.from_render("<html><body>뉴스</body></html>",
                                    [("https://x.vercel.app/api/config", '{"a":1}'), ("https://x.vercel.app/api/news", api)],
                                    "https://x.vercel.app/", TODAY)
    assert res.found and [i["title"] for i in res.items] == ["A 기사", "B 기사", "C 기사"]
    assert res.meta["api_url"] == "https://x.vercel.app/api/news"
    stale = daily_insight.from_render("<html></html>", [("u", api)], "https://x.vercel.app/", date(2026, 12, 11))
    assert not stale.found


def test_hhiun_image_post_drops_meta_body():
    html = """<div class="board_view"><div class="view_content">2026년 12월 10일 일간조선해양 조사통계부장 2026-12-10 08:33 조회 22 댓글 0
    <img src="https://s3/x/1.jpg"><img src="https://s3/x/2.jpg"></div></div>"""
    d = hhiun.parse_detail(html, BOARD + "2816369/")
    assert d["body"] == "" and d["images"] == ["https://s3/x/1.jpg", "https://s3/x/2.jpg"]


def test_dedupe_same_article_from_multiple_keywords():
    t = datetime(2026, 12, 10, 9, tzinfo=KST)
    a = {"title": "통합 HD현대重 1년 함정 수주는 숙제", "url": "https://g/1", "press": "뉴스웨이", "published": t, "snippet": ""}
    kept = hd_news.dedupe([dict(a), dict(a), dict(a, url="https://g/2", press="다른신문")])
    assert len(kept) == 1
    assert [r["press"] for r in kept[0]["related"]] == ["다른신문"]


def test_pick_gemini_model():
    from briefing.summarize import pick_gemini_model
    gen = ["generateContent"]
    models = [{"name": f"models/{n}", "supportedGenerationMethods": gen} for n in
              ["gemini-2.0-flash", "gemini-3.0-flash", "gemini-3.0-flash-lite", "gemini-3.5-flash-preview-11-2026",
               "gemini-3.0-pro", "gemini-3.0-flash-001"]]
    models.append({"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]})
    assert pick_gemini_model(models, "gemini-2.5-flash") == "gemini-3.0-flash"
    assert pick_gemini_model(models, "gemini-2.0-flash") == "gemini-2.0-flash"
    only_preview = [{"name": "models/gemini-4.0-flash-preview", "supportedGenerationMethods": gen}]
    assert pick_gemini_model(only_preview, "x") == "gemini-4.0-flash-preview"
    assert pick_gemini_model([], "x") is None


def test_gemini_falls_back_on_404(monkeypatch):
    from briefing import config, summarize

    class R:
        def __init__(self, code, body):
            self.status_code, self.text, self._b = code, json.dumps(body) if not isinstance(body, str) else body, body
        def raise_for_status(self): pass
        def json(self): return self._b

    gen = ["generateContent"]
    listing = {"models": [{"name": "models/gemini-2.5-flash", "supportedGenerationMethods": gen},
                          {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": gen}]}
    tried = []

    def fake_post(url, **kw):
        model = url.split("/models/")[1].split(":")[0]
        tried.append(model)
        if model == "gemini-2.5-flash":
            return R(404, '{"error":{"message":"no longer available. Please update your code to use models/gemini-3.5-flash-lite for"}}')
        out = {"summaries": [{"id": 0, "lines": ["요약1", "요약2"]}]}
        return R(200, {"candidates": [{"content": {"parts": [{"text": json.dumps(out, ensure_ascii=False)}]}}]})

    monkeypatch.setattr(config, "GEMINI_API_KEY", "k")
    monkeypatch.setattr(config, "GEMINI_MODEL", "")
    monkeypatch.setattr(summarize, "_gemini_candidates", None)
    monkeypatch.setattr(summarize.requests, "get", lambda *a, **k: R(200, listing))
    monkeypatch.setattr(summarize.requests, "post", fake_post)
    res, used = summarize.summarize_articles([{"title": "t", "snippet": ""}])
    assert res == [["요약1", "요약2"]]
    assert tried == ["gemini-2.5-flash", "gemini-3.5-flash-lite"]
    assert used == "gemini:gemini-3.5-flash-lite"


def test_insight_rendered_category_cards(fixture_text):
    res = daily_insight.from_render(fixture_text("insight_rendered.html"), [], "https://x.vercel.app/", TODAY)
    assert res.found and res.meta["via"] == "render-html"
    assert [(i["category"], i["title"]) for i in res.items] == [
        ("경제", "원·엔 동조화 약해졌다"), ("경제", "서울 아파트값 하락폭 커져도"), ("금융", "우리은행 정기예금 출시")]
    assert res.items[0]["url"] == "https://e.example/1" and res.items[0]["published"] == "2026.12.10 15:09"
    assert not daily_insight.from_render(fixture_text("insight_rendered.html"), [], "https://x.vercel.app/", date(2026, 12, 11)).found
