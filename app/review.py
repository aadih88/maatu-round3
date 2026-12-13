"""One local learner. Each attempt moves from prompt to reveal to one rating."""
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException

INTERVALS = {"recognized":timedelta(minutes=10),"supported":timedelta(minutes=20),"again": timedelta(minutes=10), "remembered": timedelta(days=1),
             "retrieval": timedelta(minutes=15), "help": timedelta(minutes=10), "meaning": timedelta(minutes=5)}


SKILLS = {
    "remembered":{"comprehension":"understood","independent_retrieval":"remembered"},
    "recognized":{"comprehension":"understood","independent_retrieval":"needed_help"},
    "retrieval":{"comprehension":"understood","spoken_expression":"difficult"},
    "meaning":{"comprehension":"unclear"}, "supported":{"supported_retrieval":"remembered_with_support"},
    "help":{"independent_retrieval":"needed_help"}}


def observations(conn,source,lesson,version,values,at):
    for skill,value in values.items():
        conn.execute("INSERT OR IGNORE INTO skill_observation VALUES(?,?,?,?,?,?)",
                     (source,lesson,version,skill,value,at))

def clock():
    return datetime.now(timezone.utc)


def initialize(root):
    with closing(sqlite3.connect(root / "review.sqlite3")) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS review (
            attempt TEXT PRIMARY KEY, lesson TEXT NOT NULL, version TEXT NOT NULL,
            prompted TEXT NOT NULL, revealed TEXT, rating TEXT, rated TEXT, due TEXT)""")
        conn.execute("CREATE INDEX IF NOT EXISTS review_items ON review(lesson, version, rated)")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS spoken_assessment(attempt TEXT PRIMARY KEY,lesson TEXT,version TEXT,outcome TEXT,at TEXT);
            CREATE TABLE IF NOT EXISTS skill_observation(source TEXT, lesson TEXT,version TEXT,skill TEXT,value TEXT,at TEXT,PRIMARY KEY(source,skill));
            CREATE TABLE IF NOT EXISTS interaction (
                id TEXT PRIMARY KEY, lesson TEXT NOT NULL, version TEXT NOT NULL,
                kind TEXT NOT NULL, at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS interaction_item ON interaction(lesson,version,at);
            CREATE TABLE IF NOT EXISTS bookmark (lesson TEXT PRIMARY KEY, version TEXT NOT NULL);
        """)
        conn.commit()


def record(root, lesson, version, body):
    attempt = body.get("attempt")
    action = body.get("action")
    rating = body.get("rating")
    try:
        attempt = str(UUID(attempt))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(422, "Invalid attempt ID.")
    if action not in ("prompt", "reveal", "rate") or (
        action == "rate" and (not isinstance(rating, str) or rating not in INTERVALS)
    ) or (action != "rate" and rating is not None):
        raise HTTPException(422, "Choose a valid recall action and self-rating.")
    if body.get("version") != version:
        raise HTTPException(409, "Lesson changed. Start a new recall.")
    now = clock()
    with closing(sqlite3.connect(root / "review.sqlite3")) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM review WHERE attempt=?", (attempt,)).fetchone()
        if row and (row["lesson"], row["version"]) != (lesson, version):
            raise HTTPException(409, "Attempt belongs to another item.")
        if action == "prompt":
            conn.execute("INSERT OR IGNORE INTO review(attempt,lesson,version,prompted) VALUES(?,?,?,?)",
                         (attempt, lesson, version, now.isoformat()))
        elif not row:
            raise HTTPException(409, "Start recall first.")
        elif action == "reveal":
            conn.execute("UPDATE review SET revealed=COALESCE(revealed,?) WHERE attempt=?", (now.isoformat(), attempt))
        elif not row["revealed"] or (row["rating"] and row["rating"] != rating):
            raise HTTPException(409, "Reveal before rating. A saved rating is final.")
        elif not row["rating"]:
            due = (now + INTERVALS[rating]).isoformat()
            observations(conn,attempt,lesson,version,SKILLS.get(rating,{}),now.isoformat())
            conn.execute("UPDATE review SET rating=?, rated=?, due=? WHERE attempt=?",
                         (rating, now.isoformat(), due, attempt))
        saved = conn.execute("SELECT revealed, rating, due AS due_at FROM review WHERE attempt=?", (attempt,)).fetchone()
        return dict(saved)


