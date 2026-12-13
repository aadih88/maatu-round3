"""Listen Mode (hands-free): groups each phrase with the chain pairs that
fall entirely inside it, so the frontend can sequence phrase -> (pair,
pair, ...) -> phrase-replay without re-deriving that grouping itself.

A pair that spans a phrase boundary (both words exist, but in different
phrases -- this happens for real, e.g. the last word of one phrase and
the first word of the next) is excluded from both: it doesn't belong to
either phrase's drill sequence.
"""


def group_pairs_by_phrase(phrases: list[dict], pairs: list[dict]) -> list[dict]:
    result = []
    for phrase in phrases:
        word_id_set = set(phrase["word_ids"])
        phrase_pairs = [p for p in pairs if set(p["word_ids"]).issubset(word_id_set)]
        result.append({**phrase, "pairs": phrase_pairs})
    return result
