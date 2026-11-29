import hashlib
import os
from datetime import datetime, timedelta, timezone

from models import JST, group_label



def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    b, out, limit = line.encode(), [], 75
    while len(b) > limit:
        cut = limit
        while (b[cut] & 0xC0) == 0x80:
            cut -= 1
        out.append(b[:cut].decode())
        b, limit = b[cut:], 74
    out.append(b.decode())
    return "\r\n ".join(out)


def _utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=JST)
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def write_ics(events, group_names: dict, path: str, keep_past_days: int = 30) -> int:
    cutoff = datetime.now() - timedelta(days=keep_past_days)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//idol-notify//JP",
             "CALSCALE:GREGORIAN", "X-WR-CALNAME:推しスケジュール", "X-WR-TIMEZONE:Asia/Tokyo"]
    n = 0
    for e in sorted((e for e in events if e.start), key=lambda e: e.start):
        if e.start.replace(tzinfo=None) < cutoff:
            continue
        gname = group_label(e.group, group_names)
        lines += ["BEGIN:VEVENT", f"UID:{e.id}@idol-notify",
                  "DTSTAMP:20260101T000000Z"]
        if e.all_day:
            lines.append(f"DTSTART;VALUE=DATE:{e.start.strftime('%Y%m%d')}")
            lines.append(f"DTEND;VALUE=DATE:{(e.start + timedelta(days=1)).strftime('%Y%m%d')}")
        else:
            lines.append(f"DTSTART:{_utc(e.start)}")
            lines.append(f"DTEND:{_utc(e.end or e.start + timedelta(hours=2))}")
        lines.append(f"SUMMARY:{_esc(f'[{gname}] {e.title}')}")
        if e.venue:
            lines.append(f"LOCATION:{_esc(e.venue)}")
        if e.url:
            lines.append(f"URL:{e.url}")
        lines.append("END:VEVENT")
        n += 1
    lines.append("END:VCALENDAR")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(_fold(l) for l in lines) + "\r\n")
    return n