def schedule(root):
    with closing(sqlite3.connect(root / "review.sqlite3")) as conn:
        return {(lesson, version): due for lesson, version, due in conn.execute(
            "SELECT lesson, version, due FROM review WHERE due IS NOT NULL ORDER BY rated, rowid")}


def interact(root, lesson, version, body):
    kind = body.get("kind")
    if kind not in ("visit","listen","meaning","practice","chunk","skip","recording_context","source_listen","contextual","real_world","comprehended","meaning_help"):
        raise HTTPException(422,"Choose a supported learning action.")
    try:
        key=str(UUID(body.get("id")))
    except (ValueError,TypeError,AttributeError):
        raise HTTPException(422,"Invalid event ID.")
    with closing(sqlite3.connect(root/"review.sqlite3")) as conn, conn:
        conn.execute("INSERT OR IGNORE INTO interaction VALUES(?,?,?,?,?)",(key,lesson,version,kind,clock().isoformat()))
        signals={"comprehended":{"comprehension":"understood"},"meaning_help":{"comprehension":"unclear"},"chunk":{"pronunciation_assistance":"listened_to_chunk"},"real_world":{"real_world_use":"self_reported"},"contextual":{"contextual_expression":"practised"}}
        observations(conn,key,lesson,version,signals.get(kind,{}),clock().isoformat())
        if conn.execute("SELECT lesson,version,kind FROM interaction WHERE id=?",(key,)).fetchone() != (lesson,version,kind):
            raise HTTPException(409,"This event belongs to a different action.")
    return {"saved":True}


def set_bookmark(root,lesson,version,enabled):
    if type(enabled) is not bool:
        raise HTTPException(422,"Choose a bookmark state.")
    with closing(sqlite3.connect(root/"review.sqlite3")) as conn, conn:
        if enabled:
            conn.execute("INSERT OR REPLACE INTO bookmark VALUES(?,?)",(lesson,version))
        else:
            conn.execute("DELETE FROM bookmark WHERE lesson=?",(lesson,))
    return {"bookmarked":enabled}


def progress(root, visible):
    items = {(r["id"],r.get("version","catalog-1")): {"lesson":r["id"],"title":r["title"],
             "audio":bool(r.get("audio",{}).get("full",{}).get("available")), "counts":{},
             "outcomes":{}, "skills":{}, "last":None,"rating":None,"due":None,"bookmarked":False} for r in visible}
    with closing(sqlite3.connect(root/"review.sqlite3")) as conn:
        for lesson,version,kind,count,last in conn.execute(
                "SELECT lesson,version,kind,count(*),max(at) FROM interaction GROUP BY lesson,version,kind"):
            if item:=items.get((lesson,version)):
                item["counts"][kind]=count
                item["last"]=max(item["last"] or "",last)
        for lesson,version,rating,rated,due in conn.execute(
                "SELECT lesson,version,rating,rated,due FROM review WHERE rating IS NOT NULL ORDER BY rated,rowid"):
            if item:=items.get((lesson,version)):
                item.update(rating=rating,rated_at=rated,due=due,last=max(item["last"] or "",rated))
                item["outcomes"][rating]=item["outcomes"].get(rating,0)+1
        for lesson,version,skill,value in conn.execute("SELECT lesson,version,skill,value FROM skill_observation ORDER BY at,rowid"):
            if (lesson,version) in items:
                items[lesson,version]["skills"][skill]=value
        for lesson,version,outcome,at in conn.execute("SELECT lesson,version,outcome,at FROM spoken_assessment ORDER BY at,rowid"):
            if item:=items.get((lesson,version)):
                item["spoken_assessment"]=outcome
                item["assessment_current"]=at>=(item.get("rated_at") or "")
                item["last"]=max(item["last"] or "",at)
        for key in conn.execute("SELECT lesson,version FROM bookmark"):
            if key in items:
                items[key]["bookmarked"]=True
    return sorted((v for v in items.values() if v["last"] or v["bookmarked"]),
                  key=lambda i:i["last"] or "",reverse=True)
