"""Read completed, verified runs by immutable directory stamp. No client file paths."""
from hashlib import sha256
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / "runtime/workbench"
ARCHIVE = ROOT / "runtime/simulation"
STAMP = re.compile(r"\d{8}-\d{6}-\d{6}")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def checked(folder, name):
    path = (folder / name).resolve()
    if not path.is_relative_to(folder) or not path.is_file():
        raise ValueError("文件缺失或路径不符")
    return path


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(stamp, verify=False):
    folder = (ARCHIVE / stamp).resolve()
    if not STAMP.fullmatch(stamp) or folder.parent != ARCHIVE or folder.name != stamp:
        raise ValueError("无效任务目录")
    s = read(checked(folder, "summary.json"))
    if (s["classification"] != "SYNTHETIC_TEST_ONLY" or not s["guard"]["ok"]
            or s["anchors"]["invalid_count"] or s.get("release_override")):
        raise ValueError("缺少有效仿真核查记录")
    if verify:
        package = read(checked(folder, s["audit_package"]))
        hash_in_file = package.pop("package_sha256")
        raw = json.dumps(package, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        if (sha256(raw.encode()).hexdigest() != hash_in_file or package["task_id"] != s["task_id"]
                or digest(checked(folder, s["pdf"])) != s["pdf_sha256"]
                or package["signature"]["pdf_sha256"] != s["pdf_sha256"]):
            raise ValueError("报告与核查包不匹配")
        for key, name in [('case_bundle_path','case-v3.json'), ('derivative_bundle_path','derivative-v3.json')]:
            if package["sources"][key]["sha256"] != digest(checked(folder,name)):
                raise ValueError("研究输入与报告不匹配")
        if "comparison_ids" in s:
            params = read(checked(folder,"derivative-v3.json"))["model_runs"][0]["parameters"]
            live = params.get("online_research")
            if live or s.get("online"):
                info = dict(s.get("online") or {})
                advice = info.pop("advice",None)
                if (not live or not advice or info!=live["usage"] or info.get("test")
                    or advice!=live["advice"] or advice["candidate"] not in s["comparison_ids"]):
                    raise ValueError("在线记录与核验材料不匹配")
    return folder, s


def files(folder, s):
    paths = dict(report=s["pdf"], sheet=s["verify_sheet"], audit=s["audit_package"], receipt="summary.json")
    if s["accounting"].get("relations") or s["accounting"].get("journal"):
        paths.update(memo="会计备忘录.md", journal="journal.json", accounting="accounting.json")
    return paths


def listing():
    rows = []
    skipped = 0
    for f in sorted(ARCHIVE.glob("20*"), reverse=True):
        if not (f/"summary.json").is_file():
            continue
        try:
            folder,s = load(f.name)
            case = read(checked(folder, "case-v1.json"))
            rows.append(dict(stamp=f.name, company=case["company_name"], task=s["task_id"],
                online=bool(s.get("online")), workbench=s.get("workbench_task"), date=case["as_of"], selected=s.get("selected_id"), focus=s.get("focus_id"),
                edition=s.get("report_edition", "detailed"),
                multi="comparison_ids" in s, model=s.get("model_status"), anchors=s["anchors"]["valid"],
                status=s["accounting"]["status"], relations=len(s["accounting"].get("relations",[]))))
        except (ValueError, KeyError, OSError, TypeError):
            skipped += 1
    return dict(items=rows, skipped=skipped)


def details(stamp):
    folder,s = load(stamp, True)
    def get(name):
        return read(checked(folder, name+".json"))
    case = get("case-v1")
    chapters = get("result-v3")["chapters"]
    sections = get("checks")["sections"]
    data = dict(stamp=stamp, summary=s, company=case["company_name"], date=case["as_of"],
                chapters=[dict(title=c["title"], body=[x["text"] for x in sections
                          if x["section_id"] == c["chapter_id"]]) for c in chapters],
                files=list(files(folder,s)), plans=[], exposures=[], journals={})
    if "comparison_ids" in s:
        b = get("comparison-bundle")
        if (b["task_id"] != s["task_id"] or b["generation_id"] != s["generation_id"]
                or b["bundle_id"] != s["comparison_id"] or b["selected_id"] != s["selected_id"]
                or b["content_hash"] != get("derivative-v3")["model_runs"][0]["parameters"]["source_hash"]):
            raise ValueError("比较结果与当前任务不匹配")
        from orchestrator.backend.app.comparison import verify
        verify(b)
        verify(case)
        data.update(policy=b["protocol"],exposures=b["exposures"], sensitivity=b["sensitivity"])
        for row in b["comparisons"]:
            legs = [x for x in b["proposals"] if x["candidate_id"] == row["id"]]
            data["plans"].append(dict(row, legs=legs))
        if s["accounting"].get("relations"):
            journal=get("journal")
            if (journal["task_id"] != s["task_id"] or journal["generation_id"] != s["accounting"]["generation_id"]
                    or journal["selected_id"] != s["selected_id"]):
                raise ValueError("凭证与指定记录不一致")
            data["journals"] = {x["relation_id"]:x["journal"]["lines"] for x in journal["relations"]}
    return data
