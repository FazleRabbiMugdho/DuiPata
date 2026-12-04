"""'5m' / '1h' / '3d' -> seconds. One parser, used by the ladder, the R8 evaluator and the exports."""

from __future__ import annotations

_UNIT = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_duration(text: str) -> int:
    text = text.strip()
    if len(text) < 2 or text[-1] not in _UNIT or not text[:-1].isdigit():
        raise ValueError(f"bad duration '{text}' (use 30s, 5m, 1h, 3d)")
    return int(text[:-1]) * _UNIT[text[-1]]
