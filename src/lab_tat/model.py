"""Plain data classes: one specimen row and one finding."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from lab_tat.rules import RULES

TIME_FIELDS = ("ordered", "collected", "received", "verified", "called")
COLUMNS = ("accession", "test", "priority", "location", "ordered", "collected", "received",
           "verified", "critical", "called", "status")


@dataclass(frozen=True)
class Issue:
    rule: str
    line: int
    accession: str
    field: str
    text: str

    @property
    def severity(self) -> str:
        return RULES[self.rule].severity


@dataclass
class Row:
    line: int
    accession: str
    test: str
    priority: str
    location: str
    status: str  # "final" or "cancelled"
    critical: bool
    raw: dict[str, str]
    times: dict[str, datetime | None] = field(default_factory=dict)
    unreadable: set[str] = field(default_factory=set)

    def time(self, name: str) -> datetime | None:
        return self.times.get(name)

    def blank(self, name: str) -> bool:
        return not self.raw.get(name, "").strip()
