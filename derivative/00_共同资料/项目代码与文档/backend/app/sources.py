"""Source adapter boundary; fixtures never stand in for live evidence."""

from __future__ import annotations

from dataclasses import dataclass

from .provenance import FieldValue
from .identity import candidate_for_confirmation


class SourceUnavailable(RuntimeError):
    """A requested company or source mode has no configured source."""


class LiveSource:
    def load(self, company_name: str) -> SourceResult:
        raise SourceUnavailable(f"no authorized live source configured for {company_name.strip()}")


@dataclass(frozen=True)
class SourceResult:
    company_name: str
    quantity: FieldValue
    demo_only: bool


class FixtureSource:
    def load(self, company_name: str, *, mode: str = "demo") -> SourceResult:
        if mode != "demo":
            raise SourceUnavailable("live source is not configured")
        if candidate_for_confirmation(company_name, "301358.SZ") is None:
            raise SourceUnavailable("no fixture for this company")
        return SourceResult(
            company_name=company_name.strip(),
            quantity=FieldValue(2000, "吨/月", "DEMO_ASSUMPTION", "UNKNOWN", "mvp-fixture-v1"),
            demo_only=True,
        )
