"""SQLite schema and seed loading.

The default profile needs no ML: seed/ is precomputed offline (see
tools/README.md) and loaded here on startup. Seeding is idempotent per
recording slug so corrections made through the API are never overwritten
by a restart.
"""

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
SEED_DIR = BASE_DIR / "seed" / "recordings"
DATA_DIR = Path(os.environ.get("MAATU_DATA_DIR", BASE_DIR / "data"))
DB_PATH = DATA_DIR / "maatu.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS family (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS speaker (
    id INTEGER PRIMARY KEY,
    family_id INTEGER REFERENCES family(id),
    name TEXT NOT NULL,
    relation TEXT,
    language TEXT,
    dialect_note TEXT
);

CREATE TABLE IF NOT EXISTS consent (
    id INTEGER PRIMARY KEY,
    speaker_id INTEGER NOT NULL REFERENCES speaker(id),
    date TEXT NOT NULL,
    scope TEXT NOT NULL CHECK (scope IN ('private', 'public')),
    audio_path TEXT,
    withdrawn_at TEXT
);

CREATE TABLE IF NOT EXISTS recording (
    id INTEGER PRIMARY KEY,
    slug TEXT UNIQUE NOT NULL,
    speaker_id INTEGER NOT NULL REFERENCES speaker(id),
    consent_id INTEGER REFERENCES consent(id),
    title TEXT NOT NULL,
    audio_path TEXT NOT NULL,
    duration_s REAL,
    language TEXT,
    created_at TEXT NOT NULL,
    is_placeholder INTEGER NOT NULL DEFAULT 0,
    placeholder_note TEXT
);

CREATE TABLE IF NOT EXISTS word (
    id INTEGER PRIMARY KEY,
    recording_id INTEGER NOT NULL REFERENCES recording(id),
    idx INTEGER NOT NULL,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL,
    text_draft TEXT,
    text_corrected TEXT,
    roman TEXT
);

CREATE TABLE IF NOT EXISTS attempt (
    id INTEGER PRIMARY KEY,
    recording_id INTEGER NOT NULL REFERENCES recording(id),
    kind TEXT NOT NULL CHECK (kind IN ('echo', 'chain', 'word')),
    unit_ref TEXT NOT NULL,
    audio_path TEXT,
    result_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS glossary (
    id INTEGER PRIMARY KEY,
    word_text TEXT NOT NULL,
    recording_id INTEGER REFERENCES recording(id),
    meaning_text TEXT,
    meaning_audio_path TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS deletion_log (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    ref_id TEXT NOT NULL,
    at TEXT NOT NULL
);
"""


def get_connection() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _migrate_glossary_meaning_text(conn: sqlite3.Connection) -> None:
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(glossary)").fetchall()}
    if cols and "meaning_text" not in cols:
        conn.execute("ALTER TABLE glossary ADD COLUMN meaning_text TEXT")
        conn.commit()


def _migrate_attempt_kind_word(conn: sqlite3.Connection) -> None:
    # SQLite can't ALTER a CHECK constraint in place, so a table created
    # before 'word' was added to the allowed kinds needs a recreate-and-copy.
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='attempt'"
    ).fetchone()
    if not row or "'word'" in row["sql"]:
        return
    conn.execute("ALTER TABLE attempt RENAME TO attempt_old")
    conn.execute(
        """
        CREATE TABLE attempt (
            id INTEGER PRIMARY KEY,
            recording_id INTEGER NOT NULL REFERENCES recording(id),
            kind TEXT NOT NULL CHECK (kind IN ('echo', 'chain', 'word')),
            unit_ref TEXT NOT NULL,
            audio_path TEXT,
            result_json TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute("INSERT INTO attempt SELECT * FROM attempt_old")
    conn.execute("DROP TABLE attempt_old")
    conn.commit()


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()
    _migrate_glossary_meaning_text(conn)
    _migrate_attempt_kind_word(conn)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_seed_data(conn: sqlite3.Connection) -> None:
    """Load every seed/recordings/<slug>/ directory not already in the DB.

    Each directory needs meta.json, audio.<ext>, and words.json. See
    seed/README.md for the exact shape.
    """
    if not SEED_DIR.exists():
        return

    for recording_dir in sorted(SEED_DIR.iterdir()):
        if not recording_dir.is_dir():
            continue
        meta_path = recording_dir / "meta.json"
        words_path = recording_dir / "words.json"
        if not meta_path.exists() or not words_path.exists():
            continue

        slug = recording_dir.name
        existing = conn.execute(
            "SELECT id FROM recording WHERE slug = ?", (slug,)
        ).fetchone()
        if existing:
            continue  # already seeded; never overwrite (preserves corrections)

        # A deleted recording must stay deleted across restarts, even though
        # its seed/ source files are still on disk (SPEC F7). deletion_log's
        # ref_id holds the slug (text) for kind='recording' entries.
        deleted = conn.execute(
            "SELECT 1 FROM deletion_log WHERE kind = 'recording' AND ref_id = ?",
            (slug,),
        ).fetchone()
        if deleted:
            continue

        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        words = json.loads(words_path.read_text(encoding="utf-8"))

        family_row = conn.execute(
            "SELECT id FROM family WHERE name = ?", (meta["family_name"],)
        ).fetchone()
        if family_row:
            family_id = family_row["id"]
        else:
            family_id = conn.execute(
                "INSERT INTO family (name) VALUES (?)", (meta["family_name"],)
            ).lastrowid

        speaker_id = conn.execute(
            "INSERT INTO speaker (family_id, name, relation, language, dialect_note) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                family_id,
                meta["speaker_name"],
                meta.get("relation"),
                meta.get("language", "kn"),
                meta.get("dialect_note"),
            ),
        ).lastrowid

        consent_id = None
        consent_meta = meta.get("consent")
        if consent_meta:
            consent_id = conn.execute(
                "INSERT INTO consent (speaker_id, date, scope, audio_path, withdrawn_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    speaker_id,
                    consent_meta["date"],
                    consent_meta["scope"],
                    consent_meta.get("audio_path"),
                    None,
                ),
            ).lastrowid

        recording_id = conn.execute(
            "INSERT INTO recording "
            "(slug, speaker_id, consent_id, title, audio_path, duration_s, language, "
            " created_at, is_placeholder, placeholder_note) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                slug,
                speaker_id,
                consent_id,
                meta["title"],
                str(recording_dir / meta["audio_file"]),
                meta.get("duration_s"),
                meta.get("language", "kn"),
                _now(),
                1 if meta.get("is_placeholder") else 0,
                meta.get("placeholder_note"),
            ),
        ).lastrowid

        for w in words:
            conn.execute(
                "INSERT INTO word "
                "(recording_id, idx, start_ms, end_ms, text_draft, text_corrected, roman) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    recording_id,
                    w["idx"],
                    w["start_ms"],
                    w["end_ms"],
                    w.get("text_draft"),
                    w.get("text_corrected"),
                    w.get("roman"),
                ),
            )

        conn.commit()
