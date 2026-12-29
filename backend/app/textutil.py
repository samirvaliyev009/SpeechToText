"""Azerbaijani-aware text helpers (case, search and alphabetical order)."""

from __future__ import annotations

import re

# str.lower() maps "I" to "i" and "İ" to "i" + a combining dot. Both are wrong in Azerbaijani.
_LOWER = str.maketrans({"I": "ı", "İ": "i"})

# Search ignores diacritics, so "Baki" also finds "Bakı". The mapping keeps the length unchanged.
_FOLD = str.maketrans("əıöüğçşâîû", "eiougcsaiu")

_ALPHABET = "abcçdeəfgğhxıijkqlmnoöprsştuüvwyz"
_ORDER = {ch: f"{i + 40:02d}" for i, ch in enumerate(_ALPHABET)}


def az_lower(text: str) -> str:
    return text.translate(_LOWER).lower()


def fold(text: str) -> str:
    """Normalised form that is stored for searching."""
    return az_lower(text).translate(_FOLD)


def sort_key(text: str) -> str:
    """ASCII key that sorts in Azerbaijani alphabetical order in any database."""
    out: list[str] = []
    for ch in az_lower(text):
        if ch in _ORDER:
            out.append(_ORDER[ch])
        elif ch.isdigit():
            out.append(f"2{ch}")
        elif ch.isspace() or ch in "-_.,()":
            out.append("10")
        else:
            out.append(f"9{ord(ch):05d}")
    return "".join(out)[:500]


def escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


_WORD = re.compile(r"[^\W_]+(?:[-'’][^\W_]+)*", re.UNICODE)


def count_words(text: str) -> int:
    return len(_WORD.findall(text))
