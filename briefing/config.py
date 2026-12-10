"""설정값. 대부분 환경변수로 덮어쓸 수 있다."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("BRIEFING_DATA_DIR", ROOT / "public" / "data"))

# 정기 실행 / 재시도 슬롯 (KST 시각). 첫 슬롯이 정기 실행, 나머지는 PENDING 재확인.
SCHEDULE_HOURS = [9, 11, 13, 15, 17]
# 이 시각(KST) 이후에도 당일 게시물이 없으면 MISSED(금일 미발행)로 확정.
DEADLINE_HOUR = 18

# 보관할 일자 수 (index.json 기준)
KEEP_DAYS = int(os.environ.get("BRIEFING_KEEP_DAYS", "90"))

USER_AGENT = os.environ.get(
    "BRIEFING_USER_AGENT",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
)
HTTP_TIMEOUT = float(os.environ.get("BRIEFING_HTTP_TIMEOUT", "20"))

# --- Tab: 일간조선해양 -------------------------------------------------------
HHIUN_LIST_URL = os.environ.get("HHIUN_LIST_URL", "https://www.hhiun.or.kr/board/SilBoard/")
# 로그인이 필요한 경우 브라우저에서 복사한 Cookie 헤더 값을 넣는다 (GitHub Secret 권장).
HHIUN_COOKIE = os.environ.get("HHIUN_COOKIE", "")

# --- Tab: 주요 경제뉴스 ------------------------------------------------------
DAILY_INSIGHT_URL = os.environ.get("DAILY_INSIGHT_URL", "https://daily-insight-blush.vercel.app/")
# 원본 앱이 JSON 데이터를 노출한다면 지정 (가장 안정적). 비어 있으면 HTML 파싱.
DAILY_INSIGHT_JSON_URL = os.environ.get("DAILY_INSIGHT_JSON_URL", "")
# 원본 앱의 '카테고리별 주요 뉴스' 중 가져올 카테고리 (원본: 경제,금융,기업,부동산,사회,국제,연예,스포츠)
ECONOMY_CATEGORIES = os.environ.get("ECONOMY_CATEGORIES", "경제,금융,기업,부동산")
ECONOMY_PER_CATEGORY = int(os.environ.get("ECONOMY_PER_CATEGORY", "10"))

# --- Tab: 주요 사설 ----------------------------------------------------------
NAVER_BLOG_ID = os.environ.get("NAVER_BLOG_ID", "kimbob0821")
# 당일 글 중 이 키워드가 제목에 들어간 글을 우선 채택 (없으면 당일 글 전체)
BLOG_TITLE_KEYWORD = os.environ.get("BLOG_TITLE_KEYWORD", "사설")

# --- Tab: HD현대 그룹 --------------------------------------------------------
# (검색어, 표시 태그) — 긴 이름이 먼저 매칭되도록 순서 유지
HD_AFFILIATES = [
    ("HD한국조선해양", "HD한국조선해양"),
    ("HD현대중공업", "HD현대중공업"),
    ("HD현대삼호", "HD현대삼호"),
    ("HD현대미포", "HD현대미포"),
    ("HD현대일렉트릭", "HD현대일렉트릭"),
    ("HD현대사이트솔루션", "HD현대사이트솔루션"),
    ("HD현대건설기계", "HD현대건설기계"),
    ("HD현대인프라코어", "HD현대인프라코어"),
    ("HD현대오일뱅크", "HD현대오일뱅크"),
    ("HD현대마린솔루션", "HD현대마린솔루션"),
    ("HD현대마린엔진", "HD현대마린엔진"),
    ("HD현대", "HD현대"),
]
HD_SEARCH_KEYWORDS = [
    k.strip()
    for k in os.environ.get(
        "HD_SEARCH_KEYWORDS",
        "HD현대,HD한국조선해양,HD현대중공업,HD현대삼호,HD현대미포,HD현대일렉트릭,HD현대사이트솔루션",
    ).split(",")
    if k.strip()
]
HD_MAX_ARTICLES = int(os.environ.get("HD_MAX_ARTICLES", "30"))
HD_LOOKBACK_HOURS = int(os.environ.get("HD_LOOKBACK_HOURS", "24"))

NAVER_CLIENT_ID = os.environ.get("NAVER_CLIENT_ID", "")
NAVER_CLIENT_SECRET = os.environ.get("NAVER_CLIENT_SECRET", "")

# --- LLM 요약 ----------------------------------------------------------------
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
# 비우면 사용 가능한 최신 Flash 모델을 자동 선택
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")

# --- 알림 --------------------------------------------------------------------
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
