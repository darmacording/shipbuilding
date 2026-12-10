"""기사 3줄 요약. Gemini → Groq → 추출식(키 없음) 순으로 시도."""
from __future__ import annotations

import json
import logging
import re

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


def _gemini(prompt: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent"
    r = requests.post(
        url,
        params={"key": config.GEMINI_API_KEY},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
        },
        timeout=90,
    )
    r.raise_for_status()
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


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
    return results, used
