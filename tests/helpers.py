"""测试共用工具：加载校验器、复制样例包、改文档后重新封存。"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import delivery_check as dc  # noqa: E402

EXAMPLE = ROOT / "templates" / "example-pilot"
CHARTER = EXAMPLE / "00-需求确认" / "pilot-charter.json"
MILESTONE_DIR = EXAMPLE / "01-里程碑"
ACCEPTANCE = EXAMPLE / "02-验收" / "acceptance-record.json"
CHANGE_LOG = EXAMPLE / "03-变更" / "change-log.json"
HANDOVER = EXAMPLE / "04-交接" / "handover.json"


def registry() -> dc.Registry:
    return dc.Registry(dc.DEFAULT_SCHEMA_DIR)


def check(pkg: Path) -> dict:
    return dc.check_package(dc.Package(pkg), registry())


def statuses(report: dict) -> dict[str, str]:
    return {c["id"]: c["status"] for c in report["checks"]}


def details(report: dict) -> dict[str, str]:
    return {c["id"]: c["detail"] for c in report["checks"]}


def copy_example(dest: Path) -> Path:
    target = dest / "example-pilot"
    shutil.copytree(EXAMPLE, target)
    return target


def load(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(path: Path, obj: Any) -> None:
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def reseal(pkg: Path) -> None:
    """按当前包内容重算清单与回执，让负控只失败在目标校验项上。"""
    artifacts = dc.build_artifacts(dc.Package(pkg), registry())
    for rel, data in artifacts.items():
        (pkg / rel).parent.mkdir(parents=True, exist_ok=True)
        (pkg / rel).write_bytes(data)


def item(doc: dict, item_id: str) -> dict:
    for entry in doc["items"]:
        if entry["id"] == item_id:
            return entry
    raise KeyError(item_id)


def evidence(doc: dict, item_id: str, evidence_id: str) -> dict:
    for entry in item(doc, item_id)["evidence"]:
        if entry["id"] == evidence_id:
            return entry
    raise KeyError(evidence_id)
