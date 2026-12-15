#!/usr/bin/env python3
"""delivery_check.py — 交付包校验器（零依赖 · 离线 · 确定性）。

校验一个交付包（研究 → 试点 → 验收 → 交接）是否完整、每条验收项是否都有证据、
回执是否可复算，并输出 PASS / FAIL / NOT_VERIFIED 汇总。

三条硬规则
----------
1. 缺证据必须失败：状态为 pass 的验收项没有证据、证据文件缺失、哈希对不上，一律 FAIL。
2. 不得越级：证据等级沿用 evidence-schema 五级量表（generated < executed <
   machine_checked < numerically_reproduced < externally_validated），逐级核验门槛；
   mock / 非独立外部验证有等级上限；声称等级不得高于证据实际支持的水平。
3. 未验证项不得消失：not_verified 必须写原因与解除条件，必须一路带到交接记录。

命令
----
    python3 tools/delivery_check.py selftest
    python3 tools/delivery_check.py check --package templates/example-pilot
    python3 tools/delivery_check.py seal  --package templates/example-pilot
    python3 tools/delivery_check.py seal  --package templates/example-pilot --check

退出码：0 = 无 FAIL（NOT_VERIFIED 允许，--strict 下不允许）；1 = 存在 FAIL 或漂移；2 = 用法 / IO 错误。

边界：只校验结构、交叉引用、证据完整性与回执可复算性；不判断业务结论真伪，不替代法务 / 合规签字。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Sequence

TOOL_NAME = "delivery_check"
TOOL_VERSION = "1.0.0"
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCHEMA_DIR = ROOT / "schema"
DEFAULT_REPORT_DIR = ROOT / "reports"

LEVELS = (
    "generated",
    "executed",
    "machine_checked",
    "numerically_reproduced",
    "externally_validated",
)
LEVEL_INDEX = {name: idx for idx, name in enumerate(LEVELS)}
STAGE_KINDS = ("pilot-charter", "milestone", "acceptance-record", "change-log", "handover")
MANIFEST_KIND = "package-manifest"
SCHEMA_FILES = {kind: f"{kind}.schema.json" for kind in STAGE_KINDS + (MANIFEST_KIND,)}
COMMON_DEFS = "common.defs.json"
MANIFEST_NAME = "package.json"
RECEIPT_DIR = "receipts"
ACCEPTANCE_RECEIPT = f"{RECEIPT_DIR}/acceptance.receipt.json"
PACKAGE_RECEIPT = f"{RECEIPT_DIR}/package.receipt.json"
EVIDENCE_PREFIX = "evidence/"
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules"}

STATUS_PASS = "PASS"
STATUS_FAIL = "FAIL"
STATUS_NOT_VERIFIED = "NOT_VERIFIED"


class ToolError(RuntimeError):
    """用法或 IO 错误（退出码 2）。"""


class SchemaError(RuntimeError):
    """schema 缺失或 $ref 无法解析。"""


# --------------------------------------------------------------------------- 规范化哈希
# 与 ria-lint receipt.sha_obj 同一算法：sort_keys + 紧凑分隔符 + UTF-8。
# 哈希对象里禁止出现浮点数，避免不同平台的浮点格式化差异破坏可复算性。


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _assert_hashable(obj: Any, path: str = "$") -> None:
    if isinstance(obj, float):
        raise ValueError(f"哈希对象不允许出现浮点数：{path}")
    if isinstance(obj, dict):
        for key, value in obj.items():
            _assert_hashable(value, f"{path}.{key}")
    elif isinstance(obj, list):
        for idx, value in enumerate(obj):
            _assert_hashable(value, f"{path}[{idx}]")


def sha_obj(obj: Any) -> str:
    _assert_hashable(obj)
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dumps(obj: Any) -> str:
    """生成物统一落盘格式：UTF-8、缩进 2、键排序、末尾换行。"""
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def core_of(receipt: dict) -> dict:
    return {k: v for k, v in receipt.items() if k != "core_sha256"}


# --------------------------------------------------------------------------- JSON Schema 子集校验器


class Registry:
    """加载 schema/ 下的文件并解析 $ref（本地片段 + 同目录相对文件）。"""

    def __init__(self, schema_dir: Path):
        self.dir = Path(schema_dir)
        if not self.dir.is_dir():
            raise SchemaError(f"schema 目录不存在：{self.dir}")
        self._cache: dict[str, dict] = {}

    def load(self, filename: str) -> dict:
        if filename not in self._cache:
            path = self.dir / filename
            if not path.is_file():
                raise SchemaError(f"缺少 schema 文件：{path}")
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise SchemaError(f"schema 不是合法 JSON：{path}（{exc}）") from exc
            if not isinstance(data, dict):
                raise SchemaError(f"schema 顶层必须是对象：{path}")
            self._cache[filename] = data
        return self._cache[filename]

    def kind_for(self, schema_ref: Any) -> str | None:
        if not isinstance(schema_ref, str):
            return None
        base = schema_ref.rsplit("/", 1)[-1]
        for kind, filename in SCHEMA_FILES.items():
            if base == filename:
                return kind
        return None

    def schema_sha256(self) -> dict[str, str]:
        names = sorted(set(SCHEMA_FILES.values()) | {COMMON_DEFS})
        return {name: sha256_file(self.dir / name) for name in names}

    def resolve(self, ref: str, base_file: str) -> tuple[Any, str]:
        if ref.startswith("#"):
            doc, target_file, fragment = self.load(base_file), base_file, ref[1:]
        else:
            file_part, _, frag = ref.partition("#")
            target_file = file_part.rsplit("/", 1)[-1]
            doc = self.load(target_file)
            fragment = frag
        node: Any = doc
        if fragment:
            for token in fragment.lstrip("/").split("/"):
                token = token.replace("~1", "/").replace("~0", "~")
                if not isinstance(node, dict) or token not in node:
                    raise SchemaError(f"$ref 无法解析：{ref}（来自 {base_file}）")
                node = node[token]
        return node, target_file


_FORMATS = {
    "date": re.compile(r"^\d{4}-\d{2}-\d{2}$"),
    "date-time": re.compile(
        r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}:\d{2}(\.\d+)?([Zz]|[+-]\d{2}:\d{2})?$"
    ),
    "uri": re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:\S+$"),
    "uri-reference": re.compile(r"^\S+$"),
    "sha256": re.compile(r"^[0-9a-f]{64}$"),
}


def _is_type(value: Any, type_name: str) -> bool:
    if type_name == "object":
        return isinstance(value, dict)
    if type_name == "array":
        return isinstance(value, list)
    if type_name == "string":
        return isinstance(value, str)
    if type_name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if type_name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if type_name == "boolean":
        return isinstance(value, bool)
    if type_name == "null":
        return value is None
    raise SchemaError(f"不支持的 type：{type_name}")


def _json_equal(a: Any, b: Any) -> bool:
    return canonical_json(a) == canonical_json(b)


def _type_label(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def validate(instance: Any, schema: Any, registry: Registry, base_file: str, path: str = "$") -> list[dict]:
    """返回错误列表（已排序去重）；空列表表示通过。"""
    errors: list[dict] = []
    _validate(instance, schema, registry, base_file, path, errors, 0)
    uniq = {(e["path"], e["keyword"], e["message"]) for e in errors}
    return [{"path": p, "keyword": k, "message": m} for p, k, m in sorted(uniq)]


def _validate(
    instance: Any,
    schema: Any,
    registry: Registry,
    base_file: str,
    path: str,
    errors: list[dict],
    depth: int,
) -> None:
    if depth > 64:
        errors.append({"path": path, "keyword": "$ref", "message": "嵌套过深（疑似 $ref 循环）"})
        return
    if isinstance(schema, bool):
        if not schema:
            errors.append({"path": path, "keyword": "schema", "message": "该位置不允许任何值"})
        return
    if not isinstance(schema, dict):
        raise SchemaError(f"schema 必须是对象或布尔值（{base_file} @ {path}）")

    if "$ref" in schema:
        target, target_file = registry.resolve(schema["$ref"], base_file)
        _validate(instance, target, registry, target_file, path, errors, depth + 1)

    for sub in schema.get("allOf", []):
        _validate(instance, sub, registry, base_file, path, errors, depth + 1)

    if "anyOf" in schema:
        if all(validate(instance, sub, registry, base_file, path) for sub in schema["anyOf"]):
            errors.append({"path": path, "keyword": "anyOf", "message": "不满足 anyOf 的任何分支"})

    if "oneOf" in schema:
        matches = sum(1 for sub in schema["oneOf"] if not validate(instance, sub, registry, base_file, path))
        if matches != 1:
            errors.append(
                {"path": path, "keyword": "oneOf", "message": f"oneOf 命中分支数应为 1，实际 {matches}"}
            )

    if "not" in schema and not validate(instance, schema["not"], registry, base_file, path):
        errors.append({"path": path, "keyword": "not", "message": "命中 not 禁止的形态"})

    if "if" in schema:
        if not validate(instance, schema["if"], registry, base_file, path):
            if "then" in schema:
                _validate(instance, schema["then"], registry, base_file, path, errors, depth + 1)
        elif "else" in schema:
            _validate(instance, schema["else"], registry, base_file, path, errors, depth + 1)

    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(instance, t) for t in types):
            errors.append(
                {
                    "path": path,
                    "keyword": "type",
                    "message": f"类型不符：期望 {'/'.join(types)}，实际 {_type_label(instance)}",
                }
            )
            return

    if "const" in schema and not _json_equal(instance, schema["const"]):
        errors.append({"path": path, "keyword": "const", "message": f"必须等于 {canonical_json(schema['const'])}"})

    if "enum" in schema and not any(_json_equal(instance, option) for option in schema["enum"]):
        errors.append(
            {"path": path, "keyword": "enum", "message": f"取值不在枚举内：{canonical_json(schema['enum'])}"}
        )

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append({"path": path, "keyword": "minLength", "message": f"长度不足 {schema['minLength']}"})
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append({"path": path, "keyword": "maxLength", "message": f"长度超过 {schema['maxLength']}"})
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append({"path": path, "keyword": "pattern", "message": f"不匹配 pattern {schema['pattern']}"})
        fmt = schema.get("format")
        if fmt in _FORMATS and not _FORMATS[fmt].match(instance):
            errors.append({"path": path, "keyword": "format", "message": f"不是合法的 {fmt}"})
        elif fmt == "date" and _FORMATS["date"].match(instance):
            try:
                date.fromisoformat(instance)
            except ValueError:
                errors.append({"path": path, "keyword": "format", "message": "不是合法的 date"})

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append({"path": path, "keyword": "minimum", "message": f"不得小于 {schema['minimum']}"})
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append({"path": path, "keyword": "maximum", "message": f"不得大于 {schema['maximum']}"})
        if "exclusiveMinimum" in schema and instance <= schema["exclusiveMinimum"]:
            errors.append(
                {"path": path, "keyword": "exclusiveMinimum", "message": f"必须大于 {schema['exclusiveMinimum']}"}
            )
        if "exclusiveMaximum" in schema and instance >= schema["exclusiveMaximum"]:
            errors.append(
                {"path": path, "keyword": "exclusiveMaximum", "message": f"必须小于 {schema['exclusiveMaximum']}"}
            )
        if "multipleOf" in schema and isinstance(instance, int) and isinstance(schema["multipleOf"], int):
            if instance % schema["multipleOf"] != 0:
                errors.append(
                    {"path": path, "keyword": "multipleOf", "message": f"必须是 {schema['multipleOf']} 的整数倍"}
                )

    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errors.append({"path": path, "keyword": "required", "message": f"缺少必填字段 {key}"})
        properties = schema.get("properties", {})
        for key in sorted(instance):
            child = f"{path}.{key}"
            if key in properties:
                _validate(instance[key], properties[key], registry, base_file, child, errors, depth + 1)
            else:
                extra = schema.get("additionalProperties", True)
                if extra is False:
                    errors.append({"path": child, "keyword": "additionalProperties", "message": "不允许的额外字段"})
                elif isinstance(extra, (dict, bool)):
                    _validate(instance[key], extra, registry, base_file, child, errors, depth + 1)
        if "minProperties" in schema and len(instance) < schema["minProperties"]:
            errors.append({"path": path, "keyword": "minProperties", "message": f"字段数少于 {schema['minProperties']}"})
        if "maxProperties" in schema and len(instance) > schema["maxProperties"]:
            errors.append({"path": path, "keyword": "maxProperties", "message": f"字段数多于 {schema['maxProperties']}"})
        for key, deps in schema.get("dependentRequired", {}).items():
            if key in instance:
                for dep in deps:
                    if dep not in instance:
                        errors.append(
                            {"path": path, "keyword": "dependentRequired", "message": f"{key} 存在时必须提供 {dep}"}
                        )

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append({"path": path, "keyword": "minItems", "message": f"元素数少于 {schema['minItems']}"})
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append({"path": path, "keyword": "maxItems", "message": f"元素数多于 {schema['maxItems']}"})
        if schema.get("uniqueItems"):
            seen = [canonical_json(item) for item in instance]
            if len(set(seen)) != len(seen):
                errors.append({"path": path, "keyword": "uniqueItems", "message": "元素必须唯一"})
        if "items" in schema:
            for idx, item in enumerate(instance):
                _validate(item, schema["items"], registry, base_file, f"{path}[{idx}]", errors, depth + 1)


# --------------------------------------------------------------------------- 交付包模型


class Package:
    """一个交付包目录的磁盘视图。"""

    def __init__(self, root: Path):
        self.root = Path(root)
        if not self.root.is_dir():
            raise ToolError(f"交付包目录不存在：{self.root}")
        self.files: dict[str, Path] = {}
        self.docs: dict[str, Any] = {}
        self.doc_kind: dict[str, str | None] = {}
        self.load_errors: dict[str, str] = {}
        self.manifest: Any = None
        self.manifest_bytes: bytes | None = None
        self.manifest_error: str | None = None
        self.receipts: dict[str, Any] = {}
        self.receipt_errors: dict[str, str] = {}
        self._digests: dict[str, tuple[str, int]] = {}
        self._load()

    def _load(self) -> None:
        for path in sorted(self.root.rglob("*")):
            if not path.is_file():
                continue
            rel_parts = path.relative_to(self.root).parts
            if any(part in SKIP_DIRS for part in rel_parts):
                continue
            rel = "/".join(rel_parts)
            if rel == MANIFEST_NAME:
                self.manifest_bytes = path.read_bytes()
                try:
                    self.manifest = json.loads(self.manifest_bytes.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    self.manifest_error = f"清单不是合法 JSON：{exc}"
                continue
            if rel.startswith(RECEIPT_DIR + "/"):
                try:
                    self.receipts[rel] = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                    self.receipt_errors[rel] = f"回执读不出：{exc}"
                continue
            self.files[rel] = path
            if rel.startswith(EVIDENCE_PREFIX):
                continue  # evidence/ 下的一切都是证据文件，不当阶段文档解析
            if rel.endswith(".json"):
                try:
                    doc = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                    self.load_errors[rel] = f"文档不是合法 JSON：{exc}"
                    continue
                if not isinstance(doc, dict):
                    self.load_errors[rel] = "文档顶层必须是对象"
                    continue
                self.docs[rel] = doc
                self.doc_kind[rel] = _kind_of(doc)

    def digest(self, rel: str) -> tuple[str, int]:
        if rel not in self._digests:
            path = self.files[rel]
            self._digests[rel] = (sha256_file(path), path.stat().st_size)
        return self._digests[rel]

    def docs_of(self, kind: str) -> list[tuple[str, Any]]:
        return [(rel, self.docs[rel]) for rel in sorted(self.docs) if self.doc_kind.get(rel) == kind]

    def first(self, kind: str) -> Any | None:
        found = self.docs_of(kind)
        return found[0][1] if found else None


def _kind_of(doc: dict) -> str | None:
    ref = doc.get("$schema")
    if not isinstance(ref, str):
        return None
    base = ref.rsplit("/", 1)[-1]
    for kind, filename in SCHEMA_FILES.items():
        if base == filename:
            return kind
    return None


# --------------------------------------------------------------------------- 证据等级


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _gate_executed(pkg: Package, ev: dict, where: str, problems: list[str]) -> None:
    produced = ev.get("produced_by")
    if not isinstance(produced, dict):
        problems.append(f"{where}: executed 及以上需要 produced_by{{tool,version,command,environment}}")
        return
    missing = [k for k in ("tool", "version", "command", "environment") if not _nonempty(produced.get(k))]
    if missing:
        problems.append(f"{where}: produced_by 缺少 {', '.join(missing)}")


def _gate_machine_checked(pkg: Package, ev: dict, where: str, problems: list[str]) -> None:
    mc = ev.get("machine_check")
    if not isinstance(mc, dict):
        problems.append(f"{where}: machine_checked 及以上需要 machine_check{{receipt_path,receipt_sha256,attestation}}")
        return
    receipt_path = mc.get("receipt_path")
    if not isinstance(receipt_path, str) or receipt_path not in pkg.files:
        problems.append(f"{where}: machine_check.receipt_path 指向的包内文件不存在（{receipt_path}）")
        return
    actual, _ = pkg.digest(receipt_path)
    if actual != mc.get("receipt_sha256"):
        problems.append(f"{where}: machine_check.receipt_sha256 与文件不符（登记 {mc.get('receipt_sha256')}，实际 {actual}）")


def _gate_reproduced(pkg: Package, ev: dict, where: str, problems: list[str]) -> None:
    rep = ev.get("reproduction")
    if not isinstance(rep, dict):
        problems.append(f"{where}: numerically_reproduced 及以上需要 reproduction{{input_path,input_sha256,output_sha256,tolerance,deterministic,command}}")
        return
    if rep.get("deterministic") is not True:
        problems.append(f"{where}: reproduction.deterministic 必须为 true")
    for key in ("tolerance", "command"):
        if not _nonempty(rep.get(key)):
            problems.append(f"{where}: reproduction.{key} 不能为空")
    for path_key, sha_key in (
        ("input_path", "input_sha256"),
        ("output_path", "output_sha256"),
        ("script_path", "script_sha256"),
    ):
        rel = rep.get(path_key)
        if rel is None:
            if path_key == "output_path":
                rel = ev.get("path")
                declared = rep.get("output_sha256")
                if isinstance(rel, str) and rel in pkg.files:
                    actual, _ = pkg.digest(rel)
                    if actual != declared:
                        problems.append(
                            f"{where}: reproduction.output_sha256 与证据文件不符（登记 {declared}，实际 {actual}）"
                        )
                    continue
            if path_key == "script_path":
                continue
            problems.append(f"{where}: reproduction.{path_key} 缺失")
            continue
        if not isinstance(rel, str) or rel not in pkg.files:
            problems.append(f"{where}: reproduction.{path_key} 指向的包内文件不存在（{rel}）")
            continue
        actual, _ = pkg.digest(rel)
        if actual != rep.get(sha_key):
            problems.append(
                f"{where}: reproduction.{sha_key} 与文件不符（登记 {rep.get(sha_key)}，实际 {actual}）"
            )


def _gate_external(pkg: Package, ev: dict, where: str, problems: list[str]) -> None:
    ext = ev.get("external_validation")
    if not isinstance(ext, dict):
        problems.append(f"{where}: externally_validated 需要 external_validation{{party,independent,reference,validated_at}}")
        return
    missing = [k for k in ("party", "reference", "validated_at") if not _nonempty(ext.get(k))]
    if missing:
        problems.append(f"{where}: external_validation 缺少 {', '.join(missing)}")
    if ext.get("independent") is not True:
        problems.append(f"{where}: external_validation.independent 必须为 true 才能声称 externally_validated")


_LEVEL_GATES = {
    "machine_checked": _gate_machine_checked,
    "numerically_reproduced": _gate_reproduced,
    "externally_validated": _gate_external,
}


def evidence_level(pkg: Package, ev: dict, where: str, problems: list[str]) -> str:
    """返回这条证据实际支持的等级；门槛不满足或触到上限时降级，并把原因记进 problems。

    门槛与 evidence-schema 的五级量表对齐，按「该等级自己的门槛」核验（不是逐级累积）：
      generated              可定位产物（path + sha256）
      executed               produced_by（工具 / 版本 / 命令 / 环境）
      machine_checked        machine_check（包内回执 + 哈希 + attestation）
      numerically_reproduced reproduction（输入输出哈希 + deterministic + 容差 + 命令）
      externally_validated   external_validation（独立方 + 来源 + 时间）
    上限：mock / self_computed_example 最高 executed；independent=false 最高 numerically_reproduced。
    """
    declared = ev.get("level")
    if declared not in LEVEL_INDEX:
        problems.append(f"{where}: 证据等级非法（{declared}）")
        return LEVELS[0]
    declared_idx = LEVEL_INDEX[declared]
    supported_idx = declared_idx

    if ev.get("mock") is True and declared_idx > LEVEL_INDEX["executed"]:
        problems.append(f"{where}: mock=true 的证据最高只能到 executed，却声明 {declared}")
        supported_idx = min(supported_idx, LEVEL_INDEX["executed"])
    mc = ev.get("machine_check")
    if isinstance(mc, dict) and mc.get("attestation") == "self_computed_example":
        if ev.get("mock") is not True:
            problems.append(f"{where}: attestation=self_computed_example 必须同时标 mock=true")
        supported_idx = min(supported_idx, LEVEL_INDEX["executed"])
    ext = ev.get("external_validation")
    if isinstance(ext, dict) and ext.get("independent") is False:
        if declared_idx > LEVEL_INDEX["numerically_reproduced"]:
            problems.append(
                f"{where}: independent=false 的外部验证最高只能到 numerically_reproduced，却声明 {declared}"
            )
        supported_idx = min(supported_idx, LEVEL_INDEX["numerically_reproduced"])

    if declared_idx >= LEVEL_INDEX["executed"]:
        before = len(problems)
        _gate_executed(pkg, ev, where, problems)
        if len(problems) > before:
            supported_idx = min(supported_idx, LEVEL_INDEX["generated"])

    gate = _LEVEL_GATES.get(declared)
    if gate is not None:
        before = len(problems)
        gate(pkg, ev, where, problems)
        if len(problems) > before:
            supported_idx = min(supported_idx, declared_idx - 1)

    return LEVELS[max(supported_idx, 0)]


def item_levels(pkg: Package, item: dict) -> tuple[str | None, list[str]]:
    """验收项的证据支持等级（取各证据的最高值）与问题列表。"""
    problems: list[str] = []
    best: int | None = None
    for ev in sorted(item.get("evidence", []) or [], key=lambda e: str(e.get("id", ""))):
        where = f"证据 {ev.get('id')}"
        level = evidence_level(pkg, ev, where, problems)
        idx = LEVEL_INDEX[level]
        best = idx if best is None else max(best, idx)
    return (LEVELS[best] if best is not None else None), problems


# --------------------------------------------------------------------------- 生成物构建


def build_manifest(pkg: Package) -> dict:
    charter = pkg.first("pilot-charter") or {}
    acceptance = pkg.first("acceptance-record") or {}
    files: list[dict] = []
    documents: list[dict] = []
    for rel in sorted(pkg.files):
        sha, size = pkg.digest(rel)
        kind = pkg.doc_kind.get(rel)
        role = "document" if rel in pkg.docs else ("evidence" if rel.startswith(EVIDENCE_PREFIX) else "other")
        files.append({"path": rel, "role": role, "kind": kind, "sha256": sha, "bytes": size})
        if role == "document" and kind in STAGE_KINDS:
            documents.append({"path": rel, "kind": kind, "id": pkg.docs[rel].get("id")})
    levels_items = []
    for item in sorted(acceptance.get("items", []) or [], key=lambda i: str(i.get("id", ""))):
        supported, _ = item_levels(pkg, item)
        levels_items.append(
            {
                "item_id": item.get("id"),
                "criterion_id": item.get("criterion_ref"),
                "status": item.get("status"),
                "required_level": item.get("required_level"),
                "supported_level": supported,
                "claimed_level": item.get("claimed_level"),
            }
        )
    return {
        "$schema": f"../../schema/{SCHEMA_FILES[MANIFEST_KIND]}",
        "schema": "delivery-os.package/1",
        "package_id": charter.get("package_id"),
        "title": charter.get("title"),
        "example": bool(charter.get("example")),
        "status": acceptance.get("status"),
        "tool": {"name": TOOL_NAME, "version": TOOL_VERSION},
        "total_files": len(files),
        "files": files,
        "documents": documents,
        "levels": {
            "package_claimed_level": acceptance.get("claimed_level"),
            "items": levels_items,
        },
        "not_verified": collect_not_verified(pkg),
        "generated_by": f"tools/{TOOL_NAME}.py seal（脚本生成，禁止手改）",
    }


def collect_not_verified(pkg: Package) -> list[dict]:
    charter = pkg.first("pilot-charter") or {}
    acceptance = pkg.first("acceptance-record") or {}
    handover = pkg.first("handover") or {}
    entries: list[dict] = []
    for nv in charter.get("not_verified", []) or []:
        entries.append(
            {
                "source": "charter",
                "ref": nv.get("id"),
                "reason": nv.get("reason"),
                "needed_to_verify": nv.get("needed_to_verify"),
                "owner": nv.get("owner"),
            }
        )
    for item in acceptance.get("items", []) or []:
        if item.get("status") == "not_verified":
            nv = item.get("not_verified") or {}
            entries.append(
                {
                    "source": "acceptance",
                    "ref": item.get("id"),
                    "reason": nv.get("reason"),
                    "needed_to_verify": nv.get("needed_to_verify"),
                    "owner": nv.get("owner"),
                }
            )
    for entry in handover.get("not_verified_handover", []) or []:
        entries.append(
            {
                "source": "handover",
                "ref": entry.get("ref"),
                "reason": entry.get("reason"),
                "needed_to_verify": entry.get("needed_to_verify"),
                "owner": entry.get("owner"),
            }
        )
    order = {"charter": 0, "acceptance": 1, "handover": 2}
    return sorted(entries, key=lambda e: (order.get(e["source"], 9), str(e["ref"])))


def build_acceptance_core(pkg: Package, registry: Registry) -> dict:
    charter = pkg.first("pilot-charter") or {}
    acceptance = pkg.first("acceptance-record") or {}
    criteria = []
    counts = {"pass": 0, "fail": 0, "not_verified": 0}
    not_verified_ids: list[str] = []
    for item in sorted(acceptance.get("items", []) or [], key=lambda i: str(i.get("id", ""))):
        supported, _ = item_levels(pkg, item)
        status = item.get("status")
        if status in counts:
            counts[status] += 1
        if status == "not_verified":
            not_verified_ids.append(str(item.get("id")))
        criteria.append(
            {
                "criterion_id": item.get("criterion_ref"),
                "item_id": item.get("id"),
                "status": status,
                "required_level": item.get("required_level"),
                "supported_level": supported,
                "claimed_level": item.get("claimed_level"),
                "evidence": [
                    {
                        "id": ev.get("id"),
                        "path": ev.get("path"),
                        "sha256": ev.get("sha256"),
                        "level": ev.get("level"),
                    }
                    for ev in sorted(item.get("evidence", []) or [], key=lambda e: str(e.get("id", "")))
                ],
            }
        )
    return {
        "receipt_id": "acceptance",
        "package_id": charter.get("package_id"),
        "charter_id": charter.get("id"),
        "acceptance_id": acceptance.get("id"),
        "status": acceptance.get("status"),
        "tool": TOOL_NAME,
        "tool_version": TOOL_VERSION,
        "schema_sha256": registry.schema_sha256(),
        "criteria": criteria,
        "counts": counts,
        "not_verified": sorted(not_verified_ids),
    }


def build_package_core(manifest: dict, manifest_sha256: str, acceptance_core_sha256: str) -> dict:
    return {
        "receipt_id": "package",
        "package_id": manifest.get("package_id"),
        "tool": TOOL_NAME,
        "tool_version": TOOL_VERSION,
        "manifest_sha256": manifest_sha256,
        "acceptance_receipt_core_sha256": acceptance_core_sha256,
        "total_files": manifest.get("total_files"),
        "files": [
            {"path": f["path"], "sha256": f["sha256"], "bytes": f["bytes"]} for f in manifest.get("files", [])
        ],
    }


def build_artifacts(pkg: Package, registry: Registry) -> dict:
    """重算全部生成物（清单 + 两份回执），返回 {相对路径: 字节}。"""
    manifest = build_manifest(pkg)
    manifest_bytes = dumps(manifest).encode("utf-8")
    acc_core = build_acceptance_core(pkg, registry)
    acc_core_sha = sha_obj(acc_core)
    acc_receipt = {**acc_core, "core_sha256": acc_core_sha}
    pkg_core = build_package_core(manifest, sha256_bytes(manifest_bytes), acc_core_sha)
    pkg_receipt = {**pkg_core, "core_sha256": sha_obj(pkg_core)}
    return {
        MANIFEST_NAME: manifest_bytes,
        ACCEPTANCE_RECEIPT: dumps(acc_receipt).encode("utf-8"),
        PACKAGE_RECEIPT: dumps(pkg_receipt).encode("utf-8"),
    }


# --------------------------------------------------------------------------- 校验


class Results:
    def __init__(self) -> None:
        self.checks: list[dict] = []

    def add(self, check_id: str, group: str, title: str, status: str, detail: str = "") -> None:
        self.checks.append(
            {"id": check_id, "group": group, "title": title, "status": status, "detail": detail}
        )

    def verdict(self, problems: Sequence[str]) -> str:
        return STATUS_FAIL if problems else STATUS_PASS


def _join(items: Iterable[str], limit: int = 6) -> str:
    items = list(items)
    if not items:
        return ""
    shown = items[:limit]
    tail = f"（共 {len(items)} 条）" if len(items) > limit else ""
    return "；".join(shown) + tail


def _known_ids(pkg: Package) -> set[str]:
    ids: set[str] = set()

    def add(values: Any) -> None:
        for value in values or []:
            if isinstance(value, str):
                ids.add(value)

    charter = pkg.first("pilot-charter") or {}
    for key in ("acceptance_criteria", "inputs", "outputs", "risks", "exit_conditions", "rollback_conditions", "not_verified"):
        add([entry.get("id") for entry in charter.get(key, []) or [] if isinstance(entry, dict)])
    for _, doc in pkg.docs_of("milestone"):
        ids.add(str(doc.get("id")))
    acceptance = pkg.first("acceptance-record") or {}
    for item in acceptance.get("items", []) or []:
        ids.add(str(item.get("id")))
        add([ev.get("id") for ev in item.get("evidence", []) or []])
    handover = pkg.first("handover") or {}
    for key in ("operations", "rollback_conditions"):
        add([entry.get("id") for entry in handover.get(key, []) or [] if isinstance(entry, dict)])
    change_log = pkg.first("change-log") or {}
    add([entry.get("id") for entry in change_log.get("entries", []) or []])
    return ids


def check_package(
    pkg: Package,
    registry: Registry,
    *,
    manifest: Any = None,
    manifest_bytes: bytes | None = None,
    receipts: dict[str, Any] | None = None,
    receipt_errors: dict[str, str] | None = None,
) -> dict:
    """对交付包跑全部校验，返回报告（确定性：无时间戳）。"""
    if manifest is None and manifest_bytes is None:
        manifest, manifest_bytes = pkg.manifest, pkg.manifest_bytes
    if receipts is None:
        receipts = pkg.receipts
    if receipt_errors is None:
        receipt_errors = pkg.receipt_errors

    R = Results()
    charter = pkg.first("pilot-charter")
    acceptance = pkg.first("acceptance-record")
    change_log = pkg.first("change-log")
    handover = pkg.first("handover")
    milestones = [doc for _, doc in pkg.docs_of("milestone")]

    # ---- PKG：完整性 -------------------------------------------------------
    present_kinds = {kind for kind in STAGE_KINDS if pkg.docs_of(kind)}
    missing_kinds = [kind for kind in STAGE_KINDS if kind not in present_kinds]
    R.add(
        "PKG-STAGES",
        "package",
        "五类阶段文档齐全",
        STATUS_FAIL if missing_kinds else STATUS_PASS,
        f"缺少：{', '.join(missing_kinds)}" if missing_kinds else "charter / milestone / acceptance / change-log / handover 均存在",
    )

    manifest_problems: list[str] = []
    if manifest is None:
        manifest_problems.append("缺少 package.json（先跑 seal 生成）")
    else:
        schema = registry.load(SCHEMA_FILES[MANIFEST_KIND])
        for err in validate(manifest, schema, registry, SCHEMA_FILES[MANIFEST_KIND]):
            manifest_problems.append(f"{err['path']}: {err['message']}")
        expected_manifest = build_manifest(pkg)
        for key in ("package_id", "title", "example", "status", "total_files", "files", "documents", "levels", "not_verified"):
            if canonical_json(manifest.get(key)) != canonical_json(expected_manifest.get(key)):
                manifest_problems.append(f"清单字段 {key} 与重算结果不一致（禁止手改，请重跑 seal）")
    R.add(
        "PKG-MANIFEST",
        "package",
        "交付包清单存在、通过 schema 且与重算一致",
        R.verdict(manifest_problems),
        _join(manifest_problems) or "清单与重算结果逐字段一致",
    )

    file_problems: list[str] = []
    listed: set[str] = set()
    if isinstance(manifest, dict):
        for entry in manifest.get("files", []) or []:
            rel = entry.get("path")
            if not isinstance(rel, str) or rel not in pkg.files:
                file_problems.append(f"清单登记的文件不存在：{rel}")
                continue
            listed.add(rel)
            actual_sha, actual_size = pkg.digest(rel)
            if actual_sha != entry.get("sha256"):
                file_problems.append(f"{rel}: sha256 不符（登记 {entry.get('sha256')}，实际 {actual_sha}）")
            if actual_size != entry.get("bytes"):
                file_problems.append(f"{rel}: bytes 不符（登记 {entry.get('bytes')}，实际 {actual_size}）")
    R.add(
        "PKG-FILES",
        "package",
        "清单登记的文件全部存在且哈希/字节数一致",
        R.verdict(file_problems),
        _join(file_problems) or "全部文件哈希一致",
    )

    unlisted = sorted(set(pkg.files) - listed) if isinstance(manifest, dict) else sorted(pkg.files)
    R.add(
        "PKG-UNLISTED",
        "package",
        "包内没有未登记的文件",
        STATUS_FAIL if unlisted else STATUS_PASS,
        _join([f"未登记：{rel}" for rel in unlisted]) or "包内文件全部登记在清单里",
    )

    receipt_problems: list[str] = []
    for name in (ACCEPTANCE_RECEIPT, PACKAGE_RECEIPT):
        if name not in receipts:
            receipt_problems.append(f"缺少回执 {name}")
        elif not isinstance(receipts[name], dict) or "core_sha256" not in receipts[name]:
            receipt_problems.append(f"{name}: 不是带 core_sha256 的回执对象")
    for name, message in sorted(receipt_errors.items()):
        receipt_problems.append(f"{name}: {message}")
    R.add(
        "PKG-RECEIPTS",
        "package",
        "两份回执（验收 / 交付包）存在",
        R.verdict(receipt_problems),
        _join(receipt_problems) or "acceptance.receipt.json 与 package.receipt.json 均存在",
    )

    # ---- SCH：结构 ---------------------------------------------------------
    for rel in sorted(pkg.docs):
        kind = pkg.doc_kind.get(rel)
        if rel in pkg.load_errors:
            R.add(f"SCH:{rel}", "schema", f"文档结构校验：{rel}", STATUS_FAIL, pkg.load_errors[rel])
            continue
        if kind is None:
            R.add(f"SCH:{rel}", "schema", f"文档结构校验：{rel}", STATUS_FAIL, "缺少可识别的 $schema")
            continue
        schema_file = SCHEMA_FILES[kind]
        errors = validate(pkg.docs[rel], registry.load(schema_file), registry, schema_file)
        R.add(
            f"SCH:{rel}",
            "schema",
            f"文档结构校验：{rel}",
            R.verdict([f"{e['path']}: {e['message']}" for e in errors]),
            _join([f"{e['path']}: {e['message']}" for e in errors]) or f"符合 {schema_file}",
        )
    for rel in sorted(pkg.load_errors):
        if rel not in pkg.docs:
            R.add(f"SCH:{rel}", "schema", f"文档结构校验：{rel}", STATUS_FAIL, pkg.load_errors[rel])

    # ---- XREF：交叉引用 ----------------------------------------------------
    known = _known_ids(pkg)
    id_problems: list[str] = []
    if charter is None:
        id_problems.append("缺少 pilot-charter，无法核对 package_id / charter_ref")
    else:
        charter_id = charter.get("id")
        package_id = charter.get("package_id")
        for kind in ("milestone", "acceptance-record", "change-log", "handover"):
            for rel, doc in pkg.docs_of(kind):
                if doc.get("charter_ref") != charter_id:
                    id_problems.append(f"{rel}: charter_ref 应为 {charter_id}")
                if kind != "milestone" and doc.get("package_id") != package_id:
                    id_problems.append(f"{rel}: package_id 应为 {package_id}")
        if handover is not None and acceptance is not None:
            if handover.get("acceptance_ref") != acceptance.get("id"):
                id_problems.append(f"handover.acceptance_ref 应为 {acceptance.get('id')}")
        if isinstance(manifest, dict) and manifest.get("package_id") != package_id:
            id_problems.append("清单 package_id 与 charter 不一致")
    R.add(
        "XREF-IDS",
        "crossref",
        "package_id / charter_ref / acceptance_ref 跨文档一致",
        R.verdict(id_problems),
        _join(id_problems) or "跨文档标识一致",
    )

    criterion_ids: list[str] = []
    if charter is not None:
        criterion_ids = [c.get("id") for c in charter.get("acceptance_criteria", []) or []]
    item_by_id: dict[str, dict] = {}
    if acceptance is not None:
        item_by_id = {str(item.get("id")): item for item in acceptance.get("items", []) or []}
    criteria_problems: list[str] = []
    if charter is None or acceptance is None:
        criteria_problems.append("缺少 charter 或 acceptance-record，无法核对判据覆盖")
    else:
        covered = {str(item.get("criterion_ref")) for item in acceptance.get("items", []) or []}
        for cid in criterion_ids:
            if str(cid) not in covered:
                criteria_problems.append(f"判据 {cid} 没有对应的验收项")
        for cid in sorted(covered - {str(c) for c in criterion_ids}):
            criteria_problems.append(f"验收项引用了不存在的判据 {cid}")
        if len(item_by_id) != len(acceptance.get("items", []) or []):
            criteria_problems.append("验收项 id 重复")
    R.add(
        "XREF-CRITERIA",
        "crossref",
        "需求确认的每条验收标准都有验收结论",
        R.verdict(criteria_problems),
        _join(criteria_problems) or f"{len(criterion_ids)} 条判据全部有验收项",
    )

    milestone_problems: list[str] = []
    milestone_ids = [str(doc.get("id")) for doc in milestones]
    if len(set(milestone_ids)) != len(milestone_ids):
        milestone_problems.append("里程碑 id 重复")
    criterion_by_id = {
        str(c.get("id")): c for c in (charter or {}).get("acceptance_criteria", []) or [] if isinstance(c, dict)
    }
    covered_by_milestone: set[str] = set()
    for doc in milestones:
        for entry in doc.get("acceptance_refs", []) or []:
            ref = entry.get("criterion_ref") if isinstance(entry, dict) else entry
            level = entry.get("required_level") if isinstance(entry, dict) else None
            if str(ref) not in criterion_by_id:
                milestone_problems.append(f"里程碑 {doc.get('id')} 引用了不存在的判据 {ref}")
            elif level is not None and criterion_by_id[str(ref)].get("required_level") != level:
                milestone_problems.append(
                    f"里程碑 {doc.get('id')} 对判据 {ref} 声明的等级 {level} 与 charter 的 "
                    f"{criterion_by_id[str(ref)].get('required_level')} 不一致"
                )
            covered_by_milestone.add(str(ref))
        for dep in doc.get("depends_on", []) or []:
            if str(dep) not in milestone_ids:
                milestone_problems.append(f"里程碑 {doc.get('id')} 的 depends_on 指向不存在的里程碑 {dep}")
    for cid in criterion_ids:
        if str(cid) not in covered_by_milestone:
            milestone_problems.append(f"判据 {cid} 没有任何里程碑负责")
    for item in item_by_id.values():
        ref = item.get("milestone_ref")
        if ref is not None and str(ref) not in milestone_ids:
            milestone_problems.append(f"验收项 {item.get('id')} 的 milestone_ref 指向不存在的里程碑 {ref}")
    R.add(
        "XREF-MILESTONES",
        "crossref",
        "里程碑与判据、验收项互相可解析",
        R.verdict(milestone_problems),
        _join(milestone_problems) or f"{len(milestones)} 个里程碑引用全部可解析",
    )

    change_problems: list[str] = []
    if change_log is None:
        change_problems.append("缺少 change-log")
    else:
        entries = change_log.get("entries", []) or []
        seqs = [entry.get("seq") for entry in entries]
        if any(not isinstance(s, int) for s in seqs) or any(
            seqs[i] >= seqs[i + 1] for i in range(len(seqs) - 1)
        ):
            change_problems.append(f"seq 必须严格递增：{seqs}")
        dates = [str(entry.get("at")) for entry in entries]
        if any(dates[i] > dates[i + 1] for i in range(len(dates) - 1)):
            change_problems.append("变更日期不得倒退（只追加）")
        entry_ids = [str(entry.get("id")) for entry in entries]
        if len(set(entry_ids)) != len(entry_ids):
            change_problems.append("变更条目 id 重复")
        charter_change_refs = {str(x) for x in (charter or {}).get("change_refs", []) or []}
        for entry in entries:
            for ref in entry.get("affects", []) or []:
                if str(ref) not in known:
                    change_problems.append(f"变更 {entry.get('id')} 的 affects 指向未知对象 {ref}")
                elif str(ref) in {str(c) for c in criterion_ids} and str(entry.get("id")) not in charter_change_refs:
                    change_problems.append(
                        f"变更 {entry.get('id')} 改动了判据 {ref}，但 charter.change_refs 未回指"
                    )
            nv_refs = [str(x) for x in entry.get("not_verified_refs", []) or []]
            for ref in nv_refs:
                if ref not in known:
                    change_problems.append(f"变更 {entry.get('id')} 的 not_verified_refs 指向未知对象 {ref}")
            if entry.get("evidence_level_impact") == "downgrade" and not nv_refs:
                change_problems.append(f"变更 {entry.get('id')} 是降级变更，必须用 not_verified_refs 点名未验证项")
        for ref in sorted(charter_change_refs - set(entry_ids)):
            change_problems.append(f"charter.change_refs 指向不存在的变更条目 {ref}")
    R.add(
        "XREF-CHANGELOG",
        "crossref",
        "变更记录只追加、引用可解析、改判据必须回指 charter",
        R.verdict(change_problems),
        _join(change_problems) or "变更记录顺序与引用一致",
    )

    handover_problems: list[str] = []
    if handover is None:
        handover_problems.append("缺少 handover")
    else:
        handover_items = {str(x) for x in handover.get("acceptance_refs", []) or []}
        for item_id in sorted(set(item_by_id) - handover_items):
            handover_problems.append(f"验收项 {item_id} 未出现在交接记录里")
        for ref in sorted(handover_items - set(item_by_id)):
            handover_problems.append(f"交接记录引用了不存在的验收项 {ref}")
        handover_milestones = {str(x) for x in handover.get("milestone_refs", []) or []}
        for doc in milestones:
            if doc.get("status") != "rolled_back" and str(doc.get("id")) not in handover_milestones:
                handover_problems.append(f"里程碑 {doc.get('id')} 未交接")
        for ref in sorted(handover_milestones - set(milestone_ids)):
            handover_problems.append(f"交接记录引用了不存在的里程碑 {ref}")
    R.add(
        "XREF-HANDOVER",
        "crossref",
        "交接记录覆盖全部验收项与未回滚的里程碑",
        R.verdict(handover_problems),
        _join(handover_problems) or "交接覆盖完整",
    )

    # ---- ACC：验收项与证据 -------------------------------------------------
    referenced_evidence: set[str] = set()
    item_level_rows: list[dict] = []
    machine_receipts: list[tuple[str, str, Any]] = []
    for item_id in sorted(item_by_id):
        item = item_by_id[item_id]
        status = item.get("status")
        evidence = sorted(item.get("evidence", []) or [], key=lambda e: str(e.get("id", "")))

        ev_problems: list[str] = []
        if status == "pass" and not evidence:
            ev_problems.append("状态为 pass 却没有证据（缺证据必须失败）")
        for ev in evidence:
            where = f"证据 {ev.get('id')}"
            rel = ev.get("path")
            if not isinstance(rel, str) or not rel.startswith(EVIDENCE_PREFIX):
                ev_problems.append(f"{where}: 证据必须放在 {EVIDENCE_PREFIX} 下（{rel}）")
            elif rel not in pkg.files:
                ev_problems.append(f"{where}: 文件不存在（{rel}）")
            else:
                referenced_evidence.add(rel)
                actual_sha, actual_size = pkg.digest(rel)
                if actual_sha != ev.get("sha256"):
                    ev_problems.append(f"{where}: sha256 不符（登记 {ev.get('sha256')}，实际 {actual_sha}）")
                if actual_size != ev.get("bytes"):
                    ev_problems.append(f"{where}: bytes 不符（登记 {ev.get('bytes')}，实际 {actual_size}）")
            mc = ev.get("machine_check")
            if isinstance(mc, dict) and isinstance(mc.get("receipt_path"), str):
                referenced_evidence.add(mc["receipt_path"])
                if mc["receipt_path"] in pkg.files:
                    machine_receipts.append((f"{where}", mc["receipt_path"], pkg.files[mc["receipt_path"]]))
            rep = ev.get("reproduction")
            if isinstance(rep, dict):
                for key in ("input_path", "output_path", "script_path"):
                    if isinstance(rep.get(key), str):
                        referenced_evidence.add(rep[key])
        R.add(
            f"ACC:{item_id}:EVIDENCE",
            "acceptance",
            f"验收项 {item_id} 的证据完整（存在 + 哈希一致）",
            R.verdict(ev_problems),
            _join(ev_problems) or f"{len(evidence)} 条证据全部可核",
        )

        supported, level_problems = item_levels(pkg, item)
        required = item.get("required_level")
        claimed = item.get("claimed_level")
        if charter is not None:
            criterion = next(
                (c for c in charter.get("acceptance_criteria", []) or [] if str(c.get("id")) == str(item.get("criterion_ref"))),
                None,
            )
            if criterion is not None and criterion.get("required_level") != required:
                level_problems.append(
                    f"required_level 与 charter 判据不一致（判据 {criterion.get('required_level')}，验收项 {required}）"
                )
        if status == "pass":
            if supported is None:
                level_problems.append("没有可用证据，无法支持任何等级")
            else:
                if required in LEVEL_INDEX and LEVEL_INDEX[supported] < LEVEL_INDEX[required]:
                    level_problems.append(f"证据只支持到 {supported}，低于判据要求的 {required}")
                if claimed is not None and LEVEL_INDEX[claimed] > LEVEL_INDEX[supported]:
                    level_problems.append(f"声称 {claimed} 高于证据支持的 {supported}（越级）")
                if claimed is None:
                    level_problems.append("pass 状态必须写明 claimed_level")
        else:
            if claimed is not None:
                level_problems.append(f"状态为 {status} 时不得声称证据等级（claimed_level 必须为 null）")
        R.add(
            f"ACC:{item_id}:LEVEL",
            "acceptance",
            f"验收项 {item_id} 的证据等级门槛与越级检查",
            R.verdict(level_problems),
            _join(level_problems) or f"证据支持 {supported}，声称 {claimed}，判据要求 {required}",
        )

        status_problems: list[str] = []
        status_detail = f"状态 {status}"
        if status == "pass":
            if not _nonempty(item.get("decided_at")):
                status_problems.append("pass 必须记录 decided_at")
            if not isinstance(item.get("reviewer"), dict):
                status_problems.append("pass 必须记录 reviewer（验收签字责任人）")
        elif status == "fail":
            status_detail = f"状态 fail：{item.get('failure_note')}"
        elif status == "not_verified":
            nv = item.get("not_verified") or {}
            status_detail = f"未验证：{nv.get('reason')}"
        R.add(
            f"ACC:{item_id}:STATUS",
            "acceptance",
            f"验收项 {item_id} 的状态要件",
            STATUS_NOT_VERIFIED if (status == "not_verified" and not status_problems) else R.verdict(status_problems),
            _join(status_problems) or status_detail,
        )

        item_level_rows.append(
            {
                "item_id": item_id,
                "criterion_id": item.get("criterion_ref"),
                "status": status,
                "required_level": required,
                "supported_level": supported,
                "claimed_level": claimed,
            }
        )

    orphan = sorted(
        rel for rel in pkg.files if rel.startswith(EVIDENCE_PREFIX) and rel not in referenced_evidence
    )
    R.add(
        "PKG-ORPHAN-EVIDENCE",
        "acceptance",
        "evidence/ 下没有未被任何验收项引用的文件",
        STATUS_NOT_VERIFIED if orphan else STATUS_PASS,
        _join([f"未被引用：{rel}" for rel in orphan]) or "证据全部被引用",
    )

    # ---- LVL：包级声称与交付门 ---------------------------------------------
    package_status = acceptance.get("status") if acceptance is not None else None
    claimed_package_level = acceptance.get("claimed_level") if acceptance is not None else None
    pass_levels = [
        LEVEL_INDEX[row["supported_level"]]
        for row in item_level_rows
        if row["status"] == "pass" and row["supported_level"] in LEVEL_INDEX
    ]
    claim_problems: list[str] = []
    if acceptance is None:
        claim_problems.append("缺少 acceptance-record")
    elif package_status == "delivered":
        if claimed_package_level is None:
            claim_problems.append("delivered 必须写明包级 claimed_level")
        elif pass_levels and LEVEL_INDEX[claimed_package_level] > min(pass_levels):
            claim_problems.append(
                f"包级声称 {claimed_package_level} 高于最弱验收项支持的 {LEVELS[min(pass_levels)]}（越级）"
            )
    elif claimed_package_level is not None:
        claim_problems.append(f"状态为 {package_status} 时包级 claimed_level 必须为 null")
    R.add(
        "LVL-PACKAGE-CLAIM",
        "level",
        "包级声称等级不高于最弱验收项",
        R.verdict(claim_problems),
        _join(claim_problems) or f"状态 {package_status}，包级声称 {claimed_package_level}",
    )

    gate_problems: list[str] = []
    if package_status == "delivered":
        if charter is not None and charter.get("status") != "frozen":
            gate_problems.append("charter 未冻结（status 必须为 frozen）")
        for row in item_level_rows:
            if row["status"] != "pass":
                gate_problems.append(f"验收项 {row['item_id']} 状态为 {row['status']}，不得标 delivered")
        if acceptance is not None and not (acceptance.get("signoff") or []):
            gate_problems.append("验收记录缺少签字")
        if handover is not None and not (handover.get("signoff") or []):
            gate_problems.append("交接记录缺少签字")
    R.add(
        "LVL-DELIVERED-GATE",
        "level",
        "delivered 状态的门槛（全部 pass + 冻结 + 签字）",
        R.verdict(gate_problems),
        _join(gate_problems) or ("未标 delivered，无需门槛" if package_status != "delivered" else "delivered 门槛满足"),
    )

    carried_problems: list[str] = []
    if handover is not None:
        carried = {str(entry.get("acceptance_item_ref")): entry.get("level") for entry in handover.get("carried_levels", []) or []}
        for item_id, item in item_by_id.items():
            if item_id not in carried:
                carried_problems.append(f"交接记录缺少验收项 {item_id} 的等级")
                continue
            if carried[item_id] != item.get("claimed_level"):
                carried_problems.append(
                    f"验收项 {item_id} 交接等级 {carried[item_id]} 与验收记录 {item.get('claimed_level')} 不一致"
                )
        for ref in sorted(set(carried) - set(item_by_id)):
            carried_problems.append(f"交接记录 carried_levels 引用了不存在的验收项 {ref}")
    R.add(
        "LVL-HANDOVER-CARRIED",
        "level",
        "交接带走的等级与验收记录逐项一致（不得在交接时升级）",
        R.verdict(carried_problems),
        _join(carried_problems) or "交接等级与验收记录一致",
    )

    # ---- RCPT：回执可复算 --------------------------------------------------
    acc_receipt = receipts.get(ACCEPTANCE_RECEIPT)
    pkg_receipt = receipts.get(PACKAGE_RECEIPT)

    def receipt_hash_check(name: str, receipt: Any) -> list[str]:
        if not isinstance(receipt, dict) or "core_sha256" not in receipt:
            return [f"{name}: 回执缺失或无 core_sha256"]
        actual = sha_obj(core_of(receipt))
        if actual != receipt["core_sha256"]:
            return [f"{name}: core_sha256 不可复算（回执 {receipt['core_sha256']}，重算 {actual}）"]
        return []

    def drift_check(name: str, receipt: Any, expected_core: dict) -> list[str]:
        if not isinstance(receipt, dict):
            return [f"{name}: 回执缺失"]
        claimed = core_of(receipt)
        if canonical_json(claimed) != canonical_json(expected_core):
            diff = sorted(
                key
                for key in set(claimed) | set(expected_core)
                if canonical_json(claimed.get(key)) != canonical_json(expected_core.get(key))
            )
            return [f"{name}: 回执内容与包内现状不一致（漂移字段：{', '.join(diff)}），请重跑 seal"]
        return []

    acc_hash_problems = receipt_hash_check(ACCEPTANCE_RECEIPT, acc_receipt)
    R.add(
        "RCPT-ACCEPTANCE-HASH",
        "receipt",
        "验收回执 core_sha256 可重算（防篡改）",
        R.verdict(acc_hash_problems),
        _join(acc_hash_problems) or "回执哈希可重算",
    )

    expected_acc_core = build_acceptance_core(pkg, registry)
    acc_drift_problems = drift_check(ACCEPTANCE_RECEIPT, acc_receipt, expected_acc_core)
    R.add(
        "RCPT-ACCEPTANCE-DRIFT",
        "receipt",
        "验收回执与包内现状一致（无漂移）",
        R.verdict(acc_drift_problems),
        _join(acc_drift_problems) or "回执与包内文档、证据、schema 版本一致",
    )

    pkg_hash_problems = receipt_hash_check(PACKAGE_RECEIPT, pkg_receipt)
    R.add(
        "RCPT-PACKAGE-HASH",
        "receipt",
        "交付包回执 core_sha256 可重算（防篡改）",
        R.verdict(pkg_hash_problems),
        _join(pkg_hash_problems) or "回执哈希可重算",
    )

    pkg_drift: list[str] = []
    if isinstance(manifest, dict) and manifest_bytes is not None:
        expected_pkg_core = build_package_core(
            manifest, sha256_bytes(manifest_bytes), sha_obj(expected_acc_core)
        )
        pkg_drift = drift_check(PACKAGE_RECEIPT, pkg_receipt, expected_pkg_core)
    else:
        pkg_drift = ["缺少清单，无法重算交付包回执"]
    R.add(
        "RCPT-PACKAGE-DRIFT",
        "receipt",
        "交付包回执与清单、验收回执一致（无漂移）",
        R.verdict(pkg_drift),
        _join(pkg_drift) or "交付包回执与清单哈希、验收回执哈希一致",
    )

    evidence_receipt_problems: list[str] = []
    for where, rel, path in sorted(machine_receipts, key=lambda t: (t[1], t[0])):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            evidence_receipt_problems.append(f"{where}: 机器回执 {rel} 读不出（{exc}）")
            continue
        if not isinstance(payload, dict) or "core_sha256" not in payload:
            evidence_receipt_problems.append(f"{where}: 机器回执 {rel} 缺少 core_sha256")
            continue
        actual = sha_obj(core_of(payload))
        if actual != payload["core_sha256"]:
            evidence_receipt_problems.append(
                f"{where}: 机器回执 {rel} 不可复算（回执 {payload['core_sha256']}，重算 {actual}）"
            )
    R.add(
        "RCPT-EVIDENCE",
        "receipt",
        "证据引用的机器回执可重算",
        R.verdict(evidence_receipt_problems),
        _join(evidence_receipt_problems) or f"{len(machine_receipts)} 份机器回执全部可重算",
    )

    # ---- BND：边界 ---------------------------------------------------------
    example_problems: list[str] = []
    is_example = bool((charter or {}).get("example"))
    if is_example:
        for rel in sorted(pkg.docs):
            doc = pkg.docs[rel]
            if doc.get("example") is not True:
                example_problems.append(f"{rel}: 样例包内每份文档都必须标 example=true")
            if not _nonempty(doc.get("example_note")):
                example_problems.append(f"{rel}: 样例文档必须写 example_note")
        scenario = (charter or {}).get("scenario") or {}
        if scenario.get("client") is not None:
            example_problems.append("样例包不得填写客户")
        if scenario.get("contract_ref") is not None:
            example_problems.append("样例包不得填写合同引用")
        if package_status == "delivered":
            example_problems.append("样例包不得标为 delivered")
        for item in item_by_id.values():
            for ev in item.get("evidence", []) or []:
                if ev.get("example") is not True:
                    example_problems.append(f"证据 {ev.get('id')} 必须标 example=true")
        for doc in (acceptance, handover):
            if isinstance(doc, dict):
                for sign in doc.get("signoff", []) or []:
                    if sign.get("example") is not True:
                        example_problems.append(f"签字「{sign.get('role')}」必须标 example=true")
        if isinstance(manifest, dict) and manifest.get("example") is not True:
            example_problems.append("清单 example 必须为 true")
    R.add(
        "BND-EXAMPLE",
        "boundary",
        "样例包边界（example 标记齐全、无客户/合同、不得标已交付）",
        R.verdict(example_problems),
        _join(example_problems) or ("样例标记齐全" if is_example else "非样例包，跳过"),
    )

    nv_problems: list[str] = []
    nv_rows: list[dict] = []
    handover_nv_refs = {
        str(entry.get("ref")) for entry in (handover or {}).get("not_verified_handover", []) or []
    }
    for ref in sorted(handover_nv_refs):
        if ref not in known:
            nv_problems.append(f"交接的未验证项 {ref} 指向未知对象")
    for item_id in sorted(item_by_id):
        item = item_by_id[item_id]
        if item.get("status") != "not_verified":
            continue
        nv = item.get("not_verified") or {}
        nv_rows.append(
            {
                "source": "acceptance",
                "ref": item_id,
                "reason": nv.get("reason"),
                "needed_to_verify": nv.get("needed_to_verify"),
                "owner": nv.get("owner"),
            }
        )
        if item_id not in handover_nv_refs:
            nv_problems.append(f"未验证验收项 {item_id} 没有移交到交接记录")
    for nv in (charter or {}).get("not_verified", []) or []:
        nv_id = str(nv.get("id"))
        nv_rows.append(
            {
                "source": "charter",
                "ref": nv_id,
                "reason": nv.get("reason"),
                "needed_to_verify": nv.get("needed_to_verify"),
                "owner": nv.get("owner"),
            }
        )
        if nv_id not in handover_nv_refs:
            nv_problems.append(f"charter 未验证项 {nv_id} 没有移交到交接记录")
        ref = nv.get("ref")
        if ref is not None and str(ref) not in known:
            nv_problems.append(f"charter 未验证项 {nv_id} 的 ref 指向未知对象 {ref}")
    if isinstance(manifest, dict):
        registered = {(str(e.get("source")), str(e.get("ref"))) for e in manifest.get("not_verified", []) or []}
        expected = collect_not_verified(pkg)
        for entry in expected:
            if (str(entry["source"]), str(entry["ref"])) not in registered:
                nv_problems.append(f"清单缺少未验证项 {entry['source']}:{entry['ref']}")
    R.add(
        "BND-NOT-VERIFIED",
        "boundary",
        "未验证项在 charter / 验收 / 交接 / 清单四处一致",
        R.verdict(nv_problems),
        _join(nv_problems) or f"{len(nv_rows)} 条未验证项全部登记并移交",
    )
    for row in sorted(nv_rows, key=lambda r: (r["source"], str(r["ref"]))):
        R.add(
            f"NV:{row['ref']}",
            "boundary",
            f"未验证项 {row['ref']}（{row['source']}）",
            STATUS_NOT_VERIFIED,
            f"{row.get('reason')}｜解除条件：{row.get('needed_to_verify')}",
        )

    # ---- 报告 --------------------------------------------------------------
    counts = {STATUS_PASS: 0, STATUS_FAIL: 0, STATUS_NOT_VERIFIED: 0}
    for check in R.checks:
        counts[check["status"]] = counts.get(check["status"], 0) + 1
    verdict = STATUS_FAIL if counts[STATUS_FAIL] else STATUS_PASS

    try:
        rel_root = pkg.root.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        rel_root = pkg.root.name

    return {
        "tool": TOOL_NAME,
        "tool_version": TOOL_VERSION,
        "package": {
            "id": (charter or {}).get("package_id"),
            "name": pkg.root.name,
            "path": rel_root,
            "title": (charter or {}).get("title"),
            "status": package_status,
            "example": is_example,
        },
        "summary": {
            STATUS_PASS: counts[STATUS_PASS],
            STATUS_FAIL: counts[STATUS_FAIL],
            STATUS_NOT_VERIFIED: counts[STATUS_NOT_VERIFIED],
            "total": len(R.checks),
            "verdict": verdict,
        },
        "checks": R.checks,
        "levels": {
            "package_claimed_level": claimed_package_level,
            "items": item_level_rows,
        },
        "not_verified": collect_not_verified(pkg),
        "receipts": {
            "manifest_sha256": sha256_bytes(manifest_bytes) if manifest_bytes is not None else None,
            "acceptance_core_sha256": acc_receipt.get("core_sha256") if isinstance(acc_receipt, dict) else None,
            "package_core_sha256": pkg_receipt.get("core_sha256") if isinstance(pkg_receipt, dict) else None,
        },
    }


def render_markdown(report: dict) -> str:
    pkg = report["package"]
    summary = report["summary"]
    lines = [
        f"# 交付包校验报告 · {pkg['id']}",
        "",
        f"> 本文件由 `tools/{TOOL_NAME}.py seal` 生成，禁止手改。",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
        f"| 交付包 | `{pkg['path']}` |",
        f"| 标题 | {pkg['title']} |",
        f"| 状态 | {pkg['status']} |",
        f"| 样例 | {str(pkg['example']).lower()} |",
        f"| 结论 | {summary['verdict']} |",
        "",
        "## 汇总",
        "",
        "| 状态 | 数量 |",
        "| --- | --- |",
        f"| PASS | {summary[STATUS_PASS]} |",
        f"| FAIL | {summary[STATUS_FAIL]} |",
        f"| NOT_VERIFIED | {summary[STATUS_NOT_VERIFIED]} |",
        f"| 合计 | {summary['total']} |",
        "",
        "## 校验项",
        "",
        "| 编号 | 分组 | 校验项 | 状态 | 说明 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for check in report["checks"]:
        detail = str(check["detail"]).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| `{check['id']}` | {check['group']} | {check['title']} | {check['status']} | {detail} |")
    lines += [
        "",
        "## 验收项与证据等级",
        "",
        "| 验收项 | 判据 | 状态 | 判据要求 | 证据支持 | 声称 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in report["levels"]["items"]:
        lines.append(
            f"| {row['item_id']} | {row['criterion_id']} | {row['status']} | {row['required_level']} | "
            f"{row['supported_level']} | {row['claimed_level']} |"
        )
    lines += [
        "",
        f"包级声称等级：{report['levels']['package_claimed_level']}",
        "",
        "## 未验证项",
        "",
        "| 来源 | 编号 | 原因 | 解除条件 | 责任人 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for entry in report["not_verified"]:
        owner = entry.get("owner") or {}
        owner_text = f"{owner.get('role')} / {owner.get('name')}"
        reason = str(entry.get("reason")).replace("|", "\\|")
        needed = str(entry.get("needed_to_verify")).replace("|", "\\|")
        lines.append(f"| {entry['source']} | {entry['ref']} | {reason} | {needed} | {owner_text} |")
    lines += [
        "",
        "## 回执",
        "",
        "| 回执 | core_sha256 |",
        "| --- | --- |",
        f"| 清单 package.json | {report['receipts']['manifest_sha256']} |",
        f"| 验收回执 | {report['receipts']['acceptance_core_sha256']} |",
        f"| 交付包回执 | {report['receipts']['package_core_sha256']} |",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------- 命令


def _load_registry(schema_dir: Path) -> Registry:
    return Registry(schema_dir)


def _report_paths(report_dir: Path, pkg: Package) -> tuple[Path, Path]:
    return report_dir / f"{pkg.root.name}.report.json", report_dir / f"{pkg.root.name}.report.md"


def cmd_check(args: argparse.Namespace) -> int:
    registry = _load_registry(args.schema_dir)
    pkg = Package(args.package)
    report = check_package(pkg, registry)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(dumps(report), encoding="utf-8")
    if args.md:
        args.md.parent.mkdir(parents=True, exist_ok=True)
        args.md.write_text(render_markdown(report), encoding="utf-8")
    if not args.quiet:
        for check in report["checks"]:
            print(f"[{check['status']}] {check['id']}  {check['title']}")
            if check["detail"] and check["status"] != STATUS_PASS:
                print(f"        {check['detail']}")
    summary = report["summary"]
    print(
        f"SUMMARY PASS={summary[STATUS_PASS]} FAIL={summary[STATUS_FAIL]} "
        f"NOT_VERIFIED={summary[STATUS_NOT_VERIFIED]} total={summary['total']} "
        f"verdict={summary['verdict']} package={report['package']['id']}"
    )
    if summary[STATUS_FAIL]:
        return 1
    if args.strict and summary[STATUS_NOT_VERIFIED]:
        print("STRICT：存在 NOT_VERIFIED 项，按失败处理")
        return 1
    return 0


def cmd_seal(args: argparse.Namespace) -> int:
    registry = _load_registry(args.schema_dir)
    pkg = Package(args.package)
    artifacts = build_artifacts(pkg, registry)
    manifest = json.loads(artifacts[MANIFEST_NAME].decode("utf-8"))
    receipts = {
        ACCEPTANCE_RECEIPT: json.loads(artifacts[ACCEPTANCE_RECEIPT].decode("utf-8")),
        PACKAGE_RECEIPT: json.loads(artifacts[PACKAGE_RECEIPT].decode("utf-8")),
    }
    report = check_package(
        pkg,
        registry,
        manifest=manifest,
        manifest_bytes=artifacts[MANIFEST_NAME],
        receipts=receipts,
        receipt_errors={},
    )
    report_json_path, report_md_path = _report_paths(args.report_dir, pkg)
    outputs: dict[Path, bytes] = {
        pkg.root / MANIFEST_NAME: artifacts[MANIFEST_NAME],
        pkg.root / ACCEPTANCE_RECEIPT: artifacts[ACCEPTANCE_RECEIPT],
        pkg.root / PACKAGE_RECEIPT: artifacts[PACKAGE_RECEIPT],
        report_json_path: dumps(report).encode("utf-8"),
        report_md_path: render_markdown(report).encode("utf-8"),
    }

    if args.check:
        drift: list[str] = []
        for path, data in sorted(outputs.items(), key=lambda kv: str(kv[0])):
            if not path.is_file():
                drift.append(f"缺少生成物：{path}")
            elif path.read_bytes() != data:
                drift.append(f"生成物与重算不一致：{path}")
        for problem in drift:
            print(f"[FAIL] {problem}")
        if drift:
            print(f"SEAL-CHECK drift={len(drift)}（请重跑 seal 后提交）")
            return 1
        print(f"SEAL-CHECK OK files={len(outputs)}（生成物与重算逐字节一致）")
        return 0

    for path, data in sorted(outputs.items(), key=lambda kv: str(kv[0])):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        print(f"[WRITE] {path}")
    summary = report["summary"]
    print(
        f"SEAL verdict={summary['verdict']} PASS={summary[STATUS_PASS]} FAIL={summary[STATUS_FAIL]} "
        f"NOT_VERIFIED={summary[STATUS_NOT_VERIFIED]}"
    )
    return 1 if summary[STATUS_FAIL] else 0


def cmd_selftest(args: argparse.Namespace) -> int:
    registry = _load_registry(args.schema_dir)
    problems: list[str] = []

    for kind, filename in sorted(SCHEMA_FILES.items()):
        try:
            registry.load(filename)
        except SchemaError as exc:
            problems.append(str(exc))
    try:
        registry.load(COMMON_DEFS)
    except SchemaError as exc:
        problems.append(str(exc))

    def walk(node: Any, base_file: str) -> None:
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str):
                try:
                    registry.resolve(ref, base_file)
                except SchemaError as exc:
                    problems.append(str(exc))
            for value in node.values():
                walk(value, base_file)
        elif isinstance(node, list):
            for value in node:
                walk(value, base_file)

    for filename in sorted(set(SCHEMA_FILES.values()) | {COMMON_DEFS}):
        try:
            walk(registry.load(filename), filename)
        except SchemaError as exc:
            problems.append(str(exc))

    common = registry.load(COMMON_DEFS)
    enum = common["$defs"]["evidence_level"]["enum"]
    if tuple(enum) != LEVELS:
        problems.append(f"evidence_level 枚举顺序必须与工具一致：{enum}")

    for kind in STAGE_KINDS:
        text = json.dumps(registry.load(SCHEMA_FILES[kind]), ensure_ascii=False)
        for needle in ("owner", "rollback_condition", "evidence_level"):
            if needle not in text:
                problems.append(f"{SCHEMA_FILES[kind]} 缺少必需概念：{needle}")
        if not any(word in text for word in ("not_verified", "acceptance_criteria", "acceptance_refs", "criterion")):
            problems.append(f"{SCHEMA_FILES[kind]} 缺少验收标准 / 未验证项概念")

    # 规范化哈希已知向量（防止算法被无意改动）
    if sha_obj({}) != "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a":
        problems.append("sha_obj({}) 与已知向量不符")
    if sha_obj({"b": 1, "a": "示例", "c": [1, 2, {"z": None, "y": True}]}) != (
        "a49c00978a51776e8d491722452f2d8db0f719cd60db95f53be7bc724d4431e7"
    ):
        problems.append("sha_obj 已知向量不符（排序/编码/分隔符被改动）")
    if canonical_json({"b": 1, "a": 2}) != canonical_json({"a": 2, "b": 1}):
        problems.append("canonical_json 与键顺序有关")

    # 校验器正/负控
    base = COMMON_DEFS
    level_schema = {"$ref": f"{COMMON_DEFS}#/$defs/evidence_level"}
    if validate("machine_checked", level_schema, registry, base):
        problems.append("正控失败：合法等级被拒")
    if not validate("proven", level_schema, registry, base):
        problems.append("负控失败：非法等级未被拒")
    sha_schema = {"$ref": f"{COMMON_DEFS}#/$defs/sha256"}
    if validate("0" * 64, sha_schema, registry, base):
        problems.append("正控失败：合法 sha256 被拒")
    if not validate("ZZ" * 32, sha_schema, registry, base):
        problems.append("负控失败：非法 sha256 未被拒")
    rel_schema = {"$ref": f"{COMMON_DEFS}#/$defs/relpath"}
    if validate("evidence/E-001.log", rel_schema, registry, base):
        problems.append("正控失败：合法相对路径被拒")
    for bad in ("/abs/path", "../escape", "a\\b"):
        if not validate(bad, rel_schema, registry, base):
            problems.append(f"负控失败：非法路径未被拒（{bad}）")
    date_schema = {"$ref": f"{COMMON_DEFS}#/$defs/date"}
    if validate("2026-01-30", date_schema, registry, base):
        problems.append("正控失败：合法日期被拒")
    if not validate("2026-13-45", date_schema, registry, base):
        problems.append("负控失败：非法日期未被拒")

    if problems:
        for problem in problems:
            print(f"[FAIL] {problem}")
        print(f"SELFTEST FAIL problems={len(problems)}")
        return 1
    print(f"SELFTEST OK schemas={len(SCHEMA_FILES) + 1} levels={len(LEVELS)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=TOOL_NAME,
        description="交付包校验器：完整性 + 证据覆盖 + 回执可复算，输出 PASS/FAIL/NOT_VERIFIED",
    )
    parser.add_argument("--version", action="version", version=f"{TOOL_NAME} {TOOL_VERSION}")
    parser.add_argument(
        "--schema-dir",
        type=Path,
        default=DEFAULT_SCHEMA_DIR,
        help=f"schema 目录（默认 {DEFAULT_SCHEMA_DIR}）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="校验交付包（不改写任何文件）")
    p_check.add_argument("--package", type=Path, required=True, help="交付包目录")
    p_check.add_argument("--json", type=Path, help="把报告写成 JSON")
    p_check.add_argument("--md", type=Path, help="把报告写成 Markdown")
    p_check.add_argument("--strict", action="store_true", help="存在 NOT_VERIFIED 时按失败处理")
    p_check.add_argument("--quiet", action="store_true", help="只输出汇总")
    p_check.set_defaults(func=cmd_check)

    p_seal = sub.add_parser("seal", help="重算并写入清单、回执与报告（--check 只比对不写）")
    p_seal.add_argument("--package", type=Path, required=True, help="交付包目录")
    p_seal.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR, help="报告输出目录")
    p_seal.add_argument("--check", action="store_true", help="只比对：生成物与重算不一致即失败")
    p_seal.set_defaults(func=cmd_seal)

    p_self = sub.add_parser("selftest", help="schema 可解析 + 校验器正负控 + 哈希已知向量")
    p_self.set_defaults(func=cmd_selftest)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ToolError, SchemaError) as exc:
        print(f"[{TOOL_NAME}] ERROR {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"[{TOOL_NAME}] ERROR {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
