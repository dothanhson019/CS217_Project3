"""Điểm gọi pháp lý S04 theo hợp đồng S01."""

from copy import deepcopy
from pathlib import Path

from .decisions import validate_clause
from .land_rules import LAND_INTENTS, prepare_land_case, resolve_land_case
from .transition_rules import resolve_signed_certificate
from .versioning import (
    L13, L24, RULE_FILE,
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


def prepare_case(payload):
    """Chuẩn hóa và chọn nhánh trong bộ nhớ. Lỗi định tuyến là ValueError."""
    reason = _envelope_error(payload)
    if reason:
        raise ValueError(reason)
    intent = payload["intent"].strip().casefold()
    if not intent:
        raise ValueError("intent phải có nội dung.")
    keys = ("case_id", "question", "facts", "requested_purposes", "legal_version_id", "legal_as_of")
    data = {key: deepcopy(payload[key]) for key in keys if key in payload}
    data["intent"] = intent
    if intent in LAND_INTENTS:
        return prepare_land_case(data)
    if intent != "transition":
        return data, intent

    f = data["facts"]
    topic = f.get("transition_topic")
    if isinstance(topic, str):
        topic = f["transition_topic"] = topic.strip().casefold()
    if topic not in (None, "pending_application", "signed_uncollected"):
        raise ValueError("facts.transition_topic không hợp lệ.")
    purposes = data.get("requested_purposes")
    if "requested_purposes" in data and (
        not isinstance(purposes, list) or not purposes
        or any(purpose not in TRANSITION_PURPOSES for purpose in purposes)
        or len(set(purposes)) != len(purposes)
    ):
        raise ValueError("requested_purposes cần danh sách mục đích duy nhất, gồm procedure hoặc authority.")

    signed_fields = ("certificate_signed_before_transition", "original_received_before_transition",
                     "collection_notice_before_transition")
    for field in (*signed_fields, "question_covers_both_branches"):
        if f.get(field) is not None and type(f[field]) is not bool:
            raise ValueError(f"facts.{field} phải là Boolean hoặc null.")
    signed = any(f.get(key) is not None for key in signed_fields)
    both = f.get("question_covers_both_branches") is True
    if signed and topic == "pending_application":
        raise ValueError("Dữ kiện giấy đã ký mâu thuẫn với chủ đề hồ sơ đang giải quyết.")
    if signed or topic == "signed_uncollected":
        if both or purposes is not None or any(f.get(key) is not None for key in (
            ACCEPTED_ON, ACCEPTED_BEFORE, "issued_at_transition", "requests_law_2024",
        )):
            raise ValueError("Tách dữ kiện giấy đã ký chưa trao và hồ sơ đang giải quyết.")
        try:
            iso_date(f.get("transition_date"))
        except ValueError as exc:
            raise ValueError("facts.transition_date phải là ngày ISO YYYY-MM-DD.") from exc
        return data, "transition.signed_uncollected"

    if both:
        f.setdefault("requests_law_2024", None)
        if purposes is None:
            data["requested_purposes"] = ["procedure"]
        elif "procedure" not in purposes:
            raise ValueError("Giải thích hai nhánh thủ tục cần mục đích procedure.")
        return data, "transition.explain_procedure"
    return data, "transition.pending_application"


def _transition_facts_error(facts):
    if ACCEPTED_ON not in facts:
        return f"Thiếu facts.{ACCEPTED_ON}. Dùng null nếu chưa biết ngày cụ thể."
    try:
        iso_date(facts.get("transition_date"))
    except ValueError:
        return "facts.transition_date là ngày bắt buộc theo dạng YYYY-MM-DD."
    for field in (ACCEPTED_ON, "promised_result_on", "certificate_issued_on"):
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
    if facts.get("certificate_issued_on") is not None:
        issued = iso_date(facts["certificate_issued_on"])
        if facts[ACCEPTED_ON] is not None and issued < iso_date(facts[ACCEPTED_ON]):
            return "Ngày cấp giấy của cùng hồ sơ không thể trước ngày tiếp nhận."
        if (issued <= iso_date(facts["transition_date"])) != facts["issued_at_transition"]:
            return "Ngày cấp giấy của cùng hồ sơ mâu thuẫn với issued_at_transition."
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
    clauses = check_evidence(root, evidence_ids, versions, additional_versions=version_ids)
    if (reference["version_id"] != L24 or reference["evidence_id"] != "L43_2024-D1-K2"
            or rule["authority"]["version_id"] != L24
            or set(evidence_ids) != {"L43_2024-D1-K2", "L24-D256-K2"}):
        raise DataReadError(f"{RULE_FILE}: sai tham chiếu chuyển tiếp hoặc phiên bản thẩm quyền.")
    for ref, clause in clauses.items():
        validate_clause(ref, clause)
    # Không để một ID hợp lệ nhưng thuộc nhánh khác làm đảo kết quả chuyển tiếp.
    for branch in rule["branches"]:
        flag = branch["value"]
        if flag is not None and type(flag) is not bool:
            raise DataReadError(f"{RULE_FILE}: điều kiện đề nghị không hợp lệ.")
        expected_version = None if flag is None else (L24 if flag else L13)
        expected_state = "need_clarification" if flag is None else "answer"
        if branch["procedure_version_id"] != expected_version or branch["state"] != expected_state:
            raise DataReadError(f"{RULE_FILE}: sai phiên bản hoặc trạng thái nhánh thủ tục.")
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
            if facts.get("certificate_issued_on") is not None:
                fields.append("certificate_issued_on")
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
        elif purpose == "procedure" and facts.get("question_covers_both_branches") is True:
            fields = ["question_covers_both_branches"]
            result = branch_reason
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


def _explain_procedure(rule, payload):
    """Đọc hai nhánh đã có theo giả thiết, không gán lựa chọn cho hồ sơ."""
    parts = ["Hồ sơ đủ điều kiện chuyển tiếp không tự động chuyển sang thủ tục luật mới."]
    for value, label in ((False, "Khi người sử dụng đất không đề nghị áp dụng Luật 2024"),
                         (True, "Khi người sử dụng đất đề nghị áp dụng Luật 2024")):
        facts = {**payload["facts"], "requests_law_2024": value}
        branch, selected = select_versions(rule, {**payload, "facts": facts})
        text = branch["procedure_conclusion"]
        if (branch["state"] != "answer" or not selected["procedure"]
                or not isinstance(text, str) or not text.strip()):
            raise DataReadError(f"{RULE_FILE}: thiếu kết luận của nhánh thủ tục {value}.")
        parts.append(f"{label}, {text[0].lower()}{text[1:]}")
    return " ".join(parts)


def _transition_answer(rule, payload, effective_date, *, explain):
    purposes = payload.get("requested_purposes", TRANSITION_PURPOSES)
    versions = {"procedure": None, "authority": None}
    result = _unresolved("answer", "")
    parts = []
    if explain:
        result["reason"] = _explain_procedure(rule, payload)
        parts.append(result["reason"])
    elif "procedure" in purposes:
        branch, selected = select_versions(rule, payload)
        versions["procedure"] = selected["procedure"]
        for key in ("state", "reason", "missing_facts", "clarifying_question"):
            result[key] = branch[key]
        if purposes == ["procedure"] and branch["state"] == "need_clarification":
            result["clarifying_question"] = (
                "Anh/chị đã đề nghị cơ quan giải quyết chính hồ sơ này theo Luật Đất đai 2024 chưa?"
            )
            result["reason"] = "Cần biết có đề nghị áp dụng Luật 2024 cho chính hồ sơ đang xét hay chưa."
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
    if len(purposes) == 1 and result["state"] == "answer":
        result["reason"] = (f"Hồ sơ đã được tiếp nhận trước ngày {iso_date(effective_date):%d/%m/%Y} "
                            "và chưa được cấp Giấy chứng nhận tại mốc đó. " + result["reason"])
    result.update(
        conclusion=" ".join(parts) if parts else None,
        applicable_versions=versions,
        evidence_ids=rule["evidence_ids"],
        trace=_transition_trace(
            rule, payload, effective_date, versions, branch_reason=result["reason"]
        ),
    )
    return result


def _intake_question(application, effective_date, purposes):
    # Dùng đúng loại hồ sơ đã xác định. Không tự suy từ ngày gửi hoặc phiếu hẹn.
    subject = {
        "certificate_issuance": "hồ sơ xin cấp Giấy chứng nhận",
        "land_registration": "hồ sơ đăng ký đất đai",
        "asset_registration": "hồ sơ đăng ký tài sản gắn liền với đất",
    }.get(application, "hồ sơ")
    date_text = iso_date(effective_date).strftime("%d/%m/%Y")
    if len(purposes) > 1:
        date_text += f" ({effective_date})"
    return f"Cơ quan có thẩm quyền đã tiếp nhận chính {subject} này trước ngày {date_text} chưa?"


def _resolve_transition(payload, root, *, explain):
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
            clarifying_question=_intake_question(
                application, effective_date, payload.get("requested_purposes", TRANSITION_PURPOSES)
            ),
            evidence_ids=rule["evidence_ids"],
            trace=_transition_trace(
                rule, payload, effective_date, result["applicable_versions"], waiting_for_intake=True
            ),
        )
        return result
    if blockers:
        return _unresolved("no_evidence", _blocked_reason(blockers, effective_date))
    return _transition_answer(rule, payload, effective_date, explain=explain)


def resolve_case(payload, *, project_root=None):
    """Nhận đầu vào S01 đã phân loại và trả một dict tương thích JSON."""
    try:
        payload, route = prepare_case(payload)
    except ValueError as exc:
        return _unresolved("error", str(exc), error_type="invalid_input")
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
            if route != "transition.signed_uncollected":
                return _resolve_transition(
                    payload, root, explain=route == "transition.explain_procedure",
                )
            decision = resolve_signed_certificate(root, payload)
        else:
            decision = resolve_land_case(root, payload, route=route)
        result = _unresolved(decision["state"], decision["reason"])
        result.update(decision)
        return result
    except DataReadError as exc:
        return _unresolved("error", str(exc), error_type="data_read")
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
        if intent != "transition":
            raise
        return _unresolved("error", f"{RULE_FILE}: {exc}", error_type="data_read")
