from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass, replace
from math import fsum, isfinite

from .errors import PowerContractError
from .model import Capture, Contract, EventSpec, Finding, RequirementSpec
from .units import duration_seconds, finite_float, format_seconds


@dataclass(frozen=True, order=True)
class _TimePoint:
    # Anchor to the nearest sample, keeping offsets within half an interval.
    # This makes (index, offset) chronological even on an irregular time axis.
    index: int
    offset: float = 0.0

    def elapsed_since(self, other: _TimePoint, times: tuple[float, ...]) -> float:
        terms = (times[self.index], self.offset, -times[other.index], -other.offset)
        try:
            return fsum(terms)
        except OverflowError:
            # A finite interval can have overflowing intermediate sums when
            # opposite-sign sample timestamps approach the float range limit.
            return fsum(value / 2 for value in terms) * 2


@dataclass(frozen=True)
class Evaluation:
    findings: tuple[Finding, ...]
    events: dict[str, float]

    @property
    def passed(self) -> bool:
        return all(f.status == "PASS" for f in self.findings)


def evaluate(contract: Contract, capture: Capture) -> Evaluation:
    events: dict[str, _TimePoint] = {}
    for name, spec in contract.events.items():
        event_time = _find_event(capture, spec)
        if event_time is not None:
            events[name] = event_time

    findings = tuple(
        _attach_requirement_source(
            _evaluate_requirement(req, contract, capture, events),
            req,
        )
        for req in contract.requirements
    )
    return Evaluation(findings, {
        name: capture.time[point.index] + point.offset for name, point in events.items()
    })


def _attach_requirement_source(finding: Finding, req: RequirementSpec) -> Finding:
    source = req.raw.get("source")
    if source is None:
        return finding
    return replace(finding, source=str(source))


def _condition(value: float, spec: EventSpec) -> bool:
    return value >= spec.threshold if spec.direction == "above" else value <= spec.threshold


def _crossing_point(
    times: tuple[float, ...], values: tuple[float, ...], index: int, threshold: float,
) -> _TimePoint:
    v0, v1 = values[index - 1], values[index]
    span = v1 - v0
    if not isfinite(span):
        v0, v1, threshold = v0 / 2, v1 / 2, threshold / 2
        span = v1 - v0
    if abs(threshold - v0) <= abs(threshold - v1):
        anchor = index - 1
        fraction = (threshold - v0) / span
    else:
        anchor = index
        fraction = (threshold - v1) / span
    interval = times[index] - times[index - 1]
    if isfinite(interval):
        offset = fraction * interval
    else:
        offset = (times[index] / 2 - times[index - 1] / 2) * fraction * 2
    return _TimePoint(anchor, offset)


def _find_event(capture: Capture, spec: EventSpec) -> _TimePoint | None:
    values = capture.signals[spec.signal]
    times = capture.time
    for i in range(1, len(times)):
        before = _condition(values[i - 1], spec)
        after = _condition(values[i], spec)
        if before or not after:
            continue
        crossing = _crossing_point(times, values, i, spec.threshold)
        if spec.stable_for == 0:
            return crossing

        if _TimePoint(len(times) - 1).elapsed_since(crossing, times) < spec.stable_for:
            continue
        exit_time = _next_condition_exit(times, values, spec, start_index=i)
        if exit_time is None or exit_time.elapsed_since(crossing, times) >= spec.stable_for:
            return crossing
    return None


def _next_condition_exit(
    times: tuple[float, ...],
    values: tuple[float, ...],
    spec: EventSpec,
    *,
    start_index: int,
) -> _TimePoint | None:
    for i in range(start_index + 1, len(times)):
        before = _condition(values[i - 1], spec)
        after = _condition(values[i], spec)
        if before and not after:
            return _crossing_point(times, values, i, spec.threshold)
    return None


