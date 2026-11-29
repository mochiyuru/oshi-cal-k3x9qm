from datetime import datetime, timedelta

from models import Item
from .base import Fetcher


class DemoFetcher(Fetcher):
    """動作確認用。ネットワークに出ない。"""

    def fetch(self) -> list[Item]:
        base = datetime.now().replace(hour=18, minute=0, second=0, microsecond=0)
        return [
            Item(group=self.group, kind="news", title=f"[demo] {self.group} 新着ニュース",
                 url=f"https://example.com/{self.group}/news/1", published=datetime.now()),
            Item(group=self.group, kind="event", title=f"[demo] {self.group} ライブ",
                 url=f"https://example.com/{self.group}/schedule", key="live-1",
                 start=base + timedelta(days=14), end=base + timedelta(days=14, hours=2),
                 venue="どこかのホール"),
        ]
