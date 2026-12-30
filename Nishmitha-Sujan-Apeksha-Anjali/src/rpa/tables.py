"""Finds table rows that the PDF parser damaged, so that a number in them cannot be matched to its label.

Two kinds: rows run together, where one cell holds the numbers of several rows ("93.4% 94.4% 94.8%"), and rows whose
group label is blank because it was printed once for several rows. A quote from either would pass a word-for-word
check and could still say the wrong thing.
"""

import re

_NUMBER = re.compile(r"[-+−]?\$?\d[\d,]*(?:\.\d+)?[%kKMBs×x]?")
_ASIDE = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|±\s*[\d.]+%?|[*†‡↑↓]")


def _words(cell: str) -> list[str]:
    text = _ASIDE.sub(" ", cell)
    return re.sub(r"(?<=\d), (?=\d{3}\b)", ",", text).split()  # "1, 000" is one number typeset with a space


def is_merged(cell: str) -> bool:
    words = _words(cell)
    return len(words) > 1 and all(_NUMBER.fullmatch(w) for w in words)


def _is_number(cell: str) -> bool:
    words = _words(cell)
    return len(words) == 1 and bool(_NUMBER.fullmatch(words[0]))


def split(text: str) -> tuple[str, bool]:
    """The part of a table that can be trusted, and whether anything had to be left out."""
    kept = []
    lines = text.split("\n")
    header = next((i - 1 for i, line in enumerate(lines) if line.startswith("| ---")), -1)
    for i, line in enumerate(lines):
        cells = re.split(r"(?<!\\)\|", line)[1:-1] if line.startswith("|") else []
        unlabelled = i != header and bool(cells) and not cells[0].strip() and any(map(_is_number, cells[1:]))
        if not unlabelled and not any(map(is_merged, cells)):
            kept.append(line)
    return "\n".join(kept), len(kept) < len(lines)
