"""Shared configuration names and case-level grading criteria."""

from hashlib import sha256

from .case_data import PROJECT_ROOT, read_objects


SYSTEM_LABELS = {"llm_a": "A", "llm_b": "B", "basic_rag": "R", "full": "H"}
SYSTEMS = tuple(SYSTEM_LABELS)
STATES = ("answer", "need_clarification", "no_evidence")
DIMENSIONS = ("state", "conclusion", "clarification", "version", "evidence")
RUBRIC_FILE = PROJECT_ROOT / "evaluation/scorecards/V01_rubric.md"


def file_sha256(path):
    return sha256(path.read_bytes()).hexdigest()


def outside_repo(path):
    if path.resolve().is_relative_to(PROJECT_ROOT):
        raise ValueError(f"Lưu tệp đánh giá ngoài repo: {path}.")


def case_criteria(cases, path=None, *, split="dev"):
    if split == "holdout" and path is None:
        raise ValueError("Tập giữ riêng cần tệp tiêu chí và nhãn đã khóa qua --criteria.")
    supplied = {}
    if path is not None:
        for row in read_objects(path):
            case_id = row.get("case_id")
            if not isinstance(case_id, str) or case_id in supplied:
                raise ValueError("Tệp tiêu chí có case_id thiếu hoặc trùng.")
            supplied[case_id] = row
        if supplied.keys() != {case["case_id"].strip() for case in cases}:
            raise ValueError("Tệp tiêu chí phải bao phủ đúng các ca trong --cases.")

    criteria = {}
    for case in cases:
        case_id = case["case_id"].strip()
        if case.get("split") in {"dev", "holdout"} and case["split"] != split:
            raise ValueError("--split không khớp với tập của ca.")
        row = supplied[case_id] if path is not None else draft_criteria(case, case_id)
        state, applicable = row.get("expected_state_final"), row.get("applicable")
        owner = row.get("case_owner")
        if state not in STATES or not isinstance(applicable, dict) or applicable.keys() != set(DIMENSIONS):
            raise ValueError(f"{case_id}: cần nhãn kỳ vọng và đủ năm cờ áp dụng.")
        if any(type(flag) is not bool for flag in applicable.values()) or not applicable["state"]:
            raise ValueError(f"{case_id}: cờ áp dụng phải là boolean, với state luôn áp dụng.")
        if state == "answer" and not applicable["conclusion"]:
            raise ValueError(f"{case_id}: ca answer cần áp dụng chiều kết luận.")
        if state == "need_clarification" and not applicable["clarification"]:
            raise ValueError(f"{case_id}: ca need_clarification cần áp dụng chiều hỏi làm rõ.")
        if split == "holdout" and owner not in ("son", "viet"):
            raise ValueError(f"{case_id}: tập giữ riêng cần case_owner son hoặc viet.")
        if split == "holdout" and (case.get("expected") or {}).get("state") != state:
            raise ValueError(f"{case_id}: cập nhật đối chứng cùng nhãn đã khóa trong tệp tiêu chí.")
        criteria[case_id] = {**row, "split": split}
    if split == "holdout" and (
        len(criteria) != 70 or sum(row["case_owner"] == "son" for row in criteria.values()) != 40
    ):
        raise ValueError("Tập giữ riêng phải đủ 40 ca Sơn và 30 ca Việt.")
    return criteria


def draft_criteria(case, case_id):
    expected = case.get("expected") or {}
    state = expected.get("state")
    versions = expected.get("applicable_versions") or {}
    return {
        "case_id": case_id,
        "case_owner": "son" if case_id.startswith("PILOT-") else (
            "viet" if case_id.startswith("VIET-DEV-") else ""
        ),
        "expected_state_final": state,
        "applicable": {
            "state": True,
            "conclusion": state == "answer" or case_id in {"PILOT-08", "VIET-DEV-13"},
            "clarification": state != "no_evidence",
            "version": bool(
                any(versions.values()) or expected.get("comparison_by_version")
                or case_id in {"PILOT-08", "PILOT-11", "VIET-DEV-11", "VIET-DEV-12", "VIET-DEV-13"}
            ),
            "evidence": state in {"answer", "no_evidence"} or bool(expected.get("evidence_ids")),
        },
    }
