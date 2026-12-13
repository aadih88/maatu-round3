"""Text-only lesson content (content/lessons.json) + real audio resolved at
request time from AUDIO_DIR. No database: the lesson text, Roman spelling,
meanings and (where known) word timings all live in the committed JSON file;
only the audio bytes are private and local (CLAUDE.md rule 13).
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
LESSONS_PATH = BASE_DIR / "content" / "lessons.json"

CONTENT_TYPES = {
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
}

MISSING_AUDIO_MESSAGE = "Recording not included in the public repo"


def audio_dir() -> Path:
    return Path(os.environ.get("AUDIO_DIR", str(BASE_DIR / "seed_raw")))


def _hidden_stems_path() -> Path:
    # AUDIO_DIR is mounted read-only at run time (CLAUDE.md rule 13) -- the
    # app can never write there, so "deleting" a dropped recording's lesson
    # can only ever mean hiding it from the library, tracked in the app's
    # own writable data dir, never touching the learner's file itself.
    from app import db

    return db.DATA_DIR / "hidden_own_recordings.json"


def _hidden_stems() -> set[str]:
    path = _hidden_stems_path()
    if not path.is_file():
        return set()
    import json

    return set(json.loads(path.read_text(encoding="utf-8")))


def hide_own_recording(stem: str) -> None:
    import json

    path = _hidden_stems_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    stems = _hidden_stems() | {stem}
    path.write_text(json.dumps(sorted(stems)), encoding="utf-8")


def content_type_for(filename: str) -> str:
    return CONTENT_TYPES.get(Path(filename).suffix.lower(), "application/octet-stream")


def resolve_audio(filename: str | None) -> Path | None:
    """Returns the real path if filename is set and the file exists in
    AUDIO_DIR, else None (caller shows MISSING_AUDIO_MESSAGE instead)."""
    if not filename:
        return None
    path = audio_dir() / filename
    root = audio_dir().resolve()
    resolved = path.resolve()
    return resolved if resolved.is_relative_to(root) and resolved.is_file() else None


def audio_field(filename: str | None) -> dict:
    return {"filename": filename, "available": resolve_audio(filename) is not None}


def load_raw() -> dict:
    import json

    return json.loads(LESSONS_PATH.read_text(encoding="utf-8"))


def _annotate_audio(obj: dict) -> dict:
    """Recursively replaces every 'audio' dict's plain filenames with
    {filename, available} status, without mutating the loaded JSON file."""
    out = dict(obj)
    if "audio" in out and isinstance(out["audio"], dict):
        out["audio"] = {k: audio_field(v) for k, v in out["audio"].items()}
    if "sentence" in out and isinstance(out["sentence"], dict):
        out["sentence"] = _annotate_audio(out["sentence"])
    return out


def load_segments_file(stem: str) -> list[dict] | None:
    """tools/auto_segment.py writes AUDIO_DIR/segments/<stem>.json. Used as
    a lesson's segments when content/lessons.json's own `segments` is
    empty, and as the whole basis for a "dropped your own recording"
    lesson that isn't in content/lessons.json at all. Never carries a
    gist -- auto_segment.py only ever writes timing."""
    path = audio_dir() / "segments" / f"{stem}.json"
    if not path.is_file():
        return None
    import json

    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        {"idx": s["idx"], "start_ms": s["start_ms"], "end_ms": s["end_ms"], "gist": None, "roman": None}
        for s in data.get("segments", [])
    ]


def _known_stems(data: dict) -> set[str]:
    stems = set()
    for lesson in data["lessons"]:
        for field in lesson.get("audio", {}).values():
            stems.add(Path(field).stem)
    return stems


def _dropped_lessons(data: dict) -> list[dict]:
    """Synthesizes a minimal long_form lesson for every AUDIO_DIR/segments/*.json
    file that isn't already one of content/lessons.json's own lessons --
    the "drop an audio file, run auto_segment.py, the lesson appears" path
    (README, "Try it with your own voice"). No speaker/consent metadata
    exists for an arbitrary dropped file, so these are shown as the
    learner's own test recordings, not a family lesson."""
    seg_dir = audio_dir() / "segments"
    if not seg_dir.is_dir():
        return []
    known = _known_stems(data)
    hidden = _hidden_stems()
    result = []
    for path in sorted(seg_dir.glob("*.json")):
        stem = path.stem
        if stem in known or stem in hidden:
            continue
        import json

        raw = json.loads(path.read_text(encoding="utf-8"))
        source = raw.get("source", stem)
        result.append({
            "id": f"own_{stem}",
            "order": 9000,
            "speaker": "you",
            "type": "long_form",
            "category": "Try it yourself",
            "title": f"Your recording: {stem}",
            "description": "Dropped into AUDIO_DIR and auto-segmented -- not a family lesson, just trying the tool on your own voice.",
            "audio": {"full": source},
            "segments": load_segments_file(stem) or [],
        })
    return result


def list_lessons() -> list[dict]:
    data = load_raw()
    lessons = list(data["lessons"]) + _dropped_lessons(data)
    return [
        {**_annotate_audio(lesson)}
        for lesson in sorted(lessons, key=lambda l: l["order"])
    ]


def get_lesson(lesson_id: str) -> dict | None:
    data = load_raw()
    speakers = data["speakers"]
    for lesson in data["lessons"]:
        if lesson["id"] == lesson_id:
            annotated = _annotate_audio(lesson)
            annotated["speaker_info"] = speakers.get(lesson["speaker"], {})
            if annotated["type"] == "long_form" and not annotated.get("segments"):
                stem = Path(lesson.get("audio", {}).get("full", "")).stem
                annotated["segments"] = load_segments_file(stem) or []
            return annotated
    for lesson in _dropped_lessons(data):
        if lesson["id"] == lesson_id:
            annotated = _annotate_audio(lesson)
            annotated["speaker_info"] = {"name": "You", "consent_scope": None, "consent_audio": None}
            return annotated
    return None


def chain_words(words: list[dict]) -> list[dict]:
    """Adapts a lesson's {idx, kannada, roman, start_ms, end_ms} word list
    into the shape app.chain/app.listen_mode/app.timing_quality expect."""
    return [
        {
            "id": w["idx"],
            "start_ms": w["start_ms"],
            "end_ms": w["end_ms"],
            "text_corrected": w["kannada"],
            "text_draft": w["kannada"],
        }
        for w in words
    ]
