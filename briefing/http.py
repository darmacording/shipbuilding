"""공통 HTTP 세션."""
from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import config


class FetchError(RuntimeError):
    pass


def session(extra_headers: dict | None = None) -> requests.Session:
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": config.USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.6",
        }
    )
    if extra_headers:
        s.headers.update(extra_headers)
    retry = Retry(total=2, backoff_factor=1.5, status_forcelist=(429, 500, 502, 503, 504))
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    return s


def get_text(sess: requests.Session, url: str, **kw) -> str:
    try:
        r = sess.get(url, timeout=config.HTTP_TIMEOUT, **kw)
    except requests.RequestException as e:
        raise FetchError(f"{url} 접속 실패: {e.__class__.__name__}") from e
    if r.status_code == 403:
        raise FetchError(f"{url} 접근 차단(403). 쿠키/User-Agent 설정을 확인하세요.")
    if r.status_code >= 400:
        raise FetchError(f"{url} HTTP {r.status_code}")
    if not r.encoding or r.encoding.lower() == "iso-8859-1":
        r.encoding = r.apparent_encoding
    return r.text
