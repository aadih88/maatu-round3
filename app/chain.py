"""F6: overlapping word-pair ("chain") drill. Pairs are w1w2, w2w3, ...
w(n-1)wn, cut from the elder's own audio with padding -- no synthesised
voice (SPEC rule 5 / F6).

A pair where either word has an implausible duration is skipped (see
timing_quality.py) -- the cut window would inherit that bogus duration,
so its audio wouldn't match the two displayed words anyway.
"""

from app.timing_quality import is_reliable

PAD_MS = 80


def _text(w: dict) -> str:
    return w.get("text_corrected") or w.get("text_draft") or ""


def build_chain_pairs(words: list[dict], pad_ms: int = PAD_MS) -> list[dict]:
    if len(words) < 2:
        return []
    pairs = []
    for i in range(len(words) - 1):
        w1, w2 = words[i], words[i + 1]
        if not (is_reliable(w1) and is_reliable(w2)):
            continue
        pairs.append(
            {
                "pair_idx": len(pairs),
                "start_ms": max(0, w1["start_ms"] - pad_ms),
                "end_ms": w2["end_ms"] + pad_ms,
                "text": f"{_text(w1)} {_text(w2)}",
                "word_ids": [w1["id"], w2["id"]],
            }
        )
    return pairs
