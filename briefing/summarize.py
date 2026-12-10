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


_GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
_gemini_model: str | None = None


def pick_gemini_model(models: list[dict], preferred: str) -> str | None:
    """ListModels 결과에서 사용할 모델 선택: 지정 모델 → 최신 정식 Flash → 최신 Flash(프리뷰 포함)."""
    usable = [m["name"].removeprefix("models/") for m in models
              if "generateContent" in m.get("supportedGenerationMethods", [])]
    if preferred in usable:
        return preferred
    skip = re.compile(r"(lite|image|tts|audio|live|embed|vision|thinking|exp|learnlm|robotics|computer)", re.I)
    flash = [n for n in usable if n.startswith("gemini-") and "flash" in n and not skip.search(n)]

    def version(n: str) -> tuple:
        m = re.search(r"gemini-(\d+)(?:\.(\d+))?", n)
        return (int(m.group(1)), int(m.group(2) or 0)) if m else (0, 0)

    stable = [n for n in flash if "preview" not in n and not re.search(r"-\d{3,}$", n)]
    for pool in (stable, flash):
        if pool:
            return sorted(pool, key=lambda n: (version(n), "latest" in n, -len(n)), reverse=True)[0]
    return None


def _resolve_gemini_model() -> str:
    global _gemini_model
    if _gemini_model:
        return _gemini_model
    try:
        r = requests.get(f"{_GEMINI_BASE}/models", params={"key": config.GEMINI_API_KEY, "pageSize": 1000}, timeout=30)
        r.raise_for_status()
        chosen = pick_gemini_model(r.json().get("models", []), config.GEMINI_MODEL)
    except requests.RequestException as e:
        log.warning("Gemini 모델 목록 조회 실패: %s", e)
        chosen = None
    _gemini_model = chosen or config.GEMINI_MODEL
    if _gemini_model != config.GEMINI_MODEL:
        log.info("Gemini 모델 %s 사용 불가 → %s 로 자동 선택", config.GEMINI_MODEL, _gemini_model)
    return _gemini_model


def _gemini(prompt: str) -> str:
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
    if r.status_code >= 400:
        # 키가 로그에 남지 않도록 URL 대신 모델명과 응답 본문 일부만 기록
        raise RuntimeError(f"Gemini {model} HTTP {r.status_code}: {r.text[:200]}")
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
    if which == "gemini":
        which = f"gemini:{_resolve_gemini_model()}"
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
