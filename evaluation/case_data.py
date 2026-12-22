"""Read case files and expose only evaluation inputs to answering systems."""

import json
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PILOT_FILE = PROJECT_ROOT / "data/cases/batches/son/pilot12.jsonl"
PRIVATE_DIR = PROJECT_ROOT / "data/cases/holdout_private"
INPUT_FIELDS = ("case_id", "situation", "question")


def read_objects(path):
    with Path(path).open(encoding="utf-8-sig") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as error:
                raise ValueError(f"{path}:{line_number}: {error}") from error
            if not isinstance(row, dict):
                raise ValueError(f"{path}:{line_number}: cần một đối tượng JSON.")
            yield row


def case_input(row):
    for field in INPUT_FIELDS:
        value = row.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{row.get('case_id', '?')}: thiếu hoặc sai kiểu {field}.")
    return {field: row[field].strip() for field in INPUT_FIELDS}


def read_cases(path):
    rows = list(read_objects(path))
    seen = set()
    for row in rows:
        case_id = case_input(row)["case_id"]
        if case_id in seen:
            raise ValueError(f"{path}: trùng case_id {case_id}.")
        seen.add(case_id)
    if not rows:
        raise ValueError(f"{path}: tệp ca rỗng.")
    return rows


def write_row(target, row):
    target.write(json.dumps(row, ensure_ascii=False) + "\n")
