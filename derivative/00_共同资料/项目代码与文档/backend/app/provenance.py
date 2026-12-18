"""Field-level source labels and quantitative eligibility rules."""

from dataclasses import dataclass
from typing import Iterable


_STATUS_BY_SOURCE = {
    "PUBLIC_SOURCE": {"PUBLIC_CORROBORATED", "UNKNOWN"},
    "USER_PROVIDED": {"USER_PROVIDED_UNCORROBORATED", "UNKNOWN"},
    "DEMO_ASSUMPTION": {"UNKNOWN"},
    "AI_DRAFT": {"UNKNOWN"},
}


@dataclass(frozen=True)
class FieldValue:
    value: object
    unit: str
    source_type: str
    field_status: str
    reference_id: str

    def __post_init__(self) -> None:
        if self.field_status not in _STATUS_BY_SOURCE.get(self.source_type, set()):
            raise ValueError("field status is incompatible with source type")
        if not self.reference_id:
            raise ValueError("reference_id is required")


def enterprise_quantification_allowed(fields: Iterable[FieldValue]) -> bool:
    values = tuple(fields)
    eligible = {"PUBLIC_CORROBORATED", "USER_PROVIDED_UNCORROBORATED"}
    return bool(values) and all(item.value is not None and item.field_status in eligible for item in values)
