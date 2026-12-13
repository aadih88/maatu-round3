"""Candidate source-relative cuts. Only a curator can enable one for playback."""
import unicodedata


def tokens(text):
    cleaned = "".join(ch if unicodedata.category(ch)[0] in "LMN" else " "
                      for ch in unicodedata.normalize("NFC", text).casefold())
    return cleaned.split()


def occurrences(sequence, target):
    return [i for i in range(len(sequence) - len(target) + 1)
            if sequence[i:i + len(target)] == target]


def evidence(parent, unit, start, end, digest, method):
    a, b = parent["span"]
    if unit["kind"] == "bridge" or not a <= start < end <= b or end - start < 100:
        return None
    if (start, end) == (a, b) and tokens(unit["target"]) != tokens(parent["transcript"]):
        return None
    return {"span": [start, end], "parent_span": [a, b], "transcript": parent["transcript"],
            "source_sha256": digest, "method": method}


def proposals(parent, words, digest):
    """Match complete tokens uniquely on both sides; never estimate missing boundaries."""
    result = {}
    transcript = tokens(parent["transcript"])
    heard = [tokens(w["text"]) for w in words]
    # A timestamp may describe multiple tokens. It cannot isolate one of them.
    stream = [token for group in heard for token in group]
    starts, ends, offset = {}, {}, 0
    for i, group in enumerate(heard):
        if group:
            starts[offset] = i
            offset += len(group)
            ends[offset] = i
    for unit in parent["learning_units"]:
        target = tokens(unit["source"])
        hits = occurrences(stream, target)
        if not target or len(hits) != 1 or len(occurrences(transcript, target)) != 1:
            continue
        first = starts.get(hits[0])
        last = ends.get(hits[0] + len(target))
        if first is None or last is None:
            continue
        match = words[first:last + 1]
        if any(not 0.5 <= w["p"] <= 1 or w["end"] <= w["start"] for w in match):
            continue
        if any(not 0 <= right["start"] - left["end"] <= 350 for left,right in zip(match,match[1:])):
            continue
        cut = evidence(parent, unit, match[0]["start"], match[-1]["end"], digest, "Whisper word timestamps")
        if cut:
            result[unit["id"]] = cut
    return result


def current(state, parent, unit):
    cut = state.get("unit_cuts", {}).get(parent["key"], {}).get(unit["id"])
    if cut and (cut["parent_span"] == parent["span"] and cut["transcript"] == parent["transcript"]
                and cut["source_sha256"] == state["assets"]["expression"]["source_sha256"]):
        return cut
