"""取得処理（Fetcher）をまとめたファイル。サイトごとのクラスと、type名→クラスの対応表(FETCHERS)を持つ。"""
import json
import re
import time
import xml.etree.ElementTree as ET
from abc import ABC, abstractmethod
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

import requests

from models import JST, Item


# ===== base =====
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


# ===== demo =====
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


# ===== rss =====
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


# ===== ics =====
"""iCalendar(.ics) フィードを読み込んでイベントにする汎用Fetcher。

config例:
  - {type: ics, kind: event, url: "https://.../xxx.ics"}
"""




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


# ===== helloproject =====
"""ハロー!プロジェクト公式サイトのスケジュールJSONを読む。

  https://helloproject.com/json/<更新トークン>/<年>_schedules.json   （スケジュール）
  https://helloproject.com/json/<更新トークン>/<年>_news_list.json   （ニュース）

<更新トークン>（例: 2611232200-xxxx）はファイルごとに別で、更新のたびに変わる可能性が
あるため、対応するページ(+読み込まれるJS)から毎回探し、見つからなければ config の
json_url にフォールバックする（その場合は古いデータの恐れがあるので警告を出す）。
"""


BASE = "https://helloproject.com"
TOKEN_RE = re.compile(r"(/json/[0-9A-Za-z_-]+/)")
NEWS_URL_FMT = BASE + "/news/{id}/"
SCRIPT_RE = re.compile(r"""<script[^>]+src=["']([^"']+)["']""", re.I)

# 定期番組・誕生日・雑誌/Web連載は既定で除外（configで変更可）
DEFAULT_CATEGORIES = ["CONCERT", "EVENT", "STAGE", "STREAM", "RELEASE", "TICKET", "TV", "RADIO"]
PREFIX_CATEGORIES = {"TV", "RADIO", "WEB", "MAGAZINE", "RELEASE", "TICKET", "STREAM"}


def _at(date_str: str, hhmm: str | None) -> datetime:
    """'2026-04-24' + '25:10' -> 2026-04-25 01:10（24時超えの深夜表記に対応）"""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    if not hhmm:
        return d
    h, m = (int(x) for x in hhmm.split(":"))
    return d + timedelta(hours=h, minutes=m)


def convert(data: dict, artists: dict, categories: list, skip_recurring: bool = True) -> list[Item]:
    """artists: {設定のグループキー: ハロプロ側のアーティストID}"""
    items: list[Item] = []
    ordinal: dict = defaultdict(int)
    for e in sorted(data.get("items", []), key=lambda x: (x.get("date", ""), (x.get("schedule") or {}).get("start") or "")):
        matched = [k for k, aid in artists.items() if aid in e.get("artistsSearch", [])]
        if not matched or e.get("category") not in categories:
            continue
        sch = e.get("schedule") or {}
        if skip_recurring and sch.get("label"):      # 「毎週木曜日」など
            continue
        title = ((e.get("title") or {}).get("content") or "").strip()
        if not title or not e.get("date"):
            continue
        cat = e["category"]
        if cat in PREFIX_CATEGORIES:
            title = f"[{cat}] {title}"
        if e.get("isFc"):
            title = "[FC] " + title
        link = (e.get("link") or {}).get("link") or ""
        url = urljoin(BASE, link) if link else ""
        note = ((e.get("note") or {}).get("content") or "").strip()
        venue = note if cat in ("CONCERT", "EVENT", "STAGE") and not note.startswith("※") else ""

        start_s, end_s = sch.get("start"), sch.get("end")
        all_day = not start_s
        # 同じ日・同じ演目の複数公演（昼夜）を区別。時刻が変わっても「変更」として検知できるよう順番で識別
        base_key = f"{title}|{e['date']}|{link}"
        ordinal[base_key] += 1
        items.append(Item(
            group="+".join(matched), kind="event", title=title, url=url,
            key=f"{base_key}|{ordinal[base_key]}",
            start=_at(e["date"], start_s), end=_at(e["date"], end_s) if end_s else None,
            all_day=all_day, venue=venue,
        ))
    return items


