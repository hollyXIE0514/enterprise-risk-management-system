"""Stage pipeline plumbing for the three Agent bundles (RiskCase -> Derivative -> DerivReport).

The pipeline is injected into RunWorker; with no pipeline configured the worker
keeps its D1 behavior (live tasks stop at NEED_MORE_DATA until real sources are
authorized). Each stage receives the run snapshot and the bundles produced so
far, and returns ``(bundle_doc, next_status)`` or raises :class:`StageSuspended`
with an explainable gap code. The worker persists every bundle atomically with
the status transition, running the frozen cross-package contract checks
(:mod:`app.bundle_contract`) before each submit.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StageSpec:
    """One stage: where its bundle is stored and how the task advances."""

    stage_key: str
    collection: str
    next_status: str
    fn: object  # callable(run, bundles: dict) -> (doc, next_status)


class StageSuspended(Exception):
    """A stage cannot produce a bundle; carries an explainable gap code."""

    def __init__(self, gap_code: str, bundle_doc: dict | None = None, detail: str = ""):
        super().__init__(gap_code if not detail else f"{gap_code}: {detail}")
        self.gap_code = gap_code
        self.bundle_doc = bundle_doc
        self.detail = detail
