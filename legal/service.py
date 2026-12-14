"""Điểm gọi pháp lý S04 theo hợp đồng S01."""

from pathlib import Path

from .land_rules import LAND_INTENTS, resolve_land_case
from .versioning import (
    RULE_FILE,
    DataReadError,
    check_evidence,
    failed_conditions,
    iso_date,
    load_transition,
    resolve_effective_date,
    select_versions,
)


def _unresolved(state, reason, *, error_type=None):
    result = {
        "state": state,
        "conclusion": "Không biết / Không có dữ liệu" if state == "no_evidence" else None,
        "reason": reason,
        "applicable_versions": {"procedure": None, "authority": None},
        "evidence_ids": [],
        "missing_facts": [],
        "clarifying_question": None,
        "trace": [],
    }
    if error_type is not None:
        result["error_type"] = error_type
    return result


def _envelope_error(payload):
    if not isinstance(payload, dict):
        return "Đầu vào phải là đối tượng JSON."
    for field in ("case_id", "question", "intent"):
        if not isinstance(payload.get(field), str):
            return f"{field} là trường chuỗi bắt buộc."
    if not isinstance(payload.get("facts"), dict):
        return "facts là trường đối tượng bắt buộc."
    return None


TRANSITION_PURPOSES = ("procedure", "authority")
TRANSITION_APPLICATIONS = ("land_registration", "asset_registration", "certificate_issuance")
ACCEPTED_ON = "accepted_by_competent_authority_on"
ACCEPTED_BEFORE = "accepted_before_transition"


def _transition_facts_error(facts):
    if ACCEPTED_ON not in facts:
        return f"Thiếu facts.{ACCEPTED_ON}. Dùng null nếu chưa biết ngày cụ thể."
    try:
        iso_date(facts.get("transition_date"))
    except ValueError:
        return "facts.transition_date là ngày bắt buộc theo dạng YYYY-MM-DD."
    for field in (ACCEPTED_ON, "promised_result_on"):
        if facts.get(field) is not None:
            try:
                iso_date(facts[field])
            except ValueError:
                return f"facts.{field} phải là ngày dạng YYYY-MM-DD hoặc null."
    for field in (ACCEPTED_BEFORE, "requests_law_2024"):
        value = facts.get(field)
        if value is not None and type(value) is not bool:
            return f"facts.{field} phải là Boolean hoặc null."
    if type(facts.get("issued_at_transition")) is not bool:
        return "facts.issued_at_transition là trường Boolean bắt buộc."
    if "requests_law_2024" not in facts:
        return "Thiếu facts.requests_law_2024. Dùng null nếu chưa biết."
    application = facts.get("application_type")
    if application is not None and not isinstance(application, str):
        return "facts.application_type phải là chuỗi nếu được cung cấp."
    return None


def _check_evidence(root, rule, versions):
    reference = rule["effective_date_ref"]
    version_ids = {reference["version_id"], rule["authority"]["version_id"]}
    version_ids.update(
        branch["procedure_version_id"]
        for branch in rule["branches"]
        if branch["procedure_version_id"] is not None
    )

    evidence_ids = rule["evidence_ids"]
    if (
        not isinstance(evidence_ids, list)
        or len(evidence_ids) != len(set(evidence_ids))
        or reference["evidence_id"] not in evidence_ids
    ):
        raise DataReadError(f"{RULE_FILE}: danh sách evidence_ids chưa hợp lệ.")
    check_evidence(root, evidence_ids, versions, additional_versions=version_ids)
    trace_steps = rule["trace_steps"]
    if not isinstance(trace_steps, list) or len(trace_steps) != 4:
        raise DataReadError(f"{RULE_FILE}: trace_steps cần đúng bốn bước.")
    for step in trace_steps:
        for clause_id in step["evidence_ids"]:
            if clause_id not in evidence_ids:
                raise DataReadError(
                    f"{RULE_FILE}: vết {step['step_id']} dùng căn cứ {clause_id!r} "
                    "ngoài evidence_ids."
                )


