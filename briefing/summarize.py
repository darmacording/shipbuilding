"""기사 3줄 요약. Gemini → Groq → 추출식(키 없음) 순으로 시도."""
from __future__ import annotations

import json
import logging
import re
import time

import requests

from . import config

log = logging.getLogger(__name__)

PROMPT = """너는 조선·해양 산업 전문 브리핑 에디터다.
아래 HD현대 그룹 관련 기사 각각을 한국어 '핵심 3줄 요약'으로 정리하라.
규칙:
- 각 줄은 60자 이내의 개조식 문장(~함/~임 체)으로, 수치·고객사·선종·금액 등 사실 위주.
- 제공된 정보에 없는 내용은 추측하지 말 것. 정보가 부족하면 2줄 이하도 허용.
- 반드시 JSON 만 출력: {{"summaries": [{{"id": 기사번호, "lines": ["...", "...", "..."]}}]}}

기사 목록:
{articles}
"""

_SENT_SPLIT = re.compile(r"(?<=[.!?。])\s+|(?<=다\.)\s*|\n+")


def extractive(snippet: str, title: str) -> list[str]:
    text = re.sub(r"\s+", " ", snippet or "").strip()
    sents = [s.strip() for s in _SENT_SPLIT.split(text) if s and len(s.strip()) > 10]
    out = []
    for s in sents:
        if s not in out and s != title:
            out.append(s if len(s) <= 120 else s[:118] + "…")
        if len(out) == 3:
            break
    return out  # 본문 정보가 없으면 제목 반복 대신 빈 요약


def _format(batch: list[dict]) -> str:
    rows = []
    for i, a in enumerate(batch):
        rows.append(f"[{i}] 제목: {a['title']}\n언론사: {a.get('press', '')}\n내용: {a.get('snippet', '')[:1500]}")
    return "\n\n".join(rows)


def _parse(text: str, n: int) -> dict[int, list[str]]:
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    data = json.loads(text)
    out = {}
    for s in data.get("summaries", []):
        try:
            idx = int(s["id"])
        except (KeyError, ValueError, TypeError):
            continue
        lines = [str(x).strip() for x in s.get("lines", []) if str(x).strip()]
        if 0 <= idx < n and lines:
            out[idx] = lines[:3]
    return out


_GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
def rank_gemini_models(models: list[dict], preferred: str = "") -> list[str]:
    """generateContent 가능한 Flash 계열을 선호 순으로: 지정 모델 → 최신 정식 → 프리뷰 → lite."""
    usable = [m["name"].removeprefix("models/") for m in models
              if "generateContent" in m.get("supportedGenerationMethods", [])]
    skip = re.compile(r"(image|tts|audio|live|embed|vision|thinking|exp|learnlm|robotics|computer)", re.I)
    flash = [n for n in usable if n.startswith("gemini-") and "flash" in n and not skip.search(n)]

    def key(n: str) -> tuple:
        m = re.search(r"gemini-(\d+)(?:\.(\d+))?", n)
        ver = (int(m.group(1)), int(m.group(2) or 0)) if m else (0, 0)
        tier = 2 if "lite" in n else 1 if ("preview" in n or re.search(r"-\d{3,}$", n)) else 0
        return (tier, (-ver[0], -ver[1]), "latest" not in n, len(n))

    ranked = sorted(flash, key=key)
    if preferred and preferred in usable:
        ranked = [preferred] + [n for n in ranked if n != preferred]
    return ranked


def pick_gemini_model(models: list[dict], preferred: str) -> str | None:
    ranked = rank_gemini_models(models, preferred)
    return ranked[0] if ranked else None


_gemini_candidates: list[str] | None = None


def _candidates() -> list[str]:
    global _gemini_candidates
    if _gemini_candidates is None:
        ranked: list[str] = []
        try:
            r = requests.get(f"{_GEMINI_BASE}/models", params={"key": config.GEMINI_API_KEY, "pageSize": 1000}, timeout=30)
            r.raise_for_status()
            ranked = rank_gemini_models(r.json().get("models", []), config.GEMINI_MODEL)
        except requests.RequestException as e:
            log.warning("Gemini 모델 목록 조회 실패: %s", e.__class__.__name__)
        if config.GEMINI_MODEL and config.GEMINI_MODEL not in ranked:
            ranked.insert(0, config.GEMINI_MODEL)
        _gemini_candidates = ranked[:6]
    return _gemini_candidates


def _resolve_gemini_model() -> str:
    c = _candidates()
    return c[0] if c else (config.GEMINI_MODEL or "gemini-flash-latest")


def _gemini(prompt: str) -> str:
    """사용 가능한 모델을 찾을 때까지 후보를 차례로 시도 (404 = 단종/신규 사용자 불가)."""
    busy_retries = 0
    while True:
        model = _resolve_gemini_model()
        r = requests.post(
            f"{_GEMINI_BASE}/models/{model}:generateContent",
            params={"key": config.GEMINI_API_KEY},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
            },
            timeout=120,
        )
        if r.status_code == 404 and _gemini_candidates and len(_gemini_candidates) > 1:
            suggested = re.search(r"use models/([\w.\-]+)", r.text)
            _gemini_candidates.pop(0)
            if suggested and suggested.group(1) not in _gemini_candidates:
                _gemini_candidates.insert(0, suggested.group(1))
            log.info("Gemini %s 사용 불가(404) → %s 로 재시도", model, _gemini_candidates[0])
            continue
        if r.status_code in (429, 500, 502, 503, 504) and busy_retries < 3:
            busy_retries += 1  # 일시적 과부하: 5s, 15s, 30s 후 재시도
            log.info("Gemini %s HTTP %d → %d초 후 재시도", model, r.status_code, (5, 15, 30)[busy_retries - 1])
            time.sleep((5, 15, 30)[busy_retries - 1])
            continue
        if r.status_code >= 400:
            # 키가 로그에 남지 않도록 URL 대신 모델명과 응답 본문 일부만 기록
            raise RuntimeError(f"Gemini {model} HTTP {r.status_code}: {r.text[:300]}")
        parts = r.json()["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))


def _groq(prompt: str) -> str:
    r = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
        json={
            "model": config.GROQ_MODEL,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=90,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def backend() -> str:
    if config.GEMINI_API_KEY:
        return "gemini"
    if config.GROQ_API_KEY:
        return "groq"
    return "extractive"


def summarize_articles(articles: list[dict], batch_size: int = 10) -> tuple[list[list[str]], str]:
    """각 기사에 대한 요약 줄 목록과 사용된 백엔드명을 반환."""
    which = backend()
    results: list[list[str]] = [extractive(a.get("snippet", ""), a["title"]) for a in articles]
    if which == "extractive":
        return results, which
    call = _gemini if which == "gemini" else _groq
    used = which
    for start in range(0, len(articles), batch_size):
        batch = articles[start:start + batch_size]
        try:
            parsed = _parse(call(PROMPT.format(articles=_format(batch))), len(batch))
        except Exception as e:  # noqa: BLE001 — 요약 실패는 추출식으로 대체
            log.warning("LLM 요약 실패(%s): %s", which, e)
            used = f"{which}+extractive"
            continue
        for i, lines in parsed.items():
            results[start + i] = lines
    if which == "gemini":
        used = used.replace("gemini", f"gemini:{_resolve_gemini_model()}", 1)
    return results, used
