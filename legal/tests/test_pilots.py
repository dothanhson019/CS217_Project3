"""Kiểm các pilot đã duyệt qua điểm gọi S04."""

import json
import shutil
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from legal.service import resolve_case


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PILOTS_PATH = PROJECT_ROOT / "data/cases/batches/son/pilot12.jsonl"
TRANSITION_EVIDENCE = ["L43_2024-D1-K2", "L24-D256-K2"]
VERSION_2013 = "V-L13-2014-07-01"
VERSION_2024 = "V-L24-2024-08-01"


def load_pilots():
    with PILOTS_PATH.open(encoding="utf-8") as stream:
        return {row["case_id"]: row for row in map(json.loads, stream)}


def transition_payload(case, **verified_facts):
    payload = {
        "case_id": case["case_id"],
        "question": case["question"],
        "intent": "transition",
        "facts": deepcopy(case["facts"]),
        "requested_purposes": list(case["requested_purposes"]),
    }
    payload["facts"].update(verified_facts)
    return payload


def pilot08_payload(case):
    # Bài nguồn mô tả cùng hồ sơ Tân Bình đã nộp, có phiếu hẹn trước mốc
    # và vẫn chưa được cấp giấy đầu tháng 10. Ngày tiếp nhận cụ thể chưa biết.
    payload = transition_payload(case, accepted_before_transition=True)
    del payload["facts"]["observed_unissued_at_publication"]
    return payload


class PilotTransitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = load_pilots()

    def assert_transition_trace(self, result):
        self.assertEqual(result["evidence_ids"], TRANSITION_EVIDENCE)
        self.assertEqual([step["step_id"] for step in result["trace"]], [
            "check_effective_date", "check_transition_conditions",
            "select_authority", "select_procedure",
        ])
        self.assertEqual(result["trace"][0]["evidence_ids"], TRANSITION_EVIDENCE[:1])
        self.assertIn("2024-08-01", result["trace"][0]["result"])
        for step in result["trace"]:
            self.assertLessEqual(set(step["evidence_ids"]), set(result["evidence_ids"]))
        self.assertEqual(
            result["trace"][2]["applicable_versions"]["authority"],
            "V-L24-2024-08-01",
        )

    def test_pilot_07_authority_only(self):
        case = self.cases["PILOT-07"]
        result = resolve_case(transition_payload(case), project_root=PROJECT_ROOT)
        expected = case["expected"]
        for key in ("state", "applicable_versions", "evidence_ids",
                    "missing_facts", "clarifying_question"):
            self.assertEqual(result[key], expected[key])
        self.assertIn("thẩm quyền", result["conclusion"].casefold())
        self.assertIn("31/2024/QH15", result["conclusion"])
        self.assert_transition_trace(result)
        self.assertIn("2023-06-23", result["trace"][1]["result"])
        self.assertIn("ngoài mục đích hỏi", result["trace"][3]["result"])
        self.assertNotIn("requests_law_2024", result["trace"][2]["fact_fields"])

    def test_pilot_08_confirmed_before_transition_without_exact_date(self):
        case = self.cases["PILOT-08"]
        payload = pilot08_payload(case)
        self.assertEqual(payload["facts"], {
            "accepted_by_competent_authority_on": None,
            "accepted_before_transition": True,
            "promised_result_on": "2024-07-03",
            "transition_date": "2024-08-01",
            "issued_at_transition": False,
            "requests_law_2024": None,
        })
        result = resolve_case(payload)
        expected = case["expected"]
        for key in ("state", "applicable_versions", "evidence_ids",
                    "missing_facts", "clarifying_question"):
            self.assertEqual(result[key], expected[key])
        self.assertIn("31/2024/QH15", result["conclusion"])
        self.assert_transition_trace(result)
        conditions = result["trace"][1]
        self.assertIn("accepted_before_transition", conditions["fact_fields"])
        self.assertIn("Ngày tiếp nhận cụ thể chưa xác định", conditions["result"])
        self.assertIn("2024-07-03 là ngày hẹn", conditions["result"])
        self.assertIn("bên gọi đối chiếu từ cùng hồ sơ", conditions["result"])

    def test_pilot_08_changes_procedure_from_the_request(self):
        for request, procedure in (
            (True, "V-L24-2024-08-01"), (False, "V-L13-2014-07-01"),
        ):
            with self.subTest(request=request):
                payload = pilot08_payload(self.cases["PILOT-08"])
                payload["case_id"] = "ALTERNATE-CASE"
                payload["facts"]["requests_law_2024"] = request
                result = resolve_case(payload)
                self.assertEqual(result["state"], "answer")
                self.assertEqual(result["applicable_versions"]["procedure"], procedure)
                self.assertEqual(result["trace"][3]["applicable_versions"]["procedure"], procedure)
                self.assertIsNone(result["clarifying_question"])
                self.assert_transition_trace(result)

    def test_appointment_alone_does_not_establish_intake(self):
        for override in ({}, {"accepted_before_transition": None}):
            with self.subTest(override=override):
                payload = transition_payload(self.cases["PILOT-08"], **override)
                result = resolve_case(payload)
                self.assertEqual(result["state"], "need_clarification")
                self.assertEqual(result["missing_facts"], ["accepted_before_transition"])
                self.assertEqual(result["applicable_versions"], {"procedure": None, "authority": None})
                self.assertIn("2024-08-01", result["clarifying_question"])
                self.assertEqual(len(result["trace"]), 2)

    def test_intake_date_and_relation_must_agree(self):
        payload = transition_payload(self.cases["PILOT-07"])
        payload["facts"]["accepted_before_transition"] = False
        result = resolve_case(payload)
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("mâu thuẫn", result["reason"])

    def test_late_or_already_issued_is_outside_transition(self):
        for change in (
            {"accepted_by_competent_authority_on": "2024-08-02", "accepted_before_transition": False},
            {"accepted_before_transition": False},
            {"issued_at_transition": True},
        ):
            with self.subTest(change=change):
                payload = pilot08_payload(self.cases["PILOT-08"])
                payload["facts"].update(change)
                self.assertEqual(resolve_case(payload)["state"], "no_evidence")

    def test_invalid_purpose_and_intake_flag(self):
        payload = pilot08_payload(self.cases["PILOT-08"])
        payload["requested_purposes"] = ["authority", "authority"]
        self.assertEqual(resolve_case(payload)["error_type"], "invalid_input")
        payload = pilot08_payload(self.cases["PILOT-08"])
        payload["facts"]["accepted_before_transition"] = 1
        result = resolve_case(payload)
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertIn("accepted_before_transition", result["reason"])

    def test_non_eligible_application_type(self):
        payload = transition_payload(self.cases["PILOT-07"])
        payload["facts"]["application_type"] = "land_conversion"
        self.assertEqual(resolve_case(payload)["state"], "no_evidence")


