import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime

from models import Item
from .base import Fetcher, polite_get

ATOM = "{http://www.w3.org/2005/Atom}"


def _parse_date(s: str | None):
    if not s:
        return None
    try:
        return parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None


class RssFetcher(Fetcher):
    """RSS 2.0 / Atom 共通。ニュース用。"""

    def fetch(self) -> list[Item]:
        root = ET.fromstring(polite_get(self.url).content)
        items = []
        for e in root.iter("item"):
            items.append(Item(
                group=self.group, kind="news",
                title=(e.findtext("title") or "").strip(),
                url=(e.findtext("link") or "").strip(),
                published=_parse_date(e.findtext("pubDate")),
            ))
        for e in root.iter(ATOM + "entry"):
            link = e.find(ATOM + "link")
            items.append(Item(
                group=self.group, kind="news",
                title=(e.findtext(ATOM + "title") or "").strip(),
                url=(link.get("href") if link is not None else ""),
                published=_parse_date(e.findtext(ATOM + "updated")),
            ))
        return items
