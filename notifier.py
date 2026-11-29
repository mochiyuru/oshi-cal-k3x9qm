import os

import requests

LABEL = {"new": "🆕", "changed": "🔄"}


def format_line(group_name: str, status: str, item) -> str:
    head = f"{LABEL[status]} [{group_name}] {item.title}"
    if item.kind == "event" and item.start:
        when = item.start.strftime("%Y-%m-%d") if item.all_day else item.start.strftime("%Y-%m-%d %H:%M")
        head += f"\n   📅 {when}" + (f" @ {item.venue}" if item.venue else "")
    if status == "changed":
        head += "\n   （内容が更新されました）"
    return head + (f"\n   {item.url}" if item.url else "")


def _chunks(lines: list[str], limit: int = 1100):
    buf = ""
    for ln in lines:
        if buf and len(buf) + len(ln) + 2 > limit:
            yield buf
            buf = ""
        buf += ("\n\n" if buf else "") + ln
    if buf:
        yield buf


def send(lines: list[str], dry_run: bool = False) -> None:
    if not lines:
        return
    webhook = os.environ.get("DISCORD_WEBHOOK_URL")
    ntfy = os.environ.get("NTFY_TOPIC")
    for text in _chunks(lines):
        if dry_run or not (webhook or ntfy):
            print("---- (通知: dry-run/未設定) ----\n" + text)
            continue
        if webhook:
            requests.post(webhook, json={"content": text}, timeout=15).raise_for_status()
        if ntfy:
            requests.post(f"https://ntfy.sh/{ntfy}", data=text.encode(), timeout=15).raise_for_status()
