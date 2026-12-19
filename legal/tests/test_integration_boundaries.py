"""Kiểm hồi quy S04 với hồ sơ kỹ thuật, độc lập với bộ câu hỏi đánh giá."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from legal import versioning
from legal.service import prepare_case, resolve_case
from legal.versioning import L13, L24


def request(intent, **facts):
    data = dict(case_id="probe", intent=intent, question="", facts=facts)
    if intent in ("certificate", "registration", "limit"):
        data["legal_version_id"] = L24
    return data


def transition(**changes):
    facts = dict(accepted_by_competent_authority_on=None, transition_date="2024-08-01",
                 issued_at_transition=False, requests_law_2024=None)
    return {**request("transition", **{**facts, **changes}), "requested_purposes": ["procedure"]}


def period(**changes):
    return resolve_case(request("certificate", has_land_rights_documents=False, **changes))


def succession(**changes):
    return resolve_case(request("compare", transaction="inheritance", **changes))


class TimeAndScopeTests(unittest.TestCase):
    def test_residential_upper_bound_and_unrelated_record(self):
        result = period(land_use=" RESIDENTIAL ", use_before_1993_cutoff=True, cadastral_record_year=1971)
        self.assertEqual(result["missing_facts"], ["stable_use_start_on"])
        self.assertIsNone(result["conclusion"])
        for text in ("mục đích ở", "18/12/1980", "trước ngày 15/10/1993"):
            self.assertIn(text, result["clarifying_question"])
        fields = result["trace"][0]["fact_fields"]
        self.assertNotIn("cadastral_record_year", fields)
        self.assertIn("use_before_1993_cutoff", fields)

    def test_unknown_use_and_tighter_bound(self):
        result = period(stable_use_started_before_year=1989, use_before_1993_cutoff=True)
        self.assertNotIn("mục đích ở", result["clarifying_question"])
        self.assertIn("trước năm 1989", result["clarifying_question"])
        self.assertNotIn("15/10/1993", period()["clarifying_question"])
        self.assertEqual(period()["trace"][0]["fact_fields"], ["has_land_rights_documents"])

    def test_dates_on_both_cutoffs(self):
        for day, ref in (("1980-12-17", "L24-D138-K1"), ("1980-12-18", "L24-D138-K2"),
                         ("1993-10-14", "L24-D138-K2")):
            r = period(stable_use_start_on=day, use_before_1993_cutoff=True)
            self.assertEqual(r["evidence_ids"], [ref])
        self.assertEqual(period(stable_use_start_on="1993-10-15")["state"], "no_evidence")
        self.assertEqual(period(use_before_1993_cutoff=False)["state"], "no_evidence")

    def test_inconsistent_time_inputs(self):
        for changes in (dict(stable_use_start_on="1993-10-15", use_before_1993_cutoff=True),
                        dict(stable_use_started_before_year=1993, use_before_1993_cutoff=False),
                        dict(use_before_1993_cutoff=1), dict(land_use=[])):
            self.assertEqual(period(**changes)["error_type"], "invalid_input")

    def test_document_dates_are_not_execution(self):
        data = request("certificate", certificate_topic="exchange_document_conditions",
                       document_dated_on="1992-12-02", commune_and_cooperative_confirmed_on="1996-01-17")
        r = resolve_case(data)
        for text in ("02/12/1992", "17/01/1996", "Không thể suy ngày ký", "đúng phần đất"):
            self.assertIn(text, r["conclusion"])
        self.assertEqual(set(r["trace"][0]["fact_fields"]), set(data["facts"]))

    def test_actual_signature_not_inferred_from_year(self):
        for day, phrase in (("1993-10-14", "giai đoạn trước"), ("1993-10-15", "giai đoạn từ")):
            r = resolve_case(request("certificate", exchange_document_year=1991, actual_signature_on=day))
            self.assertIn(phrase, r["conclusion"])
            self.assertIn("khác năm ký", r["reason"])
        for key in ("document_dated_on", "actual_signature_on", "commune_and_cooperative_confirmed_on"):
            bad = request("certificate", exchange_document_year=1987, **{key: "1991-02-29"})
            self.assertEqual(resolve_case(bad)["error_type"], "invalid_input")

    def test_inheritance_registration_and_conflict(self):
        d = request("registration", has_certificate=True, transaction="inheritance")
        r = resolve_case(d)
        for phrase in ("biến động", "đã có Giấy chứng nhận", "thừa kế"):
            self.assertIn(phrase, r["conclusion"])
        d["facts"]["land_registered"] = False
        self.assertEqual(resolve_case(d)["error_type"], "invalid_input")

    def test_sequence_limits_both_sides(self):
        d = request("compare", transaction="gift", has_certificate=True, gift_sequence=4)
        r = resolve_case(d)
        for side in r["comparison_by_version"]:
            self.assertIn("thứ 4", side["conclusion"])
        for invalid in (True, 0, -1, 1.5):
            d["facts"]["gift_sequence"] = invalid
            self.assertEqual(resolve_case(d)["error_type"], "invalid_input")

    def test_judgment_date_only_on_new_side(self):
        r = succession(court_level="appeal", court_decision_effective_on="2026-02-07")
        old, new = r["comparison_by_version"]
        self.assertIn("chưa xác định", old["conclusion"])
        self.assertNotIn("07/02/2026", old["conclusion"])
        self.assertIn("phúc thẩm", new["conclusion"])
        self.assertIn("07/02/2026", new["conclusion"])
        self.assertNotIn("court_decision_effective_on", r["trace"][0]["fact_fields"])
        self.assertIn("court_decision_effective_on", r["trace"][1]["fact_fields"])

    def test_separate_inheritance_events(self):
        r = succession(actual_inheritance_division_completed_on="2026-03-01",
                       court_decision_effective_on="2026-01-25")
        old, new = r["comparison_by_version"]
        self.assertIn("01/03/2026", old["conclusion"])
        self.assertIn("25/01/2026", new["conclusion"])
        self.assertNotIn("phúc thẩm", new["conclusion"])
        r = succession(inheritance_divided_on="2026-03-01")
        self.assertTrue(all("01/03/2026" in s["conclusion"] for s in r["comparison_by_version"]))

    def test_no_substitution_of_procedure_or_delivery(self):
        r = succession(inheritance_procedure_on="2024-06-21", certificate_delivery_on="2024-07-06")
        self.assertNotIn("21/06/2024", r["conclusion"])
        self.assertNotIn("06/07/2024", r["conclusion"])

    def test_division_aliases_and_invalid_dates(self):
        r = succession(actual_inheritance_division_completed_on="2026-03-01",
                       inheritance_divided_on="2026-03-02")
        self.assertEqual(r["error_type"], "invalid_input")
        for key in ("court_decision_effective_on", "inheritance_divided_on",
                    "actual_inheritance_division_completed_on"):
            self.assertEqual(succession(**{key: "2025-02-29"})["error_type"], "invalid_input")


class IntakeTests(unittest.TestCase):
    def test_sent_or_appointment_does_not_establish_acceptance(self):
        d = transition(application_type="certificate_issuance", application_sent_before_transition=True,
                       promised_result_on="2024-06-21")
        r = resolve_case(d)
        self.assertIsNone(r["conclusion"])
        self.assertEqual(r["missing_facts"], ["accepted_before_transition"])
        self.assertIn("chính hồ sơ xin cấp Giấy chứng nhận", r["clarifying_question"])
        self.assertIn("trước ngày 01/08/2024", r["clarifying_question"])
        self.assertEqual(r["applicable_versions"], dict(procedure=None, authority=None))

    def test_intake_names_only_a_known_type(self):
        for kind, name in ((None, "chính hồ sơ này"), ("land_registration", "đăng ký đất đai"),
                           ("asset_registration", "đăng ký tài sản")):
            r = resolve_case(transition(application_type=kind))
            self.assertIn(name, r["clarifying_question"])
            self.assertNotIn("xin cấp Giấy chứng nhận", r["clarifying_question"])

    def test_follow_up_requests_same_file(self):
        d = transition(accepted_before_transition=True, certificate_issued_on="2025-12-10")
        r = resolve_case(d)
        self.assertIn("chính hồ sơ này", r["clarifying_question"])
        self.assertEqual(r["missing_facts"], ["requests_law_2024"])
        self.assertIsNone(r["applicable_versions"]["procedure"])
        for request_law, law in ((False, L13), (True, L24)):
            d["facts"]["requests_law_2024"] = request_law
            o = resolve_case(d)
            self.assertEqual(o["applicable_versions"], dict(procedure=law, authority=None))
            self.assertIsNone(o["clarifying_question"])

    def test_issued_date_conflicts(self):
        for day in ("2024-07-31", "2024-08-01", "2024-09-31"):
            d = transition(accepted_before_transition=True, certificate_issued_on=day)
            self.assertEqual(resolve_case(d)["error_type"], "invalid_input")
        d = transition(accepted_by_competent_authority_on="2024-04-25",
                       certificate_issued_on="2024-04-24", issued_at_transition=True)
        self.assertEqual(resolve_case(d)["error_type"], "invalid_input")

    def test_transition_wrong_clause_or_text(self):
        read = versioning.read_records
        for diff in ({"article": 255}, {"verbatim_text": " "}, {"source_id": "L13", "version_id": L13}):
            def change(*args, **kwargs):
                records = read(*args, **kwargs)
                if "L24-D256-K2" in records:
                    records["L24-D256-K2"].update(diff)
                return records

            with patch.object(versioning, "read_records", change):
                r = resolve_case(transition(accepted_before_transition=True))
                self.assertEqual(r["error_type"], "data_read")
                self.assertEqual(r["evidence_ids"], [])

    def test_wrong_but_existing_procedure_version(self):
        read = versioning.read_json

        def swap(path):
            doc = read(path)
            if "branches" in doc:
                for branch in doc["branches"]:
                    if branch["value"] is False:
                        branch["procedure_version_id"] = L24
            return doc

        with patch.object(versioning, "read_json", swap):
            d = transition(accepted_before_transition=True, requests_law_2024=False)
            self.assertEqual(resolve_case(d)["error_type"], "data_read")


class IsolationTests(unittest.TestCase):
    def test_not_an_individual(self):
        d = request("limit", land_type="rice", directly_farmed=True, grantee_type="company", region="other")
        self.assertEqual(resolve_case(d)["state"], "no_evidence")

    def test_certificate_already_issued(self):
        d = request("certificate", certificate_topic="court_settlement_decision",
                    applicant_and_parcel_match=True, has_certificate=True)
        self.assertEqual(resolve_case(d)["state"], "no_evidence")

    def test_calculated_delay_and_scope(self):
        d = request("sanction", transaction="transfer", has_certificate=True, transfer_on="2025-01-01",
                    unregistered_through_on="2025-02-01", sanction_decision_on="2025-02-02",
                    elapsed_days_to_minutes=1000)
        r = resolve_case(d)
        self.assertIn("31 ngày", r["conclusion"])
        self.assertIn("nhận chuyển nhượng", r["conclusion"])
        self.assertNotIn("1000", r["reason"])
        d["facts"]["unregistered_through_on"] = "2025-01-31"
        self.assertEqual(resolve_case(d)["state"], "no_evidence")
        d["facts"].update(unregistered_through_on="2025-02-01", conduct="unrelated")
        self.assertEqual(resolve_case(d)["state"], "no_evidence")

    def test_no_gold_fields_in_inference(self):
        for d in (transition(accepted_before_transition=True),
                  request("compare", transaction="inheritance", inheritance_divided_on="2025-12-17"),
                  request("certificate", has_land_rights_documents=False, use_before_1993_cutoff=True)):
            clean = deepcopy(d)
            expected = resolve_case(d)
            altered = {**d, "case_id": "unexpected", "question": "different", "review": {"answer": True},
                       "expected": {"state": "error"}, "evidence_ids": ["invalid"], "split": "other"}
            self.assertEqual(resolve_case(altered), expected)
            self.assertEqual(resolve_case(prepare_case(d)[0]), expected)
            self.assertEqual(clean, d)

    def test_unpublished_document_details_remain_unknown(self):
        d = request("certificate", certificate_topic="court_settlement_decision",
                    applicant_and_parcel_match=True, area_m2=825, already_has_certificate=False)
        r = resolve_case(d)
        self.assertEqual(r["state"], "answer")
        self.assertIn("nếu đã có hiệu lực", r["conclusion"])
        self.assertNotIn("có hiệu lực ngày", r["conclusion"])
        self.assertNotIn("court_decision_number", r["trace"][0]["fact_fields"])


class TerrainPeriodTests(unittest.TestCase):
    def assess(self, month="2025-05", at="2025-05-11", **changes):
        d = request("sanction", conduct="mechanical_grading", terrain_deformed=True,
                    surface_slope_changed=True, permitted_use_capacity_reduced=True,
                    lawful_land_improvement_exception=False, violation_month=month, **changes)
        return resolve_case({**d, "legal_as_of": at})

    def test_classify_without_inventing_dates(self):
        r = self.assess()
        self.assertEqual(r["state"], "answer")
        self.assertEqual(r["evidence_ids"], ["ND123_2024-D14-K2"])
        self.assertIn("11/05/2025", r["reason"])
        self.assertIn("violation_month", r["trace"][0]["fact_fields"])
        for key in ("sanction_decision_on", "detection_on", "conduct_on"):
            self.assertNotIn(key, r["trace"][0]["fact_fields"])
        for phrase in ("độ dốc", "giảm khả năng", "ngoại lệ"):
            self.assertIn(phrase, r["reason"])

    def test_month_crossing_effective_date(self):
        r = self.assess("2024-10")
        self.assertEqual(r["missing_facts"], ["conduct_on"])
        self.assertEqual(self.assess("2024-10", conduct_on="2024-10-03")["state"], "no_evidence")
        self.assertEqual(self.assess("2024-10", conduct_on="2024-10-04")["state"], "answer")

    def test_earlier_month_not_overridden_by_later_detection(self):
        r = self.assess("2024-09", detection_on="2025-03-01")
        self.assertEqual(r["state"], "no_evidence")

    def test_invalid_or_conflicting_month(self):
        for month in ("2025-5", "2025-00", "2025-02-01", 202505, "2025-06"):
            self.assertEqual(self.assess(month)["error_type"], "invalid_input")
        for changes in (dict(conduct_on="2025-04-30"), dict(detection_on="2025-04-29"),
                        dict(conduct_on="2025-05-06", detection_on="2025-05-05")):
            self.assertEqual(self.assess(**changes)["error_type"], "invalid_input")

    def test_incompatible_reference_dates(self):
        for key in ("as_of", "sanction_decision_on"):
            self.assertEqual(self.assess(**{key: "2025-05-02"})["error_type"], "invalid_input")
        self.assertEqual(self.assess(at=None, as_of="2025-05-13")["state"], "answer")
