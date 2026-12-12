from __future__ import annotations

import re
from math import isfinite

from .errors import SpecError

_DURATION_RE = re.compile(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(s|ms|us|µs|ns)?\s*$", re.I)
_DURATION_EXPONENT = {"s": 0, "ms": -3, "us": -6, "μs": -6, "ns": -9}


def duration_seconds(value: object, *, field: str) -> float:
    if isinstance(value, bool):
        raise SpecError(f"{field} must be a duration")
    if isinstance(value, (int, float)):
        try:
            result = float(value)
        except OverflowError as exc:
            raise SpecError(f"{field} must be finite") from exc
    elif isinstance(value, str):
        match = _DURATION_RE.match(value)
        if not match:
            raise SpecError(f"{field} has invalid duration {value!r}")
        number, unit = match.groups()
        # Convert once so 100us and 0.0001s have the same float at a limit.
        exponent = _DURATION_EXPONENT[(unit or "s").casefold()]
        result = float(f"{number}e{exponent}")
    else:
        raise SpecError(f"{field} must be a duration")
    if not isfinite(result):
        raise SpecError(f"{field} must be finite")
    if result < 0:
        raise SpecError(f"{field} must be >= 0")
    return result


def finite_float(value: object, *, field: str) -> float:
    if isinstance(value, bool):
        raise SpecError(f"{field} must be numeric")
    try:
        result = float(value)
    except OverflowError as exc:
        raise SpecError(f"{field} must be finite") from exc
    except (TypeError, ValueError) as exc:
        raise SpecError(f"{field} must be numeric") from exc
    if not isfinite(result):
        raise SpecError(f"{field} must be finite")
    return result


def format_seconds(seconds: float) -> str:
    absolute = abs(seconds)
    if absolute >= 1:
        return f"{seconds:.6g} s"
    if absolute >= 1e-3:
        return f"{seconds * 1e3:.6g} ms"
    if absolute >= 1e-6:
        return f"{seconds * 1e6:.6g} us"
    return f"{seconds * 1e9:.6g} ns"