def land_payload(case, intent):
    payload = {
        "case_id": case["case_id"],
        "question": case["question"],
        "intent": intent,
        "facts": deepcopy(case["facts"]),
    }
    if intent in ("registration", "certificate", "limit"):
        # Các câu pilot thuộc ba nhánh này nêu rõ Luật Đất đai 2024.
        payload["legal_version_id"] = VERSION_2024
    return payload


class PilotLandRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = load_pilots()

    def check_case(self, case_id, intent):
        case = self.cases[case_id]
        result = resolve_case(land_payload(case, intent))
        expected = case["expected"]
        for key in ("state", "conclusion", "applicable_versions", "evidence_ids",
                    "missing_facts", "clarifying_question", "comparison_by_version"):
            self.assertEqual(result.get(key), expected.get(key), key)
        self.assertTrue(result["trace"])
        self.assertEqual(
            {ref for step in result["trace"] for ref in step["evidence_ids"]},
            set(result["evidence_ids"]),
        )
        return result

    def test_pilot_01_transfer_registration(self):
        self.check_case("PILOT-01", "registration")

    def test_pilot_02_first_registration(self):
        self.check_case("PILOT-02", "registration")

    def test_pilot_03_exchange_document_conditions(self):
        result = self.check_case("PILOT-03", "certificate")
        self.assertIn("Năm lập giấy 1990", result["trace"][0]["result"])

    def test_pilot_04_stable_use_clarification(self):
        self.check_case("PILOT-04", "certificate")

    def test_pilot_05_compare_gift_registration(self):
        self.check_case("PILOT-05", "compare")

    def test_pilot_06_compare_inheritance_start_events(self):
        self.check_case("PILOT-06", "compare")

    def test_pilot_09_mekong_delta_limit(self):
        self.check_case("PILOT-09", "limit")

    def test_pilot_10_other_region_limit(self):
        self.check_case("PILOT-10", "limit")

    def test_pilot_11_historical_sanction(self):
        result = self.check_case("PILOT-11", "sanction")
        self.assertIn("206 ngày", result["trace"][1]["result"])
        self.assertIn("2026-04-17", result["trace"][2]["result"])

    def test_categorizes_use_on_both_sides_of_cutoff(self):
        for started_on, clause_id in (
            ("1980-12-17", "L24-D138-K1"), ("1980-12-18", "L24-D138-K2"),
        ):
            with self.subTest(started_on=started_on):
                payload = land_payload(self.cases["PILOT-04"], "certificate")
                payload["case_id"] = "ANOTHER-CERTIFICATE-CASE"
                payload["facts"]["stable_use_start_on"] = started_on
                result = resolve_case(payload)
                self.assertEqual(result["state"], "answer")
                self.assertEqual(result["evidence_ids"], [clause_id])

    def test_sanction_requires_more_than_thirty_days(self):
        payload = land_payload(self.cases["PILOT-11"], "sanction")
        payload["facts"]["unregistered_through_on"] = "2025-10-16"
        result = resolve_case(payload)
        self.assertEqual(result["state"], "no_evidence")
        self.assertIn("30 ngày", result["reason"])

    def test_sanction_switches_out_of_original_version_at_amendment(self):
        payload = land_payload(self.cases["PILOT-11"], "sanction")
        payload["facts"]["sanction_decision_on"] = "2026-08-31"
        result = resolve_case(payload)
        self.assertEqual(result["state"], "no_evidence")
        self.assertIn("2026-08-31", result["reason"])
        self.assertEqual(result["evidence_ids"], [])

    def test_pilot_12_planned_corpus_only(self):
        case = self.cases["PILOT-12"]
        self.assertEqual(case["review"]["data_status"], "pending_actual_index")
        self.assertFalse(case["review"]["index_check"]["actual_grading_index_verified"])
        index = PROJECT_ROOT / "data/legal/clauses.jsonl"
        with index.open(encoding="utf-8") as stream:
            clauses = list(map(json.loads, stream))
        fields = ("source_id", "version_id", "article", "clause", "point")
        for counter in case["expected"]["review_only_counterevidence"]:
            self.assertFalse(any(all(row[k] == counter[k] for k in fields) for row in clauses))
        result = resolve_case(land_payload(case, "sanction"))
        self.assertEqual(result["state"], case["expected"]["state"])
        self.assertEqual(result["conclusion"], case["expected"]["conclusion"])
        self.assertEqual(result["evidence_ids"], [])
        self.assertIn("Nhánh xử phạt S04", result["reason"])


    def test_unknown_registration_status_requires_clarification(self):
        case = self.cases["PILOT-02"]
        payload = land_payload(case, "registration")
        payload["facts"]["land_registered"] = None
        result = resolve_case(payload)
        self.assertEqual(result["state"], "need_clarification")
        self.assertEqual(result["missing_facts"], ["land_registered"])
        self.assertEqual(result["clarifying_question"], "Thửa đất đã đăng ký đất đai hay chưa?")
        payload["facts"]["land_registered"] = False
        self.assertEqual(resolve_case(payload)["evidence_ids"], case["expected"]["evidence_ids"])

    def test_null_exchange_document_year_preserves_stable_use_route(self):
        case = self.cases["PILOT-04"]
        payload = land_payload(case, "certificate")
        payload["facts"]["exchange_document_year"] = None
        result = resolve_case(payload)
        for field in ("state", "missing_facts", "clarifying_question", "evidence_ids"):
            self.assertEqual(result[field], case["expected"][field])

    def test_explicit_exchange_document_question_with_unknown_year(self):
        case = self.cases["PILOT-03"]
        payload = land_payload(case, "certificate")
        payload["facts"].update(
            certificate_topic="exchange_document_conditions", exchange_document_year=None,
        )
        result = resolve_case(payload)
        self.assertEqual(result["state"], "answer")
        self.assertEqual(result["evidence_ids"], case["expected"]["evidence_ids"])
        self.assertIn("Cần xác định ngày lập giấy", result["reason"])

    def test_unknown_comparison_transaction_with_null_inheritance_date(self):
        payload = {
            "case_id": "COMPARE-UNKNOWN",
            "question": "Tôi muốn so sánh quy định của hai luật.",
            "intent": "compare",
            "facts": {"inheritance_procedure_on": None},
        }
        result = resolve_case(payload)
        self.assertEqual(result["state"], "need_clarification")
        self.assertEqual(result["missing_facts"], ["transaction"])
        self.assertEqual(
            result["clarifying_question"], "Bạn muốn so sánh quy định cho loại giao dịch nào?",
        )
        payload["facts"]["transaction"] = "inheritance"
        result = resolve_case(payload)
        expected = self.cases["PILOT-06"]["expected"]
        self.assertEqual(result["state"], "answer")
        self.assertEqual(result["comparison_by_version"], expected["comparison_by_version"])

    def test_2013_registration_has_no_2024_evidence(self):
        payload = land_payload(self.cases["PILOT-01"], "registration")
        payload.update(
            question="Theo Luật Đất đai 2013, đăng ký chuyển nhượng năm 2023 thuộc loại nào?",
            legal_version_id=VERSION_2013,
            legal_as_of="2023-06-01",
        )
        payload["facts"]["transaction_on"] = "2023-06-01"
        result = resolve_case(payload)
        self.assertEqual(result["state"], "no_evidence")
        self.assertIn(VERSION_2013, result["reason"])
        self.assertEqual(result["evidence_ids"], [])
        del payload["legal_version_id"]
        self.assertEqual(resolve_case(payload), result)

    def test_single_law_routes_require_legal_context(self):
        for case_id, intent in (
            ("PILOT-01", "registration"), ("PILOT-03", "certificate"), ("PILOT-09", "limit"),
        ):
            with self.subTest(intent=intent):
                payload = land_payload(self.cases[case_id], intent)
                payload["legal_version_id"] = None
                result = resolve_case(payload)
                self.assertEqual(result["state"], "need_clarification")
                self.assertEqual(result["missing_facts"], ["legal_version_id"])
                self.assertIn("ngày áp dụng pháp luật", result["clarifying_question"])
                self.assertEqual(result["evidence_ids"], [])

    def test_single_law_selects_at_effective_date_from_catalog(self):
        case = self.cases["PILOT-03"]
        payload = land_payload(case, "certificate")
        del payload["legal_version_id"]
        payload["legal_as_of"] = "2024-08-01"
        result = resolve_case(payload)
        self.assertEqual(result["state"], "answer")
        self.assertEqual(result["evidence_ids"], case["expected"]["evidence_ids"])
        payload["legal_as_of"] = "2024-07-31"
        self.assertEqual(resolve_case(payload)["state"], "no_evidence")

    def test_single_law_rejects_invalid_or_conflicting_context(self):
        case = self.cases["PILOT-03"]
        for fields, invalid_field in (
            ({"legal_version_id": 2024}, "legal_version_id"),
            ({"legal_version_id": "V-UNKNOWN"}, "legal_version_id"),
            ({"legal_as_of": "2024-02-30"}, "legal_as_of"),
            ({"legal_as_of": "20240801"}, "legal_as_of"),
            ({"legal_as_of": "2023-06-01"}, "mâu thuẫn"),
        ):
            with self.subTest(fields=fields):
                payload = land_payload(case, "certificate")
                payload.update(fields)
                result = resolve_case(payload)
                self.assertEqual(result["state"], "error")
                self.assertEqual(result["error_type"], "invalid_input")
                self.assertIn(invalid_field, result["reason"])

    def test_malformed_amendment_is_reported_as_data_read_error(self):
        payload = land_payload(self.cases["PILOT-11"], "sanction")
        with TemporaryDirectory(prefix="cs217-p06-") as folder:
            root = Path(folder)
            for rel in ("versions.json", "sources.json", "clauses.jsonl"):
                path = root / "data/legal" / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(PROJECT_ROOT / "data/legal" / rel, path)
            path = root / "data/legal/versions.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            amendment = next(
                row for row in data["amendments"]
                if row.get("target_version_id") == "V-ND123-2024-10-04"
            )
            amendment["target_provision"] = "Điều 16 khoản 2"
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            result = resolve_case(payload, project_root=root)
        self.assertEqual(result["state"], "error")
        self.assertEqual(result["error_type"], "data_read")
        self.assertIn("versions.json", result["reason"])
        self.assertIn("target_provision", result["reason"])
        self.assertEqual(result["evidence_ids"], [])
        self.assertEqual(resolve_case(payload)["state"], "answer")
