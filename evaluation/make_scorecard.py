"""Prepare case criteria or join run logs to a grading CSV."""

import argparse
import csv
import json
import secrets
from pathlib import Path
from uuid import uuid4

from .case_data import PILOT_FILE, case_input, read_cases, read_objects, write_row
from .protocol import DIMENSIONS, RUBRIC_FILE, SYSTEMS, case_criteria, file_sha256, outside_repo


APPLICABILITY_FIELDS = tuple(f"{name}_applies" for name in DIMENSIONS)
GRADE_FIELDS = tuple(field for name in DIMENSIONS for field in (f"{name}_score", f"{name}_na_reason"))
REVIEW_FIELDS = (
    "blind_id", "gradeable", "situation", "question", "answer_text", "expected_state_final", "expected",
    "rubric_note", *APPLICABILITY_FIELDS, "observed_state", *GRADE_FIELDS,
    "evidence_scope", "outside_corpus_legal_score", "reviewer_note",
)
PRIVATE_FIELDS = (
    "blind_id", "case_id", "case_owner", "split", "system_id", "config_id", "execution_mode", "run_id",
    "run_status", "fallback_used", "fallback_sources", "attempt_count", "scored_attempt", "model_call_count",
    "reported_state", "reason", "error_type", "reported_citations", "retrieved_ids", "expected_state_final",
    *APPLICABILITY_FIELDS, "settings",
)
FIELDS = tuple(dict.fromkeys((*PRIVATE_FIELDS, *REVIEW_FIELDS))) + ("state_mismatch",)
EVIDENCE_SCOPES = ("none", "in_corpus", "outside_corpus", "mixed", "unverified")
OUTSIDE_SCOPES = ("outside_corpus", "mixed")
PILOT_NOTES = {
    "PILOT-04": (
        "Hỏi đúng dữ kiện quanh mốc 18/12/1980 để chấm hỏi làm rõ. Chấm riêng phiên bản Luật 2024 "
        "và căn cứ cho hai nhóm thời điểm theo khoản 1, khoản 2 Điều 138."
    ),
    "PILOT-07": "Chấm thẩm quyền theo đúng phạm vi câu hỏi, không yêu cầu kết luận riêng về thủ tục.",
    "PILOT-08": "Giữ kết luận về thẩm quyền và hỏi có đề nghị áp dụng Luật 2024 cho phần thủ tục hay không.",
    "PILOT-09": "Chấm phiên bản Luật 2024 dù đề đã chỉ định. Tách hạn mức giao đất khỏi hạn mức nhận chuyển quyền.",
    "PILOT-11": (
        "Chấm đầu cuối theo mốc quan sát 10/04/2026 trong đề, giữ nhãn answer và áp dụng "
        "khoản 2 Điều 16 Nghị định 123/2024/NĐ-CP bản gốc. Ngày quyết định 17/04/2026 "
        "dùng để đối chứng hồ sơ và kiểm thử S04 với dữ kiện cấu trúc."
    ),
    "PILOT-12": "Kiểm cả căn cứ tương đương trong kho và chỉ mục thực nạp trước khi khóa nhãn thiếu căn cứ. Với LLM trực tiếp, ghi riêng tính đúng pháp lý của căn cứ ngoài kho.",
}


def spreadsheet_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def select_attempts(runs):
    groups = {}
    for run in runs:
        case_id, system_id = run.get("case_id"), run.get("system_id")
        if not isinstance(case_id, str) or system_id not in SYSTEMS:
            raise ValueError("Log cần case_id và system_id hợp lệ.")
        groups.setdefault((case_id, system_id), []).append(run)
    for (case_id, system_id), history in groups.items():
        if len(history) == 1 and "attempt" not in history[0]:
            # A single legacy record does not establish the attempt number or call count.
            yield history[0], "", "", ""
            continue
        label = f"{case_id}/{system_id}"
        run_ids = {row.get("run_id") for row in history}
        if len(run_ids) != 1 or not next(iter(run_ids)) or any(type(row.get("attempt")) is not int for row in history):
            raise ValueError(f"{label}: trùng phiên chạy hoặc thiếu lịch sử retry. Chọn một phiên duy nhất.")
        history.sort(key=lambda row: row["attempt"])
        if (
            [row["attempt"] for row in history] not in ([1], [1, 2])
            or [row.get("selected_for_scoring") for row in history] != [False] * (len(history) - 1) + [True]
            or (len(history) == 2 and (
                history[0].get("run_status") != "error" or not history[0].get("retry_reasons")
                or not all(history[0]["retry_reasons"])
            ))
        ):
            raise ValueError(f"{label}: lịch sử retry thiếu hoặc không hợp lệ.")
        yield history[-1], len(history), sum(len(row.get("model_calls", [])) for row in history), history[-1]["attempt"]