def _blocked_reason(blockers, effective_date):
    reasons = {
        "accepted_before_transition": (
            f"facts.{ACCEPTED_ON} phải trước mốc {effective_date}."
        ),
        "unissued_at_transition": "facts.issued_at_transition phải là Boolean false.",
    }
    return " ".join(
        reasons.get(condition_id, f"Điều kiện {condition_id!r} chưa đạt.")
        for condition_id in blockers
    )


def _transition_trace(rule, payload, effective_date, versions, *, branch_reason="",
                      waiting_for_intake=False):
    facts = payload["facts"]
    purposes = payload.get("requested_purposes", TRANSITION_PURPOSES)
    accepted_on = facts[ACCEPTED_ON]
    values = {
        "effective_date": effective_date,
        "accepted_on": accepted_on,
        "branch_reason": branch_reason,
    }
    trace = []
    for step in rule["trace_steps"]:
        purpose = step.get("purpose")
        step_id = step["step_id"]
        if purpose is not None and purpose not in TRANSITION_PURPOSES:
            raise DataReadError(f"{RULE_FILE}: purpose {purpose!r} chưa hợp lệ.")
        if waiting_for_intake and purpose:
            break

        fields = list(step["fact_fields"])
        evidence = step["evidence_ids"]
        if purpose and purpose not in purposes:
            fields, evidence = [], []
            result = "Bỏ qua bước này vì ngoài mục đích hỏi."
        elif step_id == "check_transition_conditions":
            if facts.get("application_type") is not None:
                fields.append("application_type")
            if ACCEPTED_BEFORE in facts:
                fields.append(ACCEPTED_BEFORE)
            if waiting_for_intake:
                result = f"Cần xác định hồ sơ đã được tiếp nhận trước {effective_date} hay chưa."
            elif accepted_on is None:
                result = (
                    f"Dữ kiện đầu vào xác định hồ sơ đã được tiếp nhận trước mốc {effective_date} "
                    "và chưa được cấp Giấy chứng nhận tại mốc. Ngày tiếp nhận cụ thể chưa xác định."
                )
                if facts.get("promised_result_on") is not None:
                    fields.append("promised_result_on")
                    result += (
                        f" {facts['promised_result_on']} là ngày hẹn trả kết quả. "
                        "Điều kiện tiếp nhận dùng quan hệ trước mốc do bên gọi đối chiếu từ cùng hồ sơ."
                    )
            else:
                result = step["result_template"].format(**values)
        elif purpose == "authority" and "requested_purposes" in payload:
            fields = []
            result = (
                "Cả hai nhánh về đề nghị áp dụng Luật 2024 có cùng luật điều chỉnh "
                "thẩm quyền cấp Giấy chứng nhận."
            )
        else:
            result = step["result_template"].format(**values)
        trace.append({
            "step_id": step_id,
            "fact_fields": fields,
            "evidence_ids": evidence,
            "applicable_versions": {
                key: value if key == purpose else None for key, value in versions.items()
            },
            "result": result,
        })
    return trace


def _transition_answer(rule, payload, effective_date):
    purposes = payload.get("requested_purposes", TRANSITION_PURPOSES)
    versions = {"procedure": None, "authority": None}
    result = _unresolved("answer", "")
    parts = []
    if "procedure" in purposes:
        branch, selected = select_versions(rule, payload)
        versions["procedure"] = selected["procedure"]
        for key in ("state", "reason", "missing_facts", "clarifying_question"):
            result[key] = branch[key]
        if branch["procedure_conclusion"] is not None:
            parts.append(branch["procedure_conclusion"])
    else:
        result["reason"] = (
            "Cả hai nhánh chuyển tiếp đều cho cùng luật điều chỉnh thẩm quyền. "
            "Câu hỏi chỉ yêu cầu xác định phần thẩm quyền."
        )
    if "authority" in purposes:
        versions["authority"] = rule["authority"]["version_id"]
        parts.append(rule["authority"]["conclusion"])
    result.update(
        conclusion=" ".join(parts) if parts else None,
        applicable_versions=versions,
        evidence_ids=rule["evidence_ids"],
        trace=_transition_trace(
            rule, payload, effective_date, versions, branch_reason=result["reason"]
        ),
    )
    return result


