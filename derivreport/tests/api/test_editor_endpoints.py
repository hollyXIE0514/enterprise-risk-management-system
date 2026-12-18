"""P5：编辑台相关端点测试（草稿 PDF / 数值目录 / 资源 / 页面）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from deriv_report.store.mongo import get_db

from _auth import DEFAULT_HEADERS

client = TestClient(app, headers=DEFAULT_HEADERS)
TASK = "TASK-EDITOR-EP"


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    root = tmp_path_factory.mktemp("editor_ep")
    data = {
        "model": {"CALC-001": {"price": {"display": "2,280.19 元/吨", "display_num": "2,280.19"}}},
        "facts": {"FACT-FIN-001": {"display": "3,462,476.83 万元"}},
        "case": {"CASE-A01": {"event_name": "2022 年锂价暴涨"}},
        "snap": {"SNP-001": {"as_of": "2026-09-30"}},
        "ctx": {"EV-001": {"title": "年度报告"}},
        "static": {},
    }
    data_path = root / "data.json"
    data_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    pdf_path = root / "report.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n% test\n")

    workdir = root / "workdir"
    (workdir / "assets").mkdir(parents=True)
    (workdir / "assets" / "fig_s02.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")

    db = get_db()
    db["dr_tasks"].update_one(
        {"task_id": TASK},
        {
            "$set": {
                "task_id": TASK,
                "status": "REPORT_READY",
                "output_paths": {
                    "draft_pdf": str(pdf_path),
                    "data": str(data_path),
                    "workdir": str(workdir),
                },
                "doc_model": {
                    "numbering": {"figure:fig_s02": "图 2-1", "table:tab_kpi": "表 1-1"},
                    "blocks": [],
                },
            }
        },
        upsert=True,
    )
    yield root
    db["dr_tasks"].delete_many({"task_id": TASK})


def test_draft_pdf_served(seeded):
    resp = client.get(f"/api/tasks/{TASK}/draft-pdf")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/pdf")
    assert resp.content.startswith(b"%PDF")


def test_catalog_covers_all_namespaces(seeded):
    resp = client.get(f"/api/tasks/{TASK}/catalog")
    assert resp.status_code == 200
    payload = resp.json()
    namespaces = {v["ns"] for v in payload["values"]}
    assert {"mr", "fact", "case", "snap", "ctx"} <= namespaces
    mr = next(v for v in payload["values"] if v["ns"] == "mr")
    assert mr["label"] and mr["ref"] == "CALC-001" and mr["field"] == "price"


def test_catalog_exposes_chart_refs(seeded):
    resp = client.get(f"/api/tasks/{TASK}/catalog")
    refs = resp.json()["refs"]
    assert {"kind": "figure", "target": "fig_s02", "label": "图 2-1"} in refs


def test_asset_served_as_svg(seeded):
    resp = client.get(f"/api/tasks/{TASK}/assets/fig_s02.svg")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("image/svg")


def test_asset_missing_returns_404(seeded):
    assert client.get(f"/api/tasks/{TASK}/assets/nope.svg").status_code == 404


def test_asset_rejects_hidden_name(seeded):
    assert client.get(f"/api/tasks/{TASK}/assets/.env").status_code == 400


def test_editor_page_served():
    page = Path(__file__).resolve().parents[2] / "api" / "static" / "editor.html"
    if not page.exists():
        pytest.skip("前端未构建")
    resp = client.get("/editor/ANY-TASK")
    assert resp.status_code == 200
    assert 'id="app"' in resp.text
