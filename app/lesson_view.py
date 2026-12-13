from app import chain, lessons, listen_mode


def _lesson_unit(lesson_id: str, key: str, unit: dict) -> dict:
    words = unit.get("words", [])
    chain_input = lessons.chain_words(words)
    pairs = chain.build_chain_pairs(chain_input)
    phrase_view = [{"phrase_idx": 0, "word_ids": [w["id"] for w in chain_input]}]
    return {
        "key": key,
        "kannada": unit["kannada"],
        "roman": unit["roman"],
        "meaning_en": unit.get("meaning_en"),
        "meaning_hi": unit.get("meaning_hi"),
        "words": words,
        "audio": unit["audio"],
        "chain_pairs": pairs,
        "listen_mode": listen_mode.group_pairs_by_phrase(phrase_view, pairs),
    }


def lesson_detail(lesson: dict) -> dict:
    units = []
    if lesson["type"] == "phrase":
        units.append(_lesson_unit(lesson["id"], "main", lesson))
        if lesson.get("sentence"):
            units.append(_lesson_unit(lesson["id"], "sentence", lesson["sentence"]))
    return {
        "id": lesson["id"],
        "order": lesson["order"],
        "speaker": lesson["speaker"],
        "speaker_info": lesson.get("speaker_info", {}),
        "type": lesson["type"],
        "category": lesson["category"],
        "title": lesson["title"],
        "description": lesson["description"],
        "units": units,
        "audio": lesson.get("audio", {}),
        "segments": lesson.get("segments", []),
    }


def lesson_cards(items):
    return [
        {
            "id": lsn["id"],
            "order": lsn["order"],
            "speaker": lsn["speaker"],
            "type": lsn["type"],
            "category": lsn["category"],
            "title": lsn["title"],
            "description": lsn["description"],
            "kannada": lsn.get("kannada"),
            "roman": lsn.get("roman"),
            "has_audio": any(a["available"] for a in lsn.get("audio", {}).values()),
        }
        for lsn in items
    ]


