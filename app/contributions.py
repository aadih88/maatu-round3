"""SQLite authority for contribution manifests; v1 JSON is imported once per runtime."""
import json
import sqlite3
from contextlib import closing


class Contributions:
    def __init__(self,runtime,root,confined,id_pattern):
        self.db=confined(runtime,"review.sqlite3")
        with closing(sqlite3.connect(self.db)) as cx, cx:
            cx.execute("CREATE TABLE IF NOT EXISTS contribution (id TEXT PRIMARY KEY, draft TEXT, publication TEXT, lifecycle TEXT NOT NULL DEFAULT 'active')")
            cx.execute("CREATE TABLE IF NOT EXISTS storage_version (version INTEGER PRIMARY KEY)")
            if cx.execute("SELECT 1 FROM storage_version WHERE version=1").fetchone():
                return
            for entry in root.iterdir():
                if not id_pattern.fullmatch(entry.name):
                    continue
                entry=confined(root,entry.name)
                docs=[]
                for filename in ("draft.json","published.json"):
                    path=confined(entry,filename)
                    docs.append(path.read_text(encoding="utf-8") if path.is_file() and path.stat().st_nlink==1 else None)
                if docs[0]:
                    status=next((f for f in ("withdrawn","hidden") if confined(entry,f).exists()),"active")
                    cx.execute("INSERT INTO contribution VALUES(?,?,?,?)",(entry.name,*docs,status))
            cx.execute("INSERT INTO storage_version VALUES(1)")

    def get(self,lesson,published=False):
        with closing(sqlite3.connect(self.db)) as cx:
            row=cx.execute("SELECT draft,publication,lifecycle FROM contribution WHERE id=?",(lesson,)).fetchone()
        return (json.loads(row[int(published)]),row[2]) if row and row[int(published)] else (None,None)

    def put(self,path,state,mirror):
        column="publication" if path.name=="published.json" else "draft"
        with closing(sqlite3.connect(self.db)) as cx,cx:
            cx.execute(f"INSERT INTO contribution (id,{column}) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET {column}=excluded.{column}",
                       (state["id"],json.dumps(state,ensure_ascii=False)))
            mirror(path,state)

    def lifecycle(self,lesson,status):
        with closing(sqlite3.connect(self.db)) as cx,cx:
            cx.execute("UPDATE contribution SET lifecycle=? WHERE id=?",(status,lesson))
