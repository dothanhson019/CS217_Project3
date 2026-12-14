"""Đọc kho pháp lý và xác định phiên bản trong phạm vi S04."""

import json
from datetime import date


RULE_FILE = "legal/rules/transition.json"
VERSIONS_FILE = "data/legal/versions.json"
CLAUSES_FILE = "data/legal/clauses.jsonl"
SOURCES_FILE = "data/legal/sources.json"
L13 = "V-L13-2014-07-01"
L24 = "V-L24-2024-08-01"


class DataReadError(Exception):
    """Dữ liệu pháp lý thiếu hoặc sai cấu trúc."""


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise DataReadError(f"{path}: {exc}") from exc


def read_records(path, id_field, *, collection=None):
    """Lập chỉ mục cho một mảng JSON hoặc một tệp JSONL."""
    if collection is None:
        try:
            with path.open(encoding="utf-8") as stream:
                records = []
                for line_number, line in enumerate(stream, 1):
                    try:
                        records.append(json.loads(line))
                    except ValueError as exc:
                        raise DataReadError(f"{path}, dòng {line_number}: {exc}") from exc
        except (OSError, UnicodeError) as exc:
            raise DataReadError(f"{path}: {exc}") from exc
    else:
        document = read_json(path)
        records = document.get(collection) if isinstance(document, dict) else None

    return _index_records(records, id_field, path)


def _index_records(records, id_field, path):
    if not isinstance(records, list):
        raise DataReadError(f"{path}: cần mảng bản ghi {id_field}.")
    index = {}
    for record in records:
        identifier = record.get(id_field) if isinstance(record, dict) else None
        if not isinstance(identifier, str) or not identifier:
            raise DataReadError(f"{path}: bản ghi thiếu {id_field} hợp lệ.")
        if identifier in index:
            raise DataReadError(f"{path}: trùng {id_field} {identifier}.")
        index[identifier] = record
    return index


def require_record(index, identifier, path):
    if not isinstance(identifier, str) or identifier not in index:
        raise DataReadError(f"{path}: thiếu bản ghi ID {identifier!r}.")
    return index[identifier]


def load_transition(project_root):
    rule = read_json(project_root / RULE_FILE)
    if not isinstance(rule, dict):
        raise DataReadError(f"{RULE_FILE}: cần đối tượng quy tắc.")
    versions, _ = load_versions(project_root)
    return rule, versions


def load_versions(root):
    path = root / VERSIONS_FILE
    document = read_json(path)
    if not isinstance(document, dict):
        raise DataReadError(f"{path}: cần đối tượng danh mục phiên bản.")
    amendments = document.get("amendments", [])
    if not isinstance(amendments, list) or any(not isinstance(item, dict) for item in amendments):
        raise DataReadError(f"{path}: amendments cần là mảng quan hệ sửa đổi.")
    for row_number, amendment in enumerate(amendments, 1):
        for field in ("target_provision", "amending_provision", "transition_provision"):
            if field in amendment and not isinstance(amendment[field], dict):
                raise DataReadError(f"{path}: amendments dòng {row_number}.{field} phải là đối tượng.")
    versions = _index_records(document.get("versions"), "version_id", path)
    return versions, amendments


def check_evidence(root, evidence_ids, versions, *, additional_versions=()):
    """Kiểm liên kết điều khoản, phiên bản và nguồn, rồi trả các đoạn được dùng."""
    clauses = read_records(root / CLAUSES_FILE, "clause_id")
    sources = read_records(root / SOURCES_FILE, "source_id", collection="sources")
    version_ids = set(additional_versions)
    selected = {}
    for clause_id in evidence_ids:
        clause = require_record(clauses, clause_id, CLAUSES_FILE)
        version_id = clause.get("version_id")
        version = require_record(versions, version_id, VERSIONS_FILE)
        if clause.get("source_id") != version.get("source_id"):
            raise DataReadError(
                f"{CLAUSES_FILE}: nguồn của {clause_id} lệch phiên bản {version_id}."
            )
        version_ids.add(version_id)
        selected[clause_id] = clause
    for version_id in sorted(version_ids, key=str):
        version = require_record(versions, version_id, VERSIONS_FILE)
        require_record(sources, version.get("source_id"), SOURCES_FILE)
    return selected


def iso_date(value):
    if isinstance(value, str):
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    raise ValueError("Cần ngày hợp lệ theo dạng YYYY-MM-DD.")


def version_start(versions, version_id, field="general_effective_from"):
    version = require_record(versions, version_id, VERSIONS_FILE)
    try:
        return iso_date(version[field])
    except (KeyError, ValueError) as exc:
        raise DataReadError(f"{VERSIONS_FILE}: {version_id}.{field} cần ngày ISO hợp lệ.") from exc


def general_land_law_at(versions, as_of):
    """Chọn theo mốc chung của hai Luật Đất đai trong phạm vi kho đã duyệt."""
    if as_of >= version_start(versions, L24):
        return L24
    if as_of >= version_start(versions, L13):
        return L13
    return None


def resolve_effective_date(rule, versions):
    reference = rule["effective_date_ref"]
    version_id = reference["version_id"]
    return version_start(versions, version_id, reference["field"]).isoformat()


def _field_value(payload, path):
    value = payload
    for part in path.split("."):
        value = value[part]
    return value


def _equals(left, right):
    return type(left) is type(right) and left == right


def _matches(condition, payload, values):
    left = _field_value(payload, condition["field"])
    if "value_ref" in condition:
        right = values[condition["value_ref"]]
    else:
        right = condition["value"]
    operator = condition["operator"]
    if operator == "equals":
        return _equals(left, right)
    if operator == "date_equals":
        return iso_date(left) == iso_date(right)
    if operator == "date_before":
        if left is None and condition["field"] == "facts.accepted_by_competent_authority_on":
            return payload["facts"].get("accepted_before_transition") is True
        return iso_date(left) < iso_date(right)
    raise DataReadError(f"{RULE_FILE}: toán tử {operator!r} chưa được hỗ trợ.")


def failed_conditions(rule, payload, effective_date):
    conditions = rule["activation"]["all"]
    if not isinstance(conditions, list) or not conditions:
        raise DataReadError(f"{RULE_FILE}: cần mảng điều kiện activation.all.")
    values = {"effective_date": effective_date}
    return [
        condition["condition_id"]
        for condition in conditions
        if not _matches(condition, payload, values)
    ]


def select_versions(rule, payload):
    field = rule["branch_field"]
    value = _field_value(payload, field)
    matches = [branch for branch in rule["branches"] if _equals(branch["value"], value)]
    if len(matches) != 1:
        raise DataReadError(
            f"{RULE_FILE}: cần đúng một nhánh cho {field} = {value!r}."
        )
    branch = matches[0]
    if branch["state"] not in ("answer", "need_clarification"):
        raise DataReadError(f"{RULE_FILE}: trạng thái nhánh {branch['state']!r} chưa hợp lệ.")
    return branch, {
        "procedure": branch["procedure_version_id"],
        "authority": rule["authority"]["version_id"],
    }
