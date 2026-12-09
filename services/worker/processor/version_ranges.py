"""Evaluate numeric hard Maven ranges from Forge dependency metadata."""
import re

_NUMERIC = re.compile(r"[0-9]{1,9}(?:\.[0-9]{1,9})*")
_INTERVAL = re.compile(r"(\[|\()([^\[\]()]*)(\]|\))")


def _version(value: str) -> tuple[int, ...] | None:
    if not _NUMERIC.fullmatch(value):
        return None
    parts = value.split(".")
    while len(parts) > 1 and int(parts[-1]) == 0:
        parts.pop()
    return tuple(int(part) for part in parts)


def includes_version(declaration: str, version: str) -> bool | None:
    """Return None for unsupported syntax, qualifiers, or soft recommendations."""
    target = _version(version)
    if target is None:
        return None

    remaining = declaration.strip()
    matches = False
    while remaining:
        interval = _INTERVAL.match(remaining)
        if interval is None:
            return None
        opening, content, closing = interval.groups()
        lower_text, comma, upper_text = (part.strip() for part in content.partition(","))
        lower = _version(lower_text) if lower_text else None
        upper = _version(upper_text) if upper_text else None
        if (lower_text and lower is None) or (upper_text and upper is None):
            return None
        if not comma:
            if opening != "[" or closing != "]" or lower is None:
                return None
            matches |= target == lower
        else:
            if (lower is None and opening != "(") or (upper is None and closing != ")"):
                return None
            if lower is not None and upper is not None and (
                lower > upper or (lower == upper and (opening, closing) != ("[", "]"))
            ):
                return None
            above_lower = lower is None or target > lower or (target == lower and opening == "[")
            below_upper = upper is None or target < upper or (target == upper and closing == "]")
            matches |= above_lower and below_upper
        remaining = remaining[interval.end():].strip()
        if not remaining:
            return matches
        if not remaining.startswith(","):
            return None
        remaining = remaining[1:].strip()

    return None
