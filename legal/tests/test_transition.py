"""Kiểm điểm gọi S04 trên dữ liệu và fixture đã duyệt."""

import json
import shutil
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from legal.service import resolve_case


PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURE = PROJECT_ROOT / "contracts/examples/SIM-CHUYEN-TIEP-01.json"
DATA_FILES = (
    "legal/rules/transition.json",
    "data/legal/versions.json",
    "data/legal/clauses.jsonl",
    "data/legal/sources.json",
)


class TransitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        case = json.loads(FIXTURE.read_text(encoding="utf-8"))
        cls.variants = {row["variant_id"]: row for row in case["variants"]}

    def check_variant(self, variant_id):
        variant = self.variants[variant_id]
        actual = resolve_case(deepcopy(variant["input"]))
        self.assertEqual(actual, variant["expected"])

    def case_a(self, **overrides):
        payload = deepcopy(self.variants["A"]["input"])
        payload["facts"].update(overrides)
        return payload

    def temporary_data_root(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        for relative in DATA_FILES:
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(PROJECT_ROOT / relative, target)
        return root

    def check_unresolved(self, result, state, reason_fragment, error_type=None):
        self.assertIn(reason_fragment, result["reason"])
        expected = {
            "state": state,
            "conclusion": "Không biết / Không có dữ liệu" if state == "no_evidence" else None,
            "reason": result["reason"],
            "applicable_versions": {"procedure": None, "authority": None},
            "evidence_ids": [],
            "missing_facts": [],
            "clarifying_question": None,
            "trace": [],
        }
        if error_type is not None:
            expected["error_type"] = error_type
        self.assertEqual(result, expected)

    def test_variant_a(self):
        self.check_variant("A")

    def test_variant_b(self):
        self.check_variant("B")

    def test_variant_c(self):
        self.check_variant("C")

    def test_accepted_on_transition_date(self):
        result = resolve_case(self.case_a(accepted_by_competent_authority_on="2024-08-01"))
        self.check_unresolved(result, "no_evidence", "phải trước mốc 2024-08-01")

    def test_issued_at_transition(self):
        result = resolve_case(self.case_a(issued_at_transition=True))
        self.check_unresolved(result, "no_evidence", "facts.issued_at_transition")

    def test_wrong_transition_date(self):
        result = resolve_case(self.case_a(transition_date="2024-08-02"))
        self.check_unresolved(result, "error", "facts.transition_date", "invalid_input")
        self.assertIn("2024-08-01", result["reason"])

    def test_other_intent_uses_its_own_facts(self):
        payload = self.case_a()
        payload["intent"] = "out_of_scope"
        for facts in (payload["facts"], {"land_type": "annual_crops"}):
            with self.subTest(facts=facts):
                result = resolve_case({**payload, "facts": facts})
                self.check_unresolved(result, "no_evidence", "'out_of_scope'")

    def test_invalid_booleans(self):
        for field, value in (
            ("issued_at_transition", 0),
            ("requests_law_2024", 1),
            ("requests_law_2024", "false"),
        ):
            with self.subTest(field=field, value=value):
                result = resolve_case(self.case_a(**{field: value}))
                self.check_unresolved(result, "error", f"facts.{field}", "invalid_input")

    def test_missing_request_flag_is_invalid(self):
        payload = self.case_a()
        del payload["facts"]["requests_law_2024"]
        self.check_unresolved(
            resolve_case(payload), "error", "facts.requests_law_2024", "invalid_input"
        )

    def test_dates_must_be_valid_iso(self):
        for field, value in (
            ("accepted_by_competent_authority_on", "20240731"),
            ("transition_date", "2024-02-30"),
        ):
            with self.subTest(field=field, value=value):
                result = resolve_case(self.case_a(**{field: value}))
                self.check_unresolved(result, "error", f"facts.{field}", "invalid_input")

    def test_missing_evidence_record(self):
        root = self.temporary_data_root()
        file = root / "data/legal/clauses.jsonl"
        evidence_id = "L24-D256-K2"
        retained = [
            line for line in file.read_text(encoding="utf-8").splitlines()
            if json.loads(line)["clause_id"] != evidence_id
        ]
        file.write_text("\n".join(retained) + "\n", encoding="utf-8")
        result = resolve_case(self.case_a(), project_root=root)
        self.check_unresolved(result, "error", evidence_id, "data_read")
        self.assertIn("clauses.jsonl", result["reason"])

    def test_missing_version_record(self):
        root = self.temporary_data_root()
        file = root / "data/legal/versions.json"
        content = json.loads(file.read_text(encoding="utf-8"))
        version_id = "V-L13-2014-07-01"
        content["versions"] = [
            row for row in content["versions"] if row["version_id"] != version_id
        ]
        file.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
        result = resolve_case(self.case_a(), project_root=root)
        self.check_unresolved(result, "error", version_id, "data_read")
        self.assertIn("versions.json", result["reason"])

    def test_corrupt_source_catalog(self):
        root = self.temporary_data_root()
        file = root / "data/legal/sources.json"
        file.write_text("{", encoding="utf-8")
        result = resolve_case(self.case_a(), project_root=root)
        self.check_unresolved(result, "error", "sources.json", "data_read")

    def test_alternate_root_resolves_date_from_version(self):
        root = self.temporary_data_root()
        file = root / "data/legal/versions.json"
        content = json.loads(file.read_text(encoding="utf-8"))
        version = next(row for row in content["versions"] if row["source_id"] == "L24")
        effective_date = "2024-08-02"
        version["general_effective_from"] = effective_date
        content["amendments"][0]["new_general_effective_from"] = effective_date
        file.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")

        payload = self.case_a(
            accepted_by_competent_authority_on="2024-08-01",
            transition_date=effective_date,
        )
        payload["case_id"] = "S04-VERIFY-ALTERNATE-ROOT"
        result = resolve_case(payload, project_root=str(root))
        self.assertEqual(result["state"], "answer")
        self.assertEqual(
            result["applicable_versions"],
            self.variants["A"]["expected"]["applicable_versions"],
        )
        self.assertIn(effective_date, result["trace"][0]["result"])
