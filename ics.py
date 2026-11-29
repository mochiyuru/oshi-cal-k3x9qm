"""iCalendar(.ics) フィードを読み込んでイベントにする汎用Fetcher。

config例:
  - {type: ics, kind: event, url: "https://.../xxx.ics"}
"""
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from models import JST, Item
from .base import Fetcher, polite_get



def _unfold(text: str) -> list[str]:
    out: list[str] = []
    for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if ln.startswith((" ", "\t")) and out:
            out[-1] += ln[1:]
        else:
            out.append(ln)
    return out


def _unesc(s: str) -> str:
    return (s.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",")
             .replace("\\;", ";").replace("\\\\", "\\"))


def _parse_dt(params: str, value: str):
    """(naive JST datetime, all_day) を返す。"""
    value = value.strip()
    if "VALUE=DATE" in params or re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value[:8], "%Y%m%d"), True
    if value.endswith("Z"):
        dt = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        return dt.astimezone(JST).replace(tzinfo=None), False
    dt = datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    m = re.search(r"TZID=([^;:]+)", params)
    if m:
        try:
            dt = dt.replace(tzinfo=ZoneInfo(m.group(1))).astimezone(JST).replace(tzinfo=None)
        except Exception:
            pass
    return dt, False


def parse_ics(text: str, group: str) -> list[Item]:
    items, cur = [], None
    for ln in _unfold(text):
        if ln == "BEGIN:VEVENT":
            cur = {}
        elif ln == "END:VEVENT" and cur is not None:
            if cur.get("DTSTART"):
                start, all_day = cur["DTSTART"]
                end = cur["DTEND"][0] if cur.get("DTEND") else None
                if all_day and end:          # 終日イベントのDTENDは翌日(排他的)
                    end = None
                items.append(Item(
                    group=group, kind="event",
                    title=cur.get("SUMMARY", "").strip(),
                    url=cur.get("URL", ""), key=cur.get("UID", ""),
                    start=start, end=end, all_day=all_day,
                    venue=cur.get("LOCATION", "").strip(),
                ))
            cur = None
        elif cur is not None and ":" in ln:
            head, _, value = ln.partition(":")
            name, _, params = head.partition(";")
            if name in ("DTSTART", "DTEND"):
                try:
                    cur[name] = _parse_dt(params, value)
                except ValueError:
                    pass
            elif name in ("SUMMARY", "LOCATION", "URL", "UID"):
                cur[name] = _unesc(value)
    return items


class IcsFetcher(Fetcher):
    def fetch(self) -> list[Item]:
        return parse_ics(polite_get(self.url).text, self.group)
