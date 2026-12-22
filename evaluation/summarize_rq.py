"""Decode completed scorecards and export RQ1–RQ3 tables as CSV."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from .make_scorecard import (
    APPLICABILITY_FIELDS, EVIDENCE_SCOPES, GRADE_FIELDS, OUTSIDE_SCOPES, PRIVATE_FIELDS, write_csv,
)
from .protocol import DIMENSIONS, STATES, SYSTEM_LABELS, SYSTEMS, outside_repo


OBSERVED_STATES = (*STATES, "error", "unclassifiable")
ASSESSMENT_FIELDS = ("observed_state", *GRADE_FIELDS, "evidence_scope", "outside_corpus_legal_score")
FROZEN_FIELDS = ("expected_state_final", *APPLICABILITY_FIELDS)


def read_csvs(paths, required):
    rows = {}
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            if not reader.fieldnames or not {"blind_id", *required}.issubset(reader.fieldnames):
                raise ValueError(f"Thiếu cột bắt buộc trong {path}.")
            for row in reader:
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(f"Dòng {reader.line_num} sai số cột trong {path}.")
                blind_id = row["blind_id"].strip()
                if not blind_id or blind_id in rows:
                    raise ValueError(f"Dòng {reader.line_num} thiếu hoặc trùng mã chấm trong {path}.")
                rows[blind_id] = {key: value.strip() for key, value in row.items()}
    return rows


def check_score(blind_id, row):
    expected, observed = row["expected_state_final"], row["observed_state"]
    if expected not in STATES or observed not in OBSERVED_STATES:
        raise ValueError(f"{blind_id}: thiếu hoặc sai nhãn kỳ vọng/hành vi quan sát.")
    error = row["run_status"] == "error"
    if (observed == "error") != error:
        raise ValueError(f"{blind_id}: observed_state error phải khớp với trạng thái kỹ thuật.")
    for dimension in DIMENSIONS:
        applies = row[f"{dimension}_applies"]
        score = row[f"{dimension}_score"]
        reason = row[f"{dimension}_na_reason"]
        if applies not in ("0", "1"):
            raise ValueError(f"{blind_id}: cờ áp dụng {dimension} phải là 0 hoặc 1.")
        na_reason = "not_applicable" if applies == "0" else ("technical_error" if error else "")
        allowed = ("NA",) if na_reason else ("", "0", "1")
        if score not in allowed or reason != na_reason:
            raise ValueError(f"{blind_id}: kiểm tra điểm và lý do NA của chiều {dimension}.")
    if row["state_score"] == "1" and observed != expected:
        raise ValueError(f"{blind_id}: điểm trạng thái 1 yêu cầu hành vi khớp nhãn kỳ vọng.")
    scope = row["evidence_scope"]
    if scope not in (("NA",) if error else EVIDENCE_SCOPES):
        raise ValueError(f"{blind_id}: thiếu hoặc sai phạm vi căn cứ.")
    legal_scores = ("0", "1") if scope in OUTSIDE_SCOPES else ("NA",)
    if row["outside_corpus_legal_score"] not in legal_scores:
        raise ValueError(f"{blind_id}: kiểm tra điểm đúng pháp lý khi dẫn ngoài kho.")


def decode(scored, mapping):
    if not mapping or mapping.keys() != scored.keys():
        raise ValueError("Phiếu đã chấm cần đủ đúng các mã trong bảng giải mã và mỗi mã xuất hiện một lần.")
    indexed = {}
    cases = {}
    for blind_id, metadata in mapping.items():
        grade = scored[blind_id]
        if any(metadata[field] != grade[field] for field in FROZEN_FIELDS):
            raise ValueError(f"{blind_id}: nhãn hoặc cờ áp dụng đã thay đổi từ lúc lập phiếu.")
        case_id, system = metadata["case_id"], metadata["system_id"]
        if not case_id or system not in SYSTEMS or (case_id, system) in indexed:
            raise ValueError("Bảng giải mã có ca/cấu hình thiếu hoặc trùng.")
        fixed = tuple(metadata[field] for field in ("split", "case_owner", *FROZEN_FIELDS))
        if cases.setdefault(case_id, fixed) != fixed:
            raise ValueError(f"{case_id}: nhãn, tập, người soạn hoặc cờ áp dụng khác nhau giữa các cấu hình.")
        row = {**metadata, **{field: grade[field] for field in ASSESSMENT_FIELDS},
               "reviewer_note": grade.get("reviewer_note", "")}
        check_score(blind_id, row)
        observed, reported = row["observed_state"], row["reported_state"]
        row["state_mismatch"] = int(observed != reported) if reported and observed != "error" else "NA"
        row["scope_label_match"] = int(observed == row["expected_state_final"])
        indexed[case_id, system] = row
    if indexed.keys() != {(case_id, system) for case_id in cases for system in SYSTEMS}:
        raise ValueError("Cần đủ bốn cấu hình A/B/R/H cho mỗi ca, gồm cả lượt lỗi.")
    splits = {fixed[0] for fixed in cases.values()}
    if splits not in ({"dev"}, {"holdout"}):
        raise ValueError("Mỗi báo cáo dùng một tập dev hoặc holdout.")
    if splits == {"holdout"}:
        if Counter(fixed[1] for fixed in cases.values()) != {"son": 40, "viet": 30}:
            raise ValueError("Báo cáo giữ riêng cần đủ 40 ca Sơn và 30 ca Việt.")
        by_system = {}
        for system in SYSTEMS:
            settings = {row["settings"] for (_, system_id), row in indexed.items() if system_id == system}
            if len(settings) != 1 or settings & {"", "null"}:
                raise ValueError(f"{system}: cần một cấu hình thực chạy nhất quán trên tập giữ riêng.")
            by_system[system] = json.loads(settings.pop())
        basic, full = by_system["basic_rag"], by_system["full"]
        if basic.get("llm") != by_system["llm_a"].get("llm"):
            raise ValueError("A và R cần cùng cấu hình mô hình.")
        index_keys = ("index_manifest_sha256", "corpus_sha256", "top_k", "parameters")
        if any(basic.get(key) != full.get(key) for key in index_keys):
            raise ValueError("R và H cần dùng cùng kho, chỉ mục và tham số truy xuất nền.")
    return indexed, cases


def percent(numerator, denominator):
    return round(100 * numerator / denominator, 4) if denominator else "NA"


def dimension_stats(rows, dimension):
    scores = Counter(row[f"{dimension}_score"] for row in rows)
    graded = scores["1"] + scores["0"]
    reasons = Counter(row[f"{dimension}_na_reason"] for row in rows)
    return {
        "cases": len(rows), "applicable": sum(row[f"{dimension}_applies"] == "1" for row in rows),
        "graded": graded, "ungraded": scores[""], "n1": scores["1"], "n0": scores["0"],
        "na_not_applicable": reasons["not_applicable"], "na_technical_error": reasons["technical_error"],
        "errors": sum(row["run_status"] == "error" for row in rows),
        "fallbacks": sum(row["fallback_used"] == "1" for row in rows),
        "accuracy_pct": percent(scores["1"], graded),
    }


def pair_stats(left, right, dimension):
    key = f"{dimension}_score"
    pairs = [(a[key], b[key]) for a, b in zip(left, right) if a[key] in ("0", "1") and b[key] in ("0", "1")]
    count = len(pairs)
    left_pass = sum(a == "1" for a, _ in pairs)
    right_pass = sum(b == "1" for _, b in pairs)
    return {
        "paired_cases": count, "left_n1": left_pass, "right_n1": right_pass,
        "left_paired_pct": percent(left_pass, count), "right_paired_pct": percent(right_pass, count),
        "right_minus_left_pp": percent(right_pass - left_pass, count),
    }


def fully_correct(row):
    return row["run_status"] != "error" and row["conclusion_score"] == "1" and all(
        row[f"{dimension}_applies"] == "0" or row[f"{dimension}_score"] == "1"
        for dimension in ("version", "evidence")
    )


def build_tables(indexed, cases):
    names = ("dimension_scores", "rq1_a_r", "rq2_dimension_pairs", "rq2_full_correct",
             "rq3_confusion", "rq3_behaviors", "rq3_outside_corpus", "execution_counts")
    tables = {name: [] for name in names}
    comparisons = [("A", "R", DIMENSIONS, "rq1_a_r")]
    comparisons.extend(
        (label, "H", ("conclusion", "version", "evidence"), "rq2_dimension_pairs")
        for label in ("A", "B", "R")
    )
    groups = {"all": list(cases)}
    for owner in ("son", "viet"):
        owner_cases = [case_id for case_id, fixed in cases.items() if fixed[1] == owner]
        if owner_cases:
            groups[owner] = owner_cases
    split = next(iter(cases.values()))[0]
    for group, ids in groups.items():
        context = {"split": split, "group": group}
        by_system = {label: [indexed[case_id, system] for case_id in ids] for system, label in SYSTEM_LABELS.items()}
        dimensions = {}
        full = {}
        for label, rows in by_system.items():
            scope = {**context, "system": label}
            for dimension in DIMENSIONS:
                stats = dimension_stats(rows, dimension)
                dimensions[label, dimension] = stats
                tables["dimension_scores"].append({**scope, "dimension": dimension, **stats})
            tables["execution_counts"].append({
                **scope, "cases": len(rows), "errors": dimensions[label, "state"]["errors"],
                "fallbacks": dimensions[label, "state"]["fallbacks"],
                "attempts": sum(int(row["attempt_count"]) for row in rows)
                if all(row["attempt_count"] for row in rows) else "NA",
                "retried_cases": sum(row["attempt_count"] == "2" for row in rows)
                if all(row["attempt_count"] for row in rows) else "NA",
                "model_calls": sum(int(row["model_call_count"]) for row in rows)
                if all(row["model_call_count"] for row in rows) else "NA",
            })
            for expected in STATES:
                subset = [row for row in rows if row["expected_state_final"] == expected]
                counts = Counter(row["observed_state"] for row in subset)
                tables["rq3_confusion"].append({
                    **scope, "expected": expected, **{state: counts[state] for state in OBSERVED_STATES},
                    "total": len(subset),
                })
                if expected == "answer":
                    full[label] = (sum(map(fully_correct, subset)), len(subset))
                else:
                    metric = "correct_clarification" if expected == "need_clarification" else "correct_no_evidence"
                    score_key = "clarification_score" if expected == "need_clarification" else "state_score"
                    numerator = sum(row["observed_state"] == expected and row[score_key] == "1" for row in subset)
                    tables["rq3_behaviors"].append({
                        **scope, "metric": metric, "numerator": numerator, "denominator": len(subset),
                        "accuracy_pct": percent(numerator, len(subset)),
                    })
                if label in ("A", "B"):
                    outside = [row for row in subset if row["evidence_scope"] in OUTSIDE_SCOPES]
                    tables["rq3_outside_corpus"].append({
                        **scope, "expected": expected, "cases": len(subset), "citing_outside": len(outside),
                        "scope_unverified": sum(row["evidence_scope"] == "unverified" for row in subset),
                        **{f"legal_{legal}_label_match_{match}": sum(
                            row["outside_corpus_legal_score"] == str(legal) and row["scope_label_match"] == match
                            for row in outside
                        ) for legal in (0, 1) for match in (0, 1)},
                    })
        for left, right, dims, table in comparisons:
            for dimension in dims:
                tables[table].append({
                    **context, "dimension": dimension, "left": left, "right": right,
                    "left_all_graded_pct": dimensions[left, dimension]["accuracy_pct"],
                    "right_all_graded_pct": dimensions[right, dimension]["accuracy_pct"],
                    **pair_stats(by_system[left], by_system[right], dimension),
                })
        for label, (numerator, denominator) in full.items():
            tables["rq2_full_correct"].append({
                **context, "system": label, "numerator": numerator, "denominator": denominator,
                "accuracy_pct": percent(numerator, denominator),
                "h_minus_system_pp": percent(full["H"][0] - numerator, denominator) if label != "H" else "NA",
            })
    tables["scored_decoded_private"] = list(indexed.values())
    return tables


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scored", nargs="+", required=True, type=Path)
    parser.add_argument("--blind-map", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        outside_repo(args.output_dir)
        scored = read_csvs(args.scored, (*FROZEN_FIELDS, *ASSESSMENT_FIELDS))
        mapping = read_csvs([args.blind_map], PRIVATE_FIELDS)
        indexed, cases = decode(scored, mapping)
        tables = build_tables(indexed, cases)
        for table in tables:
            if (args.output_dir / f"{table}.csv").exists():
                raise ValueError(f"Bảng {table}.csv đã tồn tại. Chọn thư mục đầu ra mới.")
        for table, rows in tables.items():
            write_csv(args.output_dir / f"{table}.csv", tuple(rows[0]), rows)
    except (ValueError, OSError, csv.Error) as error:
        parser.exit(1, f"{error}\n")
    print(f"Đã xuất {len(tables)} bảng từ {len(cases)} ca, {len(indexed)} lượt tại {args.output_dir}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