def _resolve_transition(payload, root):
    purposes = payload.get("requested_purposes")
    if "requested_purposes" in payload and (
        not isinstance(purposes, list) or not purposes
        or any(purpose not in TRANSITION_PURPOSES for purpose in purposes)
        or len(set(purposes)) != len(purposes)
    ):
        return _unresolved(
            "error", "requested_purposes cần danh sách mục đích duy nhất, gồm procedure hoặc authority.",
            error_type="invalid_input",
        )
    facts = payload["facts"]
    reason = _transition_facts_error(facts)
    if reason:
        return _unresolved("error", reason, error_type="invalid_input")
    application = facts.get("application_type")
    if application is not None and application not in TRANSITION_APPLICATIONS:
        return _unresolved("no_evidence", "Loại hồ sơ nằm ngoài phạm vi chuyển tiếp đã xác minh.")

    rule, versions = load_transition(root)
    effective_date = resolve_effective_date(rule, versions)
    if facts["transition_date"] != effective_date:
        reason = f"facts.transition_date phải khớp mốc đã xác minh {effective_date}."
        return _unresolved("error", reason, error_type="invalid_input")
    accepted_on = facts[ACCEPTED_ON]
    accepted_before = facts.get(ACCEPTED_BEFORE)
    if accepted_on is not None and accepted_before is not None:
        if (iso_date(accepted_on) < iso_date(effective_date)) != accepted_before:
            return _unresolved(
                "error",
                f"facts.{ACCEPTED_ON} mâu thuẫn với facts.{ACCEPTED_BEFORE} tại mốc {effective_date}.",
                error_type="invalid_input",
            )
    _check_evidence(root, rule, versions)
    blockers = failed_conditions(rule, payload, effective_date)
    if blockers == [ACCEPTED_BEFORE] and accepted_on is None and accepted_before is None:
        result = _unresolved("need_clarification", "Chưa xác định hồ sơ đã được tiếp nhận trước mốc.")
        result.update(
            missing_facts=[ACCEPTED_BEFORE],
            clarifying_question=f"Cơ quan có thẩm quyền đã tiếp nhận hồ sơ trước {effective_date} chưa?",
            evidence_ids=rule["evidence_ids"],
            trace=_transition_trace(
                rule, payload, effective_date, result["applicable_versions"], waiting_for_intake=True
            ),
        )
        return result
    if blockers:
        return _unresolved("no_evidence", _blocked_reason(blockers, effective_date))
    return _transition_answer(rule, payload, effective_date)


def resolve_case(payload, *, project_root=None):
    """Nhận đầu vào S01 đã phân loại và trả một dict tương thích JSON."""
    reason = _envelope_error(payload)
    if reason:
        return _unresolved("error", reason, error_type="invalid_input")
    intent = payload["intent"]
    if intent != "transition" and intent not in LAND_INTENTS:
        return _unresolved("no_evidence", f"Kho lô này thiếu căn cứ cho intent {intent!r}.")

    try:
        root = (
            Path(project_root) if project_root is not None
            else Path(__file__).resolve().parents[1]
        )
    except TypeError:
        return _unresolved(
            "error", "project_root phải là đường dẫn thư mục.", error_type="invalid_input"
        )
    try:
        if intent == "transition":
            return _resolve_transition(payload, root)
        decision = resolve_land_case(root, payload)
        result = _unresolved(decision["state"], decision["reason"])
        result.update(decision)
        return result
    except DataReadError as exc:
        return _unresolved("error", str(exc), error_type="data_read")
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
        if intent != "transition":
            raise
        return _unresolved("error", f"{RULE_FILE}: {exc}", error_type="data_read")
