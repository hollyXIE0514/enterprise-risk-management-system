"""Build a fail-closed, deterministic archive of the single-company test data."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

from simulate import _digest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PACKAGE_NAME = "Derivative_单企业仿真数据_SYN_COMPLETE_GENERATION_001.zip"
COMPANY_ID = "HUNAN_YUNENG_SYNTHETIC_TEST_CASE"
GENERATION_ID = "SYN_COMPLETE_GENERATION_001"

LINEAR_ORACLES = {
    "FUTURE": "单企业期货独立答案.json",
    "FORWARD": "单企业远期独立答案.json",
    "FIXED_FLOATING_SWAP": "单企业固定浮动互换独立答案.json",
    "BASIS_SWAP": "单企业基差互换独立答案.json",
    "INDEX_SWAP": "单企业指数互换独立答案.json",
}
COMBINATION_CODES = {"STRADDLE", "STRANGLE", "STRIP", "STRAP",
                     "BUTTERFLY_SPREAD", "BULL_SPREAD", "BEAR_SPREAD"}


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _existing_oracle(key: str) -> str:
    code, structure = key.split("__", 1)
    if code == "COMMODITY_LINEAR":
        return LINEAR_ORACLES[structure]
    if code == "VANILLA_OPTION" and structure.startswith("EUROPEAN_"):
        return "单企业普通期权独立答案.json"
    if code == "VANILLA_OPTION" and structure.startswith(("AMERICAN_", "BERMUDAN_")):
        return "vanilla_vertical_oracle.json"
    if code in COMBINATION_CODES:
        return "单企业组合期权独立答案.json"
    if code == "MULTI_UNDERLYING_OPTION":
        return "单企业多标的独立答案.json"
    raise ValueError(f"connected structure lacks independent oracle: {key}")


def build_inventory() -> tuple[dict, list[Path]]:
    matrix = _read(ROOT / "docs/d0/commodity-product-matrix.json")
    keys = sorted(f"{product['product_code']}__{structure}"
                  for product in matrix["products"]
                  for structure in product["structures"])
    if len(keys) != 57 or len(set(keys)) != 57:
        raise ValueError("product matrix no longer has exactly 57 distinct structures")
    ledger = _read(HERE / "全产品隔离运行账本.json")
    audit = _read(HERE / "全产品核验.json")
    if (set(ledger["cases"]) != set(keys) or ledger["company_id"] != COMPANY_ID or
            ledger["generation_id"] != GENERATION_ID or
            audit["structural_fixtures_ready"] != 57 or audit["negative_blocked"] != 57 or
            ledger["negative_structures_rejected"] != 57):
        raise ValueError("57-structure audit or ledger does not match this generation")
    files: set[Path] = {
        HERE / "单企业业务基线.json", HERE / "全产品核验.json",
        HERE / "全产品隔离运行账本.json",
    }
    files.update(path for path in HERE.glob("共享*说明.md")
                 if path.name != "共享数据包使用说明.md")
    structures = {}
    for key in keys:
        positive = HERE / "全产品输入" / f"{key}.json"
        negative = HERE / "全产品反例输入" / f"{key}.json"
        fixture, bad = _read(positive), _read(negative)
        raw = fixture["input_bundle"]
        if (raw["company_id"] != COMPANY_ID or raw["generation_id"] != GENERATION_ID or
                fixture["manifest"]["scenario_id"] != key or
                fixture["enterprise_test_ledger"]["classification"] !=
                "SYNTHETIC_PRIVATE_RECORD" or
                bad["manifest"]["scenario_id"] != key or
                raw["input_hash"] != _digest(raw) or
                fixture["scenario_set"]["base_input_hash"] != raw["input_hash"] or
                fixture["scenario_set"]["input_hash"] != _digest(fixture["scenario_set"]) or
                ledger["cases"][key]["structural_input_hash"] != raw["input_hash"]):
            raise ValueError(f"identity, classification or hash binding failed: {key}")
        files.update((positive, negative))
        connected = ledger["cases"][key]["input_mapping_status"] == "TEST_ONLY_CONNECTED"
        if connected:
            oracle = HERE / _existing_oracle(key)
            supplement = None
            specific_negative = None
            valuation_status = "EXISTING_TEST_ONLY_ORACLE"
        else:
            supplement = HERE / "共享补充数据" / f"{key}.json"
            oracle = HERE / "共享预期答案" / f"{key}.json"
            supplement_data = None
            oracle_data = None
            for path in (supplement, oracle):
                data = _read(path)
                if any(data.get(field) != value for field, value in {
                    "classification": "SYNTHETIC_TEST_ONLY",
                    "company_id": COMPANY_ID,
                    "generation_id": GENERATION_ID,
                    "product_code": key.split("__", 1)[0],
                    "structure": key.split("__", 1)[1],
                    "base_input_hash": raw["input_hash"],
                    "scenario_set_id": fixture["scenario_set"]["scenario_set_id"],
                }.items()):
                    raise ValueError(f"supplement or oracle binding failed: {path}")
                if path == supplement:
                    supplement_data = data
                else:
                    oracle_data = data
            specific_negative = HERE / "共享反例输入" / f"{key}.json"
            if specific_negative.exists():
                files.add(specific_negative)
            elif not (supplement_data.get("negative_cases") or
                      supplement_data.get("negative_variants")):
                raise ValueError(f"structure-specific negative case missing: {key}")
            else:
                specific_negative = None
            valuation_status = oracle_data.get("valuation_status")
            if not valuation_status:
                raise ValueError(f"oracle valuation status missing: {key}")
            files.add(supplement)
        files.add(oracle)
        structures[key] = {
            "structural_input": positive.relative_to(HERE).as_posix(),
            "negative_input": negative.relative_to(HERE).as_posix(),
            "supplemental_input": supplement.relative_to(HERE).as_posix()
            if supplement else None,
            "structure_specific_negative": specific_negative.relative_to(HERE).as_posix()
            if specific_negative else "EMBEDDED_IN_SUPPLEMENT" if supplement else None,
            "independent_oracle": oracle.relative_to(HERE).as_posix(),
            "input_mapping_status": ledger["cases"][key]["input_mapping_status"],
            "valuation_status": valuation_status,
        }
    inventory = {
        "classification": "SYNTHETIC_TEST_ONLY",
        "company_id": COMPANY_ID,
        "generation_id": GENERATION_ID,
        "matrix_version": matrix["matrix_version"],
        "structure_count": len(keys),
        "structural_positive_count": 57,
        "structural_negative_count": 57,
        "enterprise_cashflow_connected_count": ledger["input_mapping_connected_structures"],
        "supplemental_input_count": sum(x["supplemental_input"] is not None
                                        for x in structures.values()),
        "production_route_status": "PLANNED",
        "formal_model_run_status": "NOT_PRODUCED",
        "package_scope": "STRUCTURAL_INPUTS_AND_FROZEN_CASHFLOW_TEST_DATA; MODEL_VALUATION_BENCHMARKS_VARY_BY_STRUCTURE",
        "structures": structures,
        "files": {},
    }
    for path in sorted(files, key=lambda p: p.relative_to(HERE).as_posix()):
        inventory["files"][path.relative_to(HERE).as_posix()] = {
            "bytes": path.stat().st_size, "sha256": _sha256(path),
        }
    return inventory, sorted(files, key=lambda p: p.relative_to(HERE).as_posix())


def main() -> Path:
    inventory, files = build_inventory()
    manifest_path = HERE / "共享数据包清单.json"
    manifest_path.write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
    readme = HERE / "共享数据包使用说明.md"
    readme.write_text(
        "# Derivative 单企业仿真数据包\n\n"
        "本包使用湖南裕能公开背景；业务、合同、行情、路径和预期金额均为明确标记的合成测试数据，不代表真实企业或市场。\n\n"
        "包含 57 份结构正例、57 份结构反例、28 份补充输入与对应预期现金流答案。"
        "既有 29 个结构的独立答案随包附带。原始合成状态不是正式 v2 字段枚举；运行时须使用隔离测试入口。\n\n"
        "逐结构使用：先读取 全产品输入/<结构键>.json，再读取 共享补充数据/<结构键>.json（若清单列出），"
        "核对 base_input_hash 和 scenario_set_id，最后用清单指定的独立答案核对金额。"
        "普通期权的补充输入是完整夹具；路径及数量/运营产品的补充文件是需按字段引用合并的测试数据，"
        "目前不能直接作为正式 DerivativeInputBundle 投入生产入口。\n\n"
        "补充的 17 个路径结构只有冻结路径现金流答案，模型现值基准标记 NOT_PROVIDED；"
        "7 个数量及运营结构只有锁定路径现金流，4 个普通期权结构提供零波动率边界答案。"
        "这些限制逐结构记录在清单的 valuation_status 中。\n\n"
        "清单列出逐文件 SHA-256、逐结构输入和预期答案。模型路线保持 PLANNED；"
        "测试现金流不等于获准的企业估值，正式 ModelRun 未产生。\n",
        encoding="utf-8")
    archive = HERE / PACKAGE_NAME
    temporary = HERE / (PACKAGE_NAME + ".tmp")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as package:
        for path in files + [manifest_path, readme]:
            package.write(path, path.relative_to(HERE).as_posix())
    temporary.replace(archive)
    with zipfile.ZipFile(archive) as package:
        if package.testzip() is not None:
            raise ValueError("archive CRC validation failed")
    return archive


if __name__ == "__main__":
    print(main())
