"""ハロプロのJSON URL（更新コード）を、実際にどの方法で特定できるか確認する。
  python check_tokens.py
playwright を使うには:  pip install playwright && python -m playwright install chromium
"""
import yaml
from fetchers import FETCHERS

cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
for gkey, g in cfg["groups"].items():
    for src in g.get("sources", []):
        if not src["type"].startswith("helloproject"):
            continue
        f = FETCHERS[src["type"]](gkey, src)
        try:
            path = f._base_path()
            print(f"{src['type']}: {path}   [{f.method}]")
        except Exception as ex:
            print(f"{src['type']}: 失敗 {ex}")
        for w in f.warnings:
            print("   警告:", w)