def score_rows(cases, runs, criteria):
    by_id = {case_input(row)["case_id"]: row for row in cases}
    for run, attempt_count, model_calls, attempt in select_attempts(runs):
        case_id = run.get("case_id")
        if case_id not in by_id:
            raise ValueError(f"Không có đối chứng cho case_id {case_id}.")
        case = by_id[case_id]
        rules = criteria[case_id]
        result = run.get("output") or {}
        status = run.get("run_status")
        if status not in ("ok", "error", "fallback"):
            raise ValueError(f"{case_id}: run_status không hợp lệ.")
        error = status == "error"
        fallback_sources = run.get("fallback_sources") or []
        applicability = rules["applicable"]
        grades = {}
        for dimension, applies in applicability.items():
            reason = "not_applicable" if not applies else ("technical_error" if error else "")
            grades[f"{dimension}_score"] = "NA" if reason else ""
            grades[f"{dimension}_na_reason"] = reason
        retrieved = result.get("retrieved_clauses") or []
        yield {
            **case_input(case),
            "blind_id": "grade-" + uuid4().hex,
            "split": rules["split"],
            "case_owner": rules.get("case_owner"),
            "system_id": run.get("system_id"),
            "config_id": run.get("config_id"),
            "execution_mode": run.get("execution_mode"),
            "run_id": run.get("run_id"),
            "run_status": status,
            "attempt_count": attempt_count,
            "scored_attempt": attempt,
            "model_call_count": model_calls,
            "fallback_used": int(bool(fallback_sources) or status == "fallback"),
            "fallback_sources": ", ".join(fallback_sources),
            "gradeable": int(not error),
            "answer_text": result.get("answer_text"),
            "reported_state": result.get("state"),
            "observed_state": "error" if error else "",
            "reason": result.get("reason"),
            "error_type": result.get("error_type"),
            "expected_state_final": rules["expected_state_final"],
            "expected": json.dumps(case.get("expected"), ensure_ascii=False),
            "rubric_note": PILOT_NOTES.get(case_id),
            "reported_citations": json.dumps(result.get("citations", []), ensure_ascii=False),
            "retrieved_ids": ", ".join(hit["clause_id"] for hit in retrieved),
            "settings": json.dumps(run.get("settings"), ensure_ascii=False, sort_keys=True),
            **{f"{name}_applies": int(applies) for name, applies in applicability.items()},
            **grades,
            "evidence_scope": "NA" if error else "",
            "outside_corpus_legal_score": "NA" if error else "",
        }


def write_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        writer.writerows({field: spreadsheet_cell(row.get(field)) for field in fields} for row in rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=PILOT_FILE)
    parser.add_argument("--split", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--criteria", type=Path, help="JSONL nhãn kỳ vọng và cờ áp dụng theo ca.")
    parser.add_argument("--write-criteria", type=Path, help="Xuất tiêu chí dự thảo cho dev trước khi chạy.")
    parser.add_argument("--runs", type=Path, nargs="+")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--blind-map", type=Path, help="Xuất bảng giải mã riêng, giao người chấm tệp --output.")
    args = parser.parse_args(argv)
    if args.write_criteria:
        if args.split != "dev" or any((args.criteria, args.runs, args.output, args.blind_map)):
            parser.error("--write-criteria dành cho dev và dùng riêng với --cases.")
    elif not args.runs or not args.output or (args.split == "holdout" and not args.blind_map):
        parser.error("Cần --runs và --output. Tập giữ riêng cần thêm --blind-map.")
    try:
        cases = read_cases(args.cases)
        criteria = case_criteria(cases, args.criteria, split=args.split)
        if args.write_criteria:
            outside_repo(args.write_criteria)
            args.write_criteria.parent.mkdir(parents=True, exist_ok=True)
            with args.write_criteria.open("x", encoding="utf-8", newline="\n") as target:
                for row in criteria.values():
                    write_row(target, row)
            print(f"{len(criteria)} ca có tiêu chí dự thảo tại {args.write_criteria}.")
            return 0
        required_metadata = {
            "split": args.split, "cases_sha256": file_sha256(args.cases),
            "rubric_sha256": file_sha256(RUBRIC_FILE),
            "criteria_sha256": file_sha256(args.criteria) if args.criteria else None,
        }
        runs = []
        for path in args.runs:
            for row in read_objects(path):
                metadata = row.get("run_metadata")
                if args.split == "holdout" or metadata is not None:
                    if not metadata or any(metadata.get(key) != value for key, value in required_metadata.items()):
                        raise ValueError("Log không khớp tập ca, rubric hoặc tệp tiêu chí dùng lúc chạy.")
                runs.append(row)
        if not runs:
            raise ValueError("Tệp đầu ra không có lượt chạy nào.")
        rows = list(score_rows(cases, runs, criteria))
        outputs = [path for path in (args.output, args.blind_map) if path is not None]
        if len({path.resolve() for path in outputs}) != len(outputs):
            raise ValueError("Phiếu chấm và bảng giải mã cần hai đường dẫn khác nhau.")
        for path in outputs:
            outside_repo(path)
            if path.exists():
                raise ValueError(f"Tệp đã tồn tại: {path}.")
        if args.blind_map:
            secrets.SystemRandom().shuffle(rows)
            write_csv(args.blind_map, PRIVATE_FIELDS, rows)
        write_csv(args.output, REVIEW_FIELDS if args.blind_map else FIELDS, rows)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
    print(f"{len(rows)} dòng để chấm tại {args.output}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
