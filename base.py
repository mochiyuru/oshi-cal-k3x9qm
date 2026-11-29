import time
from abc import ABC, abstractmethod
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests

from models import Item

UA = "idol-notify/0.1 (personal use)"
_robots_cache: dict[str, RobotFileParser | None] = {}


def polite_get(url: str, delay: float = 2.0) -> requests.Response:
    """robots.txt を確認し、アクセス間隔を空けて取得する。"""
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots_cache:
        rp = RobotFileParser()
        try:
            r = requests.get(base + "/robots.txt", headers={"User-Agent": UA}, timeout=15)
            rp.parse(r.text.splitlines() if r.ok else [])
            _robots_cache[base] = rp
        except requests.RequestException:
            _robots_cache[base] = None  # 取得できなければ許可扱い
    rp = _robots_cache[base]
    if rp is not None and not rp.can_fetch(UA, url):
        raise PermissionError(f"robots.txt で禁止: {url}")
    time.sleep(delay)
    resp = requests.get(url, headers={"User-Agent": UA}, timeout=20)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding if resp.encoding in (None, "ISO-8859-1") else resp.encoding
    return resp


class Fetcher(ABC):
    def __init__(self, group: str, source: dict):
        self.group = group
        self.source = source
        self.kind = source.get("kind", "news")
        self.url = source.get("url", "")

    @abstractmethod
    def fetch(self) -> list[Item]:
        ...
