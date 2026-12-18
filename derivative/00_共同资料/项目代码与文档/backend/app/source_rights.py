"""Purpose-specific source permission boundary."""

from dataclasses import dataclass


USES = frozenset({"AUTOMATED_FETCH", "RAW_RETENTION", "MODEL_TRANSFER", "REPORT_EXPORT"})
STATUSES = frozenset({"ALLOWED", "DENIED", "UNKNOWN"})


class SourceUseDenied(PermissionError):
    """The source has no explicit permission for a requested use."""


@dataclass(frozen=True)
class SourceRights:
    source_id: str
    permissions: dict[str, str]


def require_source_use(rights: SourceRights, use: str) -> None:
    if use not in USES:
        raise ValueError(f"unsupported source use: {use}")
    status = rights.permissions.get(use, "UNKNOWN")
    if status not in STATUSES:
        raise ValueError(f"invalid permission status: {status}")
    if status != "ALLOWED":
        raise SourceUseDenied(f"{rights.source_id}: {use} is {status}")
