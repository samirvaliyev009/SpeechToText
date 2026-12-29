"""Editing the transcript as one text while every segment keeps its timestamp."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

_TOKEN = re.compile(r"\s+|[^\s]+")
_MAX_DIFF_WORK = 4_000_000


def join(pieces: list[tuple[str, str]]) -> str:
    return "".join(text + tail for text, tail in pieces)


def split(pieces: list[tuple[str, str]], new: str) -> list[tuple[str, str]]:
    """Distribute the edited text ``new`` over the segments of the old text.

    ``pieces`` holds (text, following white space) of every segment. Joining the
    result gives ``new`` again, apart from white space at the very beginning.
    """
    if not pieces:
        return []
    old = join(pieces)
    limit = min(len(old), len(new))
    prefix = 0
    while prefix < limit and old[prefix] == new[prefix]:
        prefix += 1
    suffix = 0
    while suffix < limit - prefix and old[-1 - suffix] == new[-1 - suffix]:
        suffix += 1
    middle = _Mapper(old[prefix : len(old) - suffix], new[prefix : len(new) - suffix])

    cuts = [0]
    offset = 0
    for text, tail in pieces[:-1]:
        offset += len(text) + len(tail)
        if offset <= prefix:
            position = offset
        elif offset >= len(old) - suffix:
            position = offset + len(new) - len(old)
        else:
            position = prefix + middle.map(offset - prefix)
        cuts.append(max(position, cuts[-1]))
    cuts.append(len(new))

    result: list[tuple[str, str]] = []
    for start, end in zip(cuts, cuts[1:]):
        raw = new[start:end]
        text = raw.strip()
        if not text:
            lead, tail = raw, ""
        else:
            lead = raw[: len(raw) - len(raw.lstrip())]
            tail = raw[len(raw.rstrip()) :]
        if lead and result:
            result[-1] = (result[-1][0], result[-1][1] + lead)
        result.append((text, tail))
    return result


class _Mapper:
    """Maps a position in the old passage to the matching position in the new one."""

    def __init__(self, old: str, new: str):
        self.new = new
        a = _TOKEN.findall(old)
        b = _TOKEN.findall(new)
        self.blocks: list[tuple[int, int, int, int, bool]] = []
        if len(a) * len(b) > _MAX_DIFF_WORK:
            self.blocks = [(0, len(old), 0, len(new), False)]
            return
        at, bt = _offsets(a), _offsets(b)
        for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            self.blocks.append((at[i1], at[i2], bt[j1], bt[j2], tag == "equal"))

    def map(self, position: int) -> int:
        for i1, i2, j1, j2, equal in self.blocks:
            if i1 <= position < i2:
                if equal:
                    return j1 + position - i1
                # Inside a rewritten passage: keep the proportion, but never cut a word in two.
                target = j1 + round((position - i1) / (i2 - i1) * (j2 - j1))
                while j1 < target < j2 and not self.new[target - 1].isspace():
                    target += 1
                return target
        return len(self.new)


def _offsets(tokens: list[str]) -> list[int]:
    out = [0]
    for token in tokens:
        out.append(out[-1] + len(token))
    return out
