"""取得 → 差分検出 → 通知 → ics出力。

  python main.py                 # 本番（DISCORD_WEBHOOK_URL / NTFY_TOPIC があれば通知）
  python main.py --dry-run       # 通知を標準出力に出すだけ
  python main.py --demo          # ネット接続なしの動作確認（demo.db を使用）
"""
import argparse
import re
import sys

import yaml

from fetchers import FETCHERS
from models import group_label
from ics_writer import write_ics
from notifier import format_line, send
from store import Store


def is_known(group: str, known: set) -> bool:
    """このアイテムのグループが、実行前から登録済みか。
    新しく追加したグループの既存分を一斉通知してしまわないよう、未登録なら静かに登録する。"""
    return bool(set(group.split("+")) & known)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--db", default="state.db")
    ap.add_argument("--ics", default="docs/calendar.ics")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--notify-test", action="store_true", help="テスト通知を1通送って終了")
    args = ap.parse_args()

    if args.notify_test:
        send(["✅ idol-notify のテスト通知です。これが届けば通知の設定はOKです。"])
        return 0

    cfg = yaml.safe_load(open(args.config, encoding="utf-8"))
    groups = cfg["groups"]
    notify_first = cfg.get("notify_on_first_run", False)

    if args.demo:
        args.db, args.ics, notify_first = "demo.db", "demo.ics", True
        for g in groups.values():
            g["sources"] = [{"type": "demo", "kind": "news"}]

    store = Store(args.db)
    first_run = store.is_empty()
    known = store.known_groups()          # 実行前からDBにあるグループ
    names = {k: v["name"] for k, v in groups.items()}
    lines, errors = [], []

    for gkey, g in groups.items():
        for src in g.get("sources", []):
            try:
                fetcher = FETCHERS[src["type"]](gkey, src)
                items = fetcher.fetch()
                errors += [f"⚠️ {w}" for w in getattr(fetcher, "warnings", [])]
            except Exception as ex:  # 1ソースの失敗で全体を止めない
                errors.append(f"⚠️ [{g['name']}] 取得失敗 ({src.get('type')}): {ex}")
                continue
            inc, exc = src.get("include_regex"), src.get("exclude_regex")
            if inc:
                items = [i for i in items if re.search(inc, i.title)]
            if exc:
                items = [i for i in items if not re.search(exc, i.title)]
            for it in items:
                status = store.classify(it)
                if status != "same":
                    store.upsert(it)
                    if notify_first or is_known(it.group, known):
                        lines.append(format_line(group_label(it.group, names), status, it))

    store.commit()
    send(lines + errors, dry_run=args.dry_run or args.demo)
    n = write_ics(store.events(), names, args.ics, cfg.get("ics_keep_past_days", 30))
    print(f"完了: 通知{len(lines)}件 / エラー{len(errors)}件 / ics {n}イベント / 初回={first_run}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
