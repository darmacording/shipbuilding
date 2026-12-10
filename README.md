# Daily Briefing Hub — 통합 데일리 뉴스 & 브리핑

조선·해양 전문지, 주요 경제뉴스, 사설 요약, HD현대 그룹 기사를 **한 화면 4개 탭**으로 보여주는 웹 앱.
매일 09:00(KST) 정기 수집, 원본이 아직 안 올라왔으면 **2시간 간격 재확인(11·13·15·17시)**, 18:00 마감.

| 탭 | 소스 | 수집 방식 | 코드 |
| --- | --- | --- | --- |
| HD현대 (첫 화면) | Google 뉴스 RSS (+ 네이버 뉴스 검색 API, 선택) | 24시간 이내 기사 → 중복 제거 → 계열사 태그 → 3줄 요약 (Gemini/Groq, 키 없으면 추출식) | `briefing/sources/hd_news.py` |
| 일간조선해양 | `hhiun.or.kr/board/SilBoard/` | 목록에서 당일 게시글 → 본문·첨부파일 추출 | `briefing/sources/hhiun.py` |
| 경제뉴스 | `daily-insight-blush.vercel.app` | JSON URL → `__NEXT_DATA__` → HTML 카드 순으로 파싱, 페이지에 당일 날짜가 있어야 완료 | `briefing/sources/daily_insight.py` |
| 사설 | `blog.naver.com/kimbob0821` | RSS에서 당일 글(제목에 「사설」 우선) → 모바일 본문 | `briefing/sources/naver_blog.py` |

## 구조

```
briefing/            Python 수집기 (requests + BeautifulSoup)
  pipeline.py        상태 기반 스케줄러 (PENDING/ERROR → COMPLETED/MISSED)
  summarize.py       Gemini → Groq → 추출식 요약
  notify.py          텔레그램 알림
public/              정적 프론트엔드 (Vercel/Cloudflare Pages 그대로 배포)
  data/              수집 결과 YYYY-MM-DD.json, latest.json, index.json (Actions가 커밋)
api/refresh.js       [지금 업데이트] → GitHub Actions 실행 (Vercel 함수)
functions/api/       같은 기능의 Cloudflare 함수 (Pages / worker/index.js 공용)
wrangler.jsonc       Cloudflare Workers 배포 설정
.github/workflows/   briefing.yml (스케줄 수집), test.yml (pytest)
```

## 상태 로직

- 09:00 실행: 소스별로 당일 게시물이 있으면 `COMPLETED`, 없으면 `PENDING`(다음 재확인 시각 기록), 접속 실패면 `ERROR`(재시도 + 텔레그램 알림).
- 11·13·15·17시: `COMPLETED`/`MISSED`가 아닌 소스만 다시 확인. 이미 완료된 소스는 건드리지 않음.
- 17시 확인에서도 없으면 `MISSED` → 앱에 「금일 미발행 또는 업데이트 대기 중」.
- 수동 새로고침(`--force`)은 모든 소스를 다시 수집하며, 재수집이 실패해도 이미 확보한 데이터는 유지.
- Actions cron이 늦게 돌거나 중복 실행돼도 실행 시각(KST) 기준으로 판단하므로 안전함.

## 설정 순서

1. **GitHub Actions 비밀값** (Settings → Secrets and variables → Actions) — 모두 선택 사항

   | 이름 | 용도 |
   | --- | --- |
   | `GEMINI_API_KEY` | HD현대 기사 3줄 요약 (`GEMINI_MODEL` 기본 `gemini-2.5-flash`) |
   | `GROQ_API_KEY` | Gemini 키가 없을 때 대체 요약 |
   | `NAVER_CLIENT_ID` / `NAVER_CLIENT_SECRET` | 네이버 뉴스 검색 API (기사 스니펫이 있어 요약 품질↑) |
   | `HHIUN_COOKIE` | 게시판이 로그인을 요구할 때, 브라우저 로그인 후 복사한 Cookie 값 |
   | `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | 수집 오류·워크플로 실패 알림 |

   Variables 탭에 `DAILY_INSIGHT_JSON_URL`을 넣으면 경제뉴스를 HTML 대신 JSON으로 가져옴 (원본 앱이 JSON을 제공한다면 가장 안정적).

2. **스케줄 실행 브랜치**: GitHub의 예약(cron) 워크플로는 **기본 브랜치에서만** 돎. 이 코드를 기본 브랜치에 병합해야 자동 수집이 시작됨.

3. **배포 — Cloudflare Pages (권장) 또는 Vercel**

   **Cloudflare (Workers)**: Workers & Pages → Create application → GitHub 저장소 연결 → `shipbuilding`
   - Project(Worker) name: `daily-briefing-hub` (`wrangler.jsonc`의 name과 같게)
   - Build command: 비움 / Deploy command: `npx wrangler deploy`
   - `public/`이 정적 파일로, `worker/index.js`가 `/api/refresh`로 배포됨

   **Cloudflare Pages**(구 방식)를 쓸 경우: Build command 비움, Build output directory `public` — `functions/api/refresh.js` 사용

   **Vercel**: 저장소를 연결하면 `vercel.json`대로 `public/`이 배포되고 `api/refresh.js`가 함수가 됨.

   어느 쪽이든 Actions가 데이터를 커밋할 때마다 자동 재배포됨. [지금 업데이트] 버튼용 환경변수(Cloudflare는 Worker의 *Settings → Variables and Secrets*):
   - `ADMIN_KEY` — 버튼 누를 때 입력할 키 (기기에 저장됨)
   - `GH_DISPATCH_TOKEN` — Fine-grained PAT, 이 저장소에 *Actions: Read and write*
   - `GH_REPO` — `darmacording/shipbuilding`, `GH_REF` — 기본 브랜치명

   환경변수를 넣지 않으면 버튼이 GitHub Actions 실행 페이지를 열어줌 (*Run workflow*로 수동 실행).

## 로컬 실행

```bash
pip install -r requirements-dev.txt
```

```bash
python -m briefing run            # 정기 패스
```

```bash
python -m briefing run --force    # 전체 강제 재수집
```

```bash
python -m briefing run --only hhiun,editorial
```

```bash
python -m briefing status
```

```bash
python -m http.server -d public 8000   # http://localhost:8000
```

```bash
python -m pytest -q
```

## 첫 실행 때 확인할 점

이 코드는 개발 환경에서 원본 사이트에 접속할 수 없어 **실제 페이지 대신 예시 HTML로 테스트**했음. 첫 Actions 실행 후 각 탭을 확인하고, 문제가 있으면 해당 파서만 조정하면 됨.

- **일간조선해양**: 특정 CSS 클래스에 의존하지 않는 휴리스틱(같은 게시판 경로의 글 링크 + 행의 날짜). 403/로그인 요구 시 `HHIUN_COOKIE` 설정. 본문이 이미지/PDF뿐이면 첨부파일 링크로 표시됨.
- **경제뉴스**: daily-insight 앱의 실제 구조를 모르는 상태라 범용 파서. 앱이 JSON(예: `/data/latest.json`)을 내보내게 하고 `DAILY_INSIGHT_JSON_URL`로 지정하는 것을 권장.
- **사설**: 네이버 블로그 RSS는 형식이 안정적. 당일 글 판정은 RSS 게시 시각(KST) 기준.
- **HD현대**: Google 뉴스 RSS는 본문 스니펫이 없어서, 키 없이 쓰면 요약 줄이 비어 보일 수 있음 → 네이버 API 키 또는 Gemini 키 권장.
