"""텔레그램 알림 (장애/미발행)."""
from __future__ import annotations

import logging

import requests

from . import config

log = logging.getLogger(__name__)


def telegram(text: str) -> bool:
    if not (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID):
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": config.TELEGRAM_CHAT_ID, "text": text, "disable_web_page_preview": True},
            timeout=15,
        )
        return r.ok
    except requests.RequestException as e:
        log.warning("텔레그램 전송 실패: %s", e)
        return False


def report(doc: dict) -> str | None:
    """ERROR 상태 소스가 있으면 알림 메시지를 만든다."""
    bad = [st for st in doc["sources"].values() if st["status"] == "ERROR"]
    if not bad:
        return None
    lines = [f"⚠️ 데일리 브리핑 수집 오류 ({doc['date']})"]
    for st in bad:
        nxt = (st.get("next_retry") or "")[11:16]
        lines.append(f"• {st['label']}: {st['message'][:200]}" + (f" → {nxt} 재시도" if nxt else ""))
    return "\n".join(lines)
