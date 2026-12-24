"""Add a catalogue word next to a shopper's word, using the list in synonyms.txt."""
import re
from functools import lru_cache
from pathlib import Path

FILE = Path(__file__).with_name("synonyms.txt")
# "couch cover" and "bedside table lamp" are not couches or tables, so leave them alone.
NOT_BEFORE = r"(?![\s-]+(?:slip)?(?:covers?|cushions?|pillows?|legs?|lamps?|tables?|beds?|pads?|throws?|parts?|hardware|knobs?|pulls?|rods?|liners?)\b)"


def parse(text: str) -> dict[str, str]:
    pairs = {}
    for n, line in enumerate(text.splitlines(), 1):
        line = line.split("#")[0].strip().lower()
        if not line:
            continue
        phrase, _, word = (" ".join(part.split()) for part in line.partition("="))
        if not phrase or not word:
            raise ValueError(f"synonyms line {n}: expected 'phrase = word', got '{line}'")
        pairs[phrase] = word
    return pairs


@lru_cache(maxsize=1)
def load_synonyms() -> dict[str, str]:
    return parse(FILE.read_text(encoding="utf-8"))


def expand(query: str, pairs: dict[str, str] | None = None) -> tuple[str, list[str]]:
    """(expanded query, words added). Longest phrase wins; each word is added once."""
    pairs = load_synonyms() if pairs is None else pairs
    if not pairs:
        return query, []
    longest_first = sorted(pairs, key=len, reverse=True)
    phrases = "|".join(re.escape(p).replace(r"\ ", r"\s+") for p in longest_first)
    added = []

    def add(match):
        found = " ".join(match[1].lower().split())
        word = pairs[found]
        if word in added or re.search(rf"\b{re.escape(word)}(?:e?s)?\b", query, re.I):
            return match[0]
        added.append(word)
        return f"{match[0]} or {word}"

    return re.sub(rf"\b({phrases})(?:e?s)?\b{NOT_BEFORE}", add, query, flags=re.I), added