def _evaluate_requirement(req: RequirementSpec, contract: Contract, capture: Capture, events: dict[str, _TimePoint]) -> Finding:
    raw = req.raw
    if req.type == "delay":
        start, end = str(raw["from"]), str(raw["to"])
        if start not in events or end not in events:
            return _missing_event_finding(req.id, [name for name in (start, end) if name not in events])
        measured = events[end].elapsed_since(events[start], capture.time)
        if not isfinite(measured):
            return Finding(req.id, "INDETERMINATE", "timing interval exceeds the numeric range")
        minimum = duration_seconds(raw["min"], field=f"{req.id}.min") if "min" in raw else None
        maximum = duration_seconds(raw["max"], field=f"{req.id}.max") if "max" in raw else None
        uncertainty = duration_seconds(raw.get("uncertainty", 0), field=f"{req.id}.uncertainty")
        status, margin = _classify_interval(measured, uncertainty, minimum, maximum)
        summary = f"{end} - {start} = {format_seconds(measured)}"
        if uncertainty:
            summary += f" ± {format_seconds(uncertainty)}"
        bounds: list[str] = []
        if minimum is not None:
            bounds.append(f">= {format_seconds(minimum)}")
        if maximum is not None:
            bounds.append(f"<= {format_seconds(maximum)}")
        summary += f"; allowed {' and '.join(bounds)}"
        return Finding(
            req.id,
            status,
            summary,
            measured,
            minimum,
            maximum,
            margin,
            "s",
            uncertainty if "uncertainty" in raw else None,
        )

    signal = str(raw["signal"])
    values = capture.signals[signal]
    if req.type in {"max_value", "min_value"}:
        window = _measurement_window(req, capture, events)
        if isinstance(window, Finding):
            return window
        start, end, label = window

        def crossing_voltage(key: str) -> float | None:
            if key not in raw:
                return None
            event = contract.events[str(raw[key])]
            if contract.signals[event.signal].column == contract.signals[signal].column:
                return event.threshold
            return None

        measured_values = _values_in_window(
            capture.time, values, start, end,
            start_voltage=crossing_voltage("from"), end_voltage=crossing_voltage("to"),
        )
        measured = max(measured_values) if req.type == "max_value" else min(measured_values)
        limit = finite_float(raw["value"], field=f"{req.id}.value")
        uncertainty = finite_float(raw.get("uncertainty", 0), field=f"{req.id}.uncertainty")
        uncertainty_text = f" ± {uncertainty:.6g} V" if uncertainty else ""
        if req.type == "max_value":
            status, margin = _classify_interval(measured, uncertainty, None, limit)
            summary = f"max({signal}{label}) = {measured:.6g} V{uncertainty_text}; limit <= {limit:.6g} V"
            return Finding(
                req.id,
                status,
                summary,
                measured,
                None,
                limit,
                margin,
                "V",
                uncertainty if "uncertainty" in raw else None,
            )
        status, margin = _classify_interval(measured, uncertainty, limit, None)
        summary = f"min({signal}{label}) = {measured:.6g} V{uncertainty_text}; limit >= {limit:.6g} V"
        return Finding(
            req.id,
            status,
            summary,
            measured,
            limit,
            None,
            margin,
            "V",
            uncertainty if "uncertainty" in raw else None,
        )

    if req.type in {"rise_time", "fall_time"}:
        nominal = contract.signals[signal].nominal
        assert nominal is not None
        low_fraction = finite_float(raw.get("low", 0.1), field=f"{req.id}.low")
        high_fraction = finite_float(raw.get("high", 0.9), field=f"{req.id}.high")
        direction = "up" if req.type == "rise_time" else "down"
        crossings = _paired_transition_crossings(
            capture.time,
            values,
            low=nominal * low_fraction,
            high=nominal * high_fraction,
            direction=direction,
        )
        if crossings is None:
            return Finding(
                req.id,
                "INDETERMINATE",
                f"capture does not contain both thresholds required to measure {signal} {req.type.replace('_', '-')}",
            )
        start_time, end_time = crossings
        if req.type == "rise_time":
            transition = f"{low_fraction:.0%}-{high_fraction:.0%} rise time"
        else:
            transition = f"{high_fraction:.0%}-{low_fraction:.0%} fall time"
        measured = end_time.elapsed_since(start_time, capture.time)
        if not isfinite(measured):
            return Finding(req.id, "INDETERMINATE", "timing interval exceeds the numeric range")
        limit = duration_seconds(raw["max"], field=f"{req.id}.max")
        uncertainty = duration_seconds(raw.get("uncertainty", 0), field=f"{req.id}.uncertainty")
        status, margin = _classify_interval(measured, uncertainty, None, limit)
        summary = f"{signal} {transition} = {format_seconds(measured)}"
        if uncertainty:
            summary += f" ± {format_seconds(uncertainty)}"
        summary += f"; limit <= {format_seconds(limit)}"
        return Finding(
            req.id,
            status,
            summary,
            measured,
            None,
            limit,
            margin,
            "s",
            uncertainty if "uncertainty" in raw else None,
        )
    raise PowerContractError(f"unsupported requirement type {req.type!r}")


