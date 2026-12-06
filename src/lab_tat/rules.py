"""Data-quality rules LT001 and up."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    severity: str
    title: str


_ALL = (
    Rule("LT001", "error", "Duplicate accession"),
    Rule("LT002", "error", "Collected before ordered"),
    Rule("LT003", "error", "Received before collected"),
    Rule("LT004", "error", "Verified before received"),
    Rule("LT005", "error", "Missing required timestamp"),
    Rule("LT006", "error", "Timestamp in the future"),
    Rule("LT007", "error", "Unknown test code"),
    Rule("LT008", "error", "Unknown location"),
    Rule("LT009", "error", "Priority not allowed"),
    Rule("LT010", "error", "Unreadable value"),
    Rule("LT011", "warning", "Critical result without call time"),
    Rule("LT012", "error", "Implausible interval"),
    Rule("LT013", "error", "Cancelled specimen with a result"),
)
RULES: dict[str, Rule] = {r.id: r for r in _ALL}

# LT011 only blocks the critical-call statistics; every other finding keeps the row out of the
# interval statistics because its timestamps or labels cannot be trusted.
NON_BLOCKING = frozenset({"LT011"})
