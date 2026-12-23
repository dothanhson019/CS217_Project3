"""Dựng kết quả và kiểm căn cứ chung cho các quy tắc S04."""

from decimal import Decimal

from .versioning import DataReadError, L13, L24, check_evidence, version_start


ND123 = "V-ND123-2024-10-04"
TT10 = "V-TT10-2024-08-01"
ND151 = "V-ND151-2025-07-01"
NQ254 = "V-NQ254-2026-01-01"
EXPECTED_VERSION = {
    "L13": L13, "L24": L24, "L43_2024": "V-L43-2024-08-01", "ND123_2024": ND123, "TT10_2024": TT10,
    "TT33_2017": "V-TT33-2017-12-05", "ND151_2025": ND151, "NQ254_2025": NQ254,
}


def checked_start(versions, version_id):
    """Trong danh mục này ID phiên bản mang ngày hiệu lực chung."""
    start = version_start(versions, version_id)
    if not version_id.endswith("-" + start.isoformat()):
        raise DataReadError(f"{version_id} lệch mốc hiệu lực trong kho.")
    return start


def validate_clause(ref, clause, required_version=None):
    """Kiểm ID, phiên bản và vị trí của một đoạn đã nối nguồn."""
    expected = EXPECTED_VERSION.get(ref.partition("-D")[0])
    if expected is None:
        raise DataReadError(f"{ref} chưa có phiên bản đối chiếu.")
    if required_version:
        expected = required_version
    if clause["version_id"] != expected:
        raise DataReadError(f"{ref} lệch phiên bản {expected}.")
    locator = f"{clause['source_id']}-D{clause.get('article')}-K{clause.get('clause')}"
    if clause.get("point") is not None:
        locator += f"-{clause['point']}"
    text = clause.get("verbatim_text")
    if locator != ref or not isinstance(text, str) or not text.strip():
        raise DataReadError(f"{ref} sai vị trí điều khoản hoặc thiếu nguyên văn.")


def checked(root, versions, result, *, support=(), required_version=None):
    """Kiểm cả căn cứ bổ trợ, chỉ trả các ID trực tiếp của kết luận."""
    refs = result.get("evidence_ids", [])
    if not refs:
        return result
    clauses = check_evidence(root, [*refs, *support], versions)
    for ref, clause in clauses.items():
        validate_clause(ref, clause, required_version if ref in refs else None)
        checked_start(versions, clause["version_id"])
    for side in result.get("comparison_by_version", []):
        for ref in side["evidence_ids"]:
            if clauses[ref]["version_id"] != side["version_id"]:
                raise DataReadError(f"{ref} lệch phiên bản {side['version_id']}.")
    return result


def number_text(area):
    value = format(Decimal(str(area)), "f")
    whole, _, fraction = value.partition(".")
    fraction = fraction.rstrip("0")
    return f"{int(whole):,}".replace(",", ".") + ("," + fraction if fraction else "")


def _trace(step_id, fact_fields, evidence_ids, result):
    return {
        "step_id": step_id,
        "fact_fields": list(fact_fields),
        "evidence_ids": list(evidence_ids),
        "applicable_versions": {"procedure": None, "authority": None},
        "result": result,
    }


def _answer(conclusion, reason, trace, **details):
    evidence_ids = list(dict.fromkeys(ref for step in trace for ref in step["evidence_ids"]))
    return {
        "state": "answer", "conclusion": conclusion, "reason": reason,
        "evidence_ids": evidence_ids, "trace": trace, **details,
    }


def _outside_scope(reason):
    return {"state": "no_evidence", "reason": reason}


def _invalid(reason):
    return {"state": "error", "error_type": "invalid_input", "reason": reason}


def _clarify(field, reason, question):
    return {
        "state": "need_clarification", "reason": reason,
        "missing_facts": [field], "clarifying_question": question,
    }


def _decision(facts, step, ref, fields, conclusion, reason=None, *, missing=None):
    """Một bước theo một hoặc nhiều điều khoản, chỉ ghi các khóa thực có trong đầu vào."""
    used = [key for key in fields if key in facts]
    reason = reason or conclusion
    refs = [ref] if isinstance(ref, str) else list(ref)
    trace = [_trace(step, used, refs, reason)]
    if missing is not None:
        result = _clarify(missing, reason, conclusion)
        return dict(result, evidence_ids=refs, trace=trace)
    return _answer(conclusion, reason, trace)