def _classify_interval(
    measured: float,
    uncertainty: float,
    minimum: float | None,
    maximum: float | None,
) -> tuple[str, float | None]:
    lower = measured - uncertainty
    upper = measured + uncertainty
    margins: list[float] = []
    if minimum is not None:
        margins.append(lower - minimum)
    if maximum is not None:
        margins.append(maximum - upper)
    margin = min(margins) if margins else None
    if margin is not None and not isfinite(margin):
        margin = None

    # FAIL only when every value permitted by the uncertainty interval violates
    # at least one active bound. A boundary-straddling interval is inconclusive.
    if minimum is not None and upper < minimum:
        return "FAIL", margin
    if maximum is not None and lower > maximum:
        return "FAIL", margin
    if minimum is not None and lower < minimum:
        return "INDETERMINATE", margin
    if maximum is not None and upper > maximum:
        return "INDETERMINATE", margin
    return "PASS", margin


def _paired_transition_crossings(
    times: tuple[float, ...],
    values: tuple[float, ...],
    *,
    low: float,
    high: float,
    direction: str,
) -> tuple[_TimePoint, _TimePoint] | None:
    if direction == "up":
        start_candidates = _crossings(times, values, low, up=True)
        end_candidates = _crossings(times, values, high, up=True)
    else:
        start_candidates = _crossings(times, values, high, up=False)
        end_candidates = _crossings(times, values, low, up=False)

    for end in end_candidates:
        # A capture can start partway through an edge. Skip its unmatched end
        # crossing, then use the first complete transition and its latest start.
        count = bisect_right(start_candidates, end)
        if count:
            return start_candidates[count - 1], end
    return None


def _crossings(
    times: tuple[float, ...],
    values: tuple[float, ...],
    threshold: float,
    *,
    up: bool,
) -> list[_TimePoint]:
    result: list[_TimePoint] = []
    for i in range(1, len(times)):
        if up:
            crossed = values[i - 1] < threshold <= values[i]
        else:
            crossed = values[i - 1] > threshold >= values[i]
        if crossed:
            result.append(_crossing_point(times, values, i, threshold))
    return result


def _missing_event_finding(requirement_id: str, missing: list[str]) -> Finding:
    return Finding(
        requirement_id,
        "INDETERMINATE",
        f"required event not observed in capture: {', '.join(missing)}",
    )


def _measurement_window(
    req: RequirementSpec,
    capture: Capture,
    events: dict[str, _TimePoint],
) -> tuple[_TimePoint, _TimePoint, str] | Finding:
    raw = req.raw
    from_name = str(raw["from"]) if "from" in raw else None
    to_name = str(raw["to"]) if "to" in raw else None
    missing = [name for name in (from_name, to_name) if name is not None and name not in events]
    if missing:
        return _missing_event_finding(req.id, missing)

    start = events[from_name] if from_name is not None else _TimePoint(0)
    end = events[to_name] if to_name is not None else _TimePoint(len(capture.time) - 1)
    if start > end:
        return Finding(req.id, "FAIL", f"measurement window is reversed: {from_name} occurs after {to_name}")

    if from_name is None and to_name is None:
        label = ""
    elif from_name is None:
        label = f", start..{to_name}"
    elif to_name is None:
        label = f", {from_name}..end"
    else:
        label = f", {from_name}..{to_name}"
    return start, end, label


def _values_in_window(
    times: tuple[float, ...],
    values: tuple[float, ...],
    start: _TimePoint,
    end: _TimePoint,
    *,
    start_voltage: float | None = None,
    end_voltage: float | None = None,
) -> Iterator[float]:
    # The crossing voltage is known on the triggering channel. Inverting the
    # time interpolation can move it one rounding step across an exact limit.
    if start == end and start_voltage is None:
        start_voltage = end_voltage
    yield _value_at(times, values, start) if start_voltage is None else start_voltage
    if start == end:
        return
    first = start.index + (start.offset >= 0)
    stop = end.index + (end.offset > 0)
    for index in range(first, stop):
        yield values[index]
    yield _value_at(times, values, end) if end_voltage is None else end_voltage


def _value_at(times: tuple[float, ...], values: tuple[float, ...], point: _TimePoint) -> float:
    if point.offset == 0:
        return values[point.index]
    neighbour = point.index + (1 if point.offset > 0 else -1)
    interval = times[neighbour] - times[point.index]
    if isfinite(interval):
        fraction = point.offset / interval
    else:
        fraction = (point.offset / 2) / (times[neighbour] / 2 - times[point.index] / 2)
    value, adjacent = values[point.index], values[neighbour]
    if isfinite(adjacent - value):
        return value + fraction * (adjacent - value)
    return (1 - fraction) * value + fraction * adjacent
