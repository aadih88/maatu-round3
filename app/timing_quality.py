"""Objective, listening-free filter for word-timing data.

A handful of words in ASR-derived timing data can get absurd durations
(seconds long) when the model's word-level timestamp estimation fails --
no single spoken word plausibly takes several seconds. Any drill unit
(echo phrase, chain pair) built from such a word will have audio that
doesn't match its displayed text, since the cut window inherits the bogus
duration. This is detectable directly from the numbers, without needing
to listen to the clip.
"""

MAX_PLAUSIBLE_WORD_MS = 2500


def is_reliable(word: dict) -> bool:
    return (word["end_ms"] - word["start_ms"]) <= MAX_PLAUSIBLE_WORD_MS