def convert_news(data: dict, artists: dict) -> list[Item]:
    items: list[Item] = []
    for e in data.get("items", []):
        matched = [k for k, aid in artists.items() if aid in e.get("artistsSearch", [])]
        title = ((e.get("title") or {}).get("content") or "").strip()
        if not matched or not title or "id" not in e:
            continue
        if e.get("flag") == "UPDATE":
            title = "[更新] " + title
        link = (e.get("link") or {}).get("link") or ""
        url = urljoin(BASE, link) if link else NEWS_URL_FMT.format(id=e["id"])
        items.append(Item(
            group="+".join(matched), kind="news", title=title, url=url,
            key=str(e["id"]),
            published=datetime.strptime(e["date"], "%Y-%m-%d") if e.get("date") else None,
        ))
    return items


class _HpJsonBase(Fetcher):
    SUFFIX = ""          # "_schedules.json" など

    def __init__(self, group, source):
        super().__init__(group, source)
        self.warnings: list[str] = []
        self.method = ""

    def _discover_static(self, pat) -> str | None:
        """ページ本体と読み込まれるJSの文字列から探す（軽い）。"""
        page = self.source["page_url"]
        html = polite_get(page).text
        texts = [html]
        for src in SCRIPT_RE.findall(html)[:6]:
            full = urljoin(page, src)
            if full.startswith(BASE):
                texts.append(polite_get(full).text)
        for t in texts:
            m = pat.search(t)
            if m:
                return m.group(1)
        return None

    def _discover_browser(self, pat) -> str | None:
        """実ブラウザでページを開き、発生した通信のURLから拾う（重いが確実）。
        playwright 未導入なら None。"""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return None
        found: list[str] = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                page = browser.new_page(user_agent=UA)
                # 画像・動画・フォントは不要。通信量と時間を減らす
                page.route("**/*", lambda r: r.abort()
                           if r.request.resource_type in ("image", "media", "font") else r.continue_())
                page.on("request", lambda r: found.append(r.url) if pat.search(r.url) else None)
                page.goto(self.source["page_url"], wait_until="networkidle", timeout=60000)
            finally:
                browser.close()
        return pat.search(found[0]).group(1) if found else None

    def _base_path(self) -> str:
        pat = re.compile(r"(/json/[0-9A-Za-z_-]+/)\d{4}" + re.escape(self.SUFFIX))
        for name, fn in (("静的探索", self._discover_static), ("ブラウザ探索", self._discover_browser)):
            try:
                found = fn(pat)
                if found:
                    self.method = name
                    return found
            except Exception as ex:
                self.warnings.append(f"ハロプロ({self.SUFFIX}): {name}に失敗 ({ex})")
        fb = TOKEN_RE.search(self.source.get("json_url", ""))
        if not fb:
            raise RuntimeError("json_url も未設定でトークンを特定できません")
        self.method = "フォールバック(json_url)"
        self.warnings.append(
            f"ハロプロ({self.SUFFIX}): 最新のJSON URLを特定できず、設定の json_url を使用（古いデータの可能性）")
        return fb.group(1)

    def _load_years(self) -> list[dict]:
        base_path = self._base_path()
        year = datetime.now().year
        out = []
        for i, y in enumerate((year, year + 1)):
            try:
                resp = polite_get(f"{BASE}{base_path}{y}{self.SUFFIX}")
                out.append(json.loads(resp.content))
            except Exception:
                if i == 0:
                    raise
        return out            # 来年分はまだ無いことがある


class HelloProjectJsonFetcher(_HpJsonBase):
    """スケジュール（ライブ・イベント・出演情報）"""
    SUFFIX = "_schedules.json"

    def fetch(self) -> list[Item]:
        cats = self.source.get("categories", DEFAULT_CATEGORIES)
        skip = self.source.get("skip_recurring", True)
        items: list[Item] = []
        for data in self._load_years():
            items += convert(data, self.source["artists"], cats, skip)
        return items


class HelloProjectNewsFetcher(_HpJsonBase):
    """ニュース一覧"""
    SUFFIX = "_news_list.json"

    def fetch(self) -> list[Item]:
        items: list[Item] = []
        for data in self._load_years():
            items += convert_news(data, self.source["artists"])
        return items


# ===== 登録表: configの type 名 → Fetcherクラス =====
FETCHERS = {
    "rss": RssFetcher,
    "ics": IcsFetcher,
    "helloproject_json": HelloProjectJsonFetcher,
    "helloproject_news": HelloProjectNewsFetcher,
    "demo": DemoFetcher,
}
