"""Clean model output for the chat bubble.

The widget renders a small Markdown subset: **bold**, "- " and "1. " lists and simple
"|" tables. Underscore bold (``__x__``) is not part of it, so its markers are removed here,
also when a pair is split across two streamed chunks. Database ids the model copied from a tool
result are removed the same way: they mean nothing to the user.
"""

import re

# A website record id (cuid: "c" then 24 letters or digits), with the brackets around it.
_ID = re.compile(r"\[gift idea image:[^\]\n]*\]?|[(\[`]*\bc(?=[a-z]*\d)[a-z0-9]{24}\b[)\]`]*")
# The end of a chunk that may be the start of one, or of the "[gift idea image: id]" line the
# website adds to the history and the model sometimes copies.
_ID_START = re.compile(r"\[[^\]\n]{0,60}$|[(\[`]*(?:(?<![A-Za-z0-9])c[a-z0-9]{0,24}[)\]`]*)?$")


class PlainTextFilter:
    def __init__(self) -> None:
        self._pending = ""

    def feed(self, text: str) -> str:
        combined = self._pending + text
        self._pending = ""
        combined = combined.replace("__", "")
        # A trailing "_" may be the first half of "__" in the next chunk.
        if combined.endswith("_"):
            cut = len(combined) - 1
        else:
            start = _ID_START.search(combined)
            cut = start.start() if start else len(combined)
        self._pending = combined[cut:]
        return _ID.sub("", combined[:cut])

    def flush(self) -> str:
        rest, self._pending = _ID.sub("", self._pending), ""
        return rest


class RepetitionGuard:
    """Detects a degenerate loop: the same word repeated many times in a row.

    Models sometimes get stuck ("... ينجم ينجم ينجم ...") until the token limit. Once tripped,
    the worker stops reading the model and ends the answer normally.
    """

    def __init__(self, max_repeats: int = 5) -> None:
        self.max_repeats = max_repeats
        self._last = ""
        self._count = 0
        self._partial = ""

    def feed(self, text: str) -> bool:
        words = (self._partial + text).split()
        # The last piece may continue in the next chunk unless the text ends with a space.
        self._partial = "" if not text or text[-1].isspace() or not words else words.pop()
        for word in words:
            if word == self._last:
                self._count += 1
            else:
                self._last, self._count = word, 1
            if self._count >= self.max_repeats:
                return True
        return False
