from __future__ import annotations
import hashlib
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    JST = ZoneInfo("Asia/Tokyo")
except Exception:                    # tzdata が無い環境(Windows等)用。日本は夏時間なしなので固定でよい
    JST = timezone(timedelta(hours=9))


@dataclass
class Item:
    group: str                      # config.yaml のグループキー
    kind: str                       # "news" | "event"
    title: str
    url: str = ""
    key: str = ""                   # 同一性判定を上書きしたい時（同じURLに複数イベントがある等）
    published: datetime | None = None
    start: datetime | None = None   # event用（タイムゾーン無しはJSTとして扱う）
    end: datetime | None = None
    all_day: bool = False
    venue: str = ""

    @property
    def id(self) -> str:
        ident = self.key or self.url or self.title
        return hashlib.sha1(f"{self.group}|{self.kind}|{ident}".encode()).hexdigest()

    @property
    def content_hash(self) -> str:
        """内容が変わったか（日時変更など）の検知用。"""
        s = f"{self.title}|{self.start}|{self.end}|{self.all_day}|{self.venue}"
        return hashlib.sha1(s.encode()).hexdigest()

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("published", "start", "end"):
            d[k] = d[k].isoformat() if d[k] else None
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Item":
        d = dict(d)
        for k in ("published", "start", "end"):
            d[k] = datetime.fromisoformat(d[k]) if d.get(k) else None
        return cls(**d)


def group_label(group: str, names: dict) -> str:
    """'angerme+juice_juice' -> 'アンジュルム・Juice=Juice'"""
    return "・".join(names.get(k, k) for k in group.split("+"))
