import json
import sqlite3
from datetime import datetime
from models import Item


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS items(
                 id TEXT PRIMARY KEY, hash TEXT, kind TEXT,
                 first_seen TEXT, last_seen TEXT, payload TEXT)"""
        )

    def is_empty(self) -> bool:
        return self.db.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0

    def classify(self, item: Item) -> str:
        """'new' | 'changed' | 'same'"""
        row = self.db.execute("SELECT hash FROM items WHERE id=?", (item.id,)).fetchone()
        if row is None:
            return "new"
        return "same" if row[0] == item.content_hash else "changed"

    def upsert(self, item: Item) -> None:
        now = datetime.now().isoformat()
        payload = json.dumps(item.to_dict(), ensure_ascii=False)
        self.db.execute(
            """INSERT INTO items(id,hash,kind,first_seen,last_seen,payload)
               VALUES(?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET hash=excluded.hash,
                 last_seen=excluded.last_seen, payload=excluded.payload""",
            (item.id, item.content_hash, item.kind, now, now, payload),
        )

    def known_groups(self) -> set:
        keys: set = set()
        for (payload,) in self.db.execute("SELECT payload FROM items"):
            keys.update(json.loads(payload)["group"].split("+"))
        return keys

    def events(self) -> list[Item]:
        rows = self.db.execute("SELECT payload FROM items WHERE kind='event'").fetchall()
        return [Item.from_dict(json.loads(r[0])) for r in rows]

    def commit(self) -> None:
        self.db.commit()
