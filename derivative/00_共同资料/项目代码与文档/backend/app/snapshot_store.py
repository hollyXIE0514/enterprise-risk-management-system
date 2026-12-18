"""Project-local immutable snapshots for generated demo source checkpoints."""

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from uuid import uuid4

from .sources import SourceResult


_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_SAFE_ID = re.compile(r"[A-Za-z0-9_-]+\Z")


@dataclass(frozen=True)
class SnapshotRef:
    relative_path: str
    sha256: str
    byte_length: int


@dataclass(frozen=True)
class SnapshotAudit:
    missing: tuple[str, ...]
    corrupt: tuple[str, ...]
    unreferenced: tuple[str, ...]
    temporary: tuple[str, ...]


class SourceSnapshotStore:
    def __init__(self, root: Path | None = None):
        self.root = (root or _PROJECT_ROOT / "runtime" / "source-snapshots").resolve()
        if not self.root.is_relative_to(_PROJECT_ROOT):
            raise ValueError("snapshot root must stay inside project")
        self.root.mkdir(parents=True, exist_ok=True)

    def write_demo(self, task_id: str, generation_id: str, source: SourceResult) -> SnapshotRef:
        if not source.demo_only:
            raise ValueError("only generated demo checkpoints may use this writer")
        if not _SAFE_ID.fullmatch(task_id) or not _SAFE_ID.fullmatch(generation_id):
            raise ValueError("unsafe snapshot identifier")
        data = json.dumps(asdict(source), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")).encode("utf-8")
        digest = sha256(data).hexdigest()
        final = self.root / f"{task_id}--{generation_id}.json"
        ref = SnapshotRef(final.relative_to(_PROJECT_ROOT).as_posix(), digest, len(data))
        if final.exists():
            if not self.verify(ref):
                raise ValueError("immutable snapshot differs from existing content")
            return ref
        temporary = self.root / f".{task_id}--{generation_id}.{uuid4().hex}.tmp"
        try:
            with temporary.open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.rename(temporary, final)
            except FileExistsError:
                if not self.verify(ref):
                    raise ValueError("immutable snapshot differs from existing content")
        finally:
            temporary.unlink(missing_ok=True)
        if not self.verify(ref):
            raise ValueError("snapshot verification failed")
        return ref

    def verify(self, ref: SnapshotRef) -> bool:
        path = (_PROJECT_ROOT / ref.relative_path).resolve()
        if not path.is_relative_to(self.root) or path.suffix != ".json":
            return False
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return False
        return len(data) == ref.byte_length and sha256(data).hexdigest() == ref.sha256

    def read_verified_demo(self, ref: SnapshotRef) -> dict:
        path = (_PROJECT_ROOT / ref.relative_path).resolve()
        if not path.is_relative_to(self.root) or path.suffix != ".json":
            raise ValueError("DEMO_SNAPSHOT_INVALID")
        try:
            data = path.read_bytes()
            if len(data) != ref.byte_length or sha256(data).hexdigest() != ref.sha256:
                raise ValueError("DEMO_SNAPSHOT_INVALID")
            document = json.loads(data)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("DEMO_SNAPSHOT_INVALID") from exc
        if not isinstance(document, dict) or document.get("demo_only") is not True:
            raise ValueError("DEMO_SNAPSHOT_INVALID")
        return document

    def audit(self, references: list[SnapshotRef]) -> SnapshotAudit:
        referenced = {ref.relative_path for ref in references}
        missing = []
        corrupt = []
        for ref in references:
            path = (_PROJECT_ROOT / ref.relative_path).resolve()
            if not path.exists():
                missing.append(ref.relative_path)
            elif not self.verify(ref):
                corrupt.append(ref.relative_path)
        unreferenced = [
            path.relative_to(_PROJECT_ROOT).as_posix()
            for path in self.root.glob("*.json")
            if path.relative_to(_PROJECT_ROOT).as_posix() not in referenced
        ]
        temporary = [path.relative_to(_PROJECT_ROOT).as_posix()
                     for path in self.root.glob("*.tmp")]
        return SnapshotAudit(tuple(sorted(missing)), tuple(sorted(corrupt)),
                             tuple(sorted(unreferenced)), tuple(sorted(temporary)))
