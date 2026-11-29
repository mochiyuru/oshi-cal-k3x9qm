"""ハロー!プロジェクト公式サイトのスケジュールJSONを読む。

  https://helloproject.com/json/<更新トークン>/<年>_schedules.json   （スケジュール）
  https://helloproject.com/json/<更新トークン>/<年>_news_list.json   （ニュース）

<更新トークン>（例: 2611232200-xxxx）はファイルごとに別で、更新のたびに変わる可能性が
あるため、対応するページ(+読み込まれるJS)から毎回探し、見つからなければ config の
json_url にフォールバックする（その場合は古いデータの恐れがあるので警告を出す）。
"""
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from urllib.parse import urljoin

from models import Item
from .base import UA, Fetcher, polite_get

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
