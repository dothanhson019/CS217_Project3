"""Ca kỹ thuật cho giấy chưa trao, mốc áp dụng đất đai và xử phạt."""

import unittest
from unittest.mock import patch

from legal import versioning
from legal.service import resolve_case


def run_rule(intent, facts, **outer):
    return resolve_case(dict(case_id="dates", question="", intent=intent, facts=facts, **outer))


def signed(**changes):
    f = dict(transition_date="2024-08-01", certificate_signed_before_transition=True,
             original_received_before_transition=False, certificate_issued_on="2024-07-31")
    return run_rule("transition", {**f, **changes})


def split(**changes):
    f = dict(as_of="2026-01-01", land_type="annual_crops", parcel_area_m2=100.3,
             planned_split_area_m2=30.1, remaining_area_m2=70.2,
             remaining_land_use_unchanged=True, ordinary_minimum_area_rule_assumed=True)
    return run_rule("parcel_split_area", {**f, **changes})


PLAN = "planned_building_area_subject_to_annual_recovery_or_conversion"


def plan(**changes):
    f = dict(as_of="2025-07-01", planned_building_area_m2=42.5, plan_year=2025)
    return run_rule("annual_land_use_plan", {**f, **changes})


def terrain(**changes):
    f = dict(conduct="mechanical_grading", terrain_deformed=True, detection_on="2024-10-04",
             sanction_decision_on="2024-10-04", surface_slope_changed=True,
             permitted_use_capacity_reduced=True, lawful_land_improvement_exception=False)
    return run_rule("sanction", {**f, **changes})


class TransitionAndDateTests(unittest.TestCase):
    def check_question(self, r, key, refs):
        self.assertEqual(r["state"], "need_clarification")
        self.assertEqual(r["missing_facts"], [key])
        self.assertTrue(r["clarifying_question"].endswith("?"))
        self.assertEqual(r["evidence_ids"], refs)
        self.assertEqual(r["trace"][0]["evidence_ids"], refs)
        self.assertEqual(r["applicable_versions"], {"procedure": None, "authority": None})

    def test_notice_unknown_does_not_infer_from_age(self):
        r = signed(certificate_issued_on="2018-02-15")
        self.check_question(r, "collection_notice_before_transition", ["TT10_2024-D42-K2"])
        self.assertIn("15/02/2018", r["clarifying_question"])
        self.assertIn("01/08/2024", r["clarifying_question"])
        self.assertNotIn("90 ngày", r["reason"])
        self.assertNotIn("cấp ngày", signed(certificate_issued_on=None)["clarifying_question"])

    def test_notice_false_or_true(self):
        for flag in (True, False):
            r = signed(collection_notice_before_transition=flag)
            self.assertEqual(r["state"], "answer")
            self.assertEqual("rà soát" in r["conclusion"], flag)
            self.assertEqual(r["evidence_ids"], ["TT10_2024-D42-K2"])
            self.assertEqual(r["missing_facts"], [])

    def test_other_transition_conditions(self):
        for key in ("certificate_signed_before_transition", "original_received_before_transition"):
            self.check_question(signed(**{key: None}), key, ["TT10_2024-D42-K2"])
        self.assertIn("Không thuộc", signed(original_received_before_transition=True)["conclusion"])
        r = signed(certificate_signed_before_transition=False, certificate_issued_on=None)
        self.assertIn("Không thuộc", r["conclusion"])

    def test_transition_date_or_type_conflicts(self):
        for change in (dict(transition_date="2024-08-02"), dict(certificate_issued_on="2024-08-01"),
                       dict(certificate_issued_on="2024-02-30"), dict(collection_notice_before_transition=1),
                       dict(accepted_before_transition=True)):
            self.assertEqual(signed(**change)["error_type"], "invalid_input")

    def test_remainder_needs_location(self):
        r = split(remaining_area_m2=None)
        self.check_question(r, "land_location", ["L24-D220-K2-a", "L24-D220-K4"])
        self.assertIn("70,2 m²", r["reason"])
        self.assertEqual(split(land_location="xã M, tỉnh N", local_minimum_m2=50)["state"], "no_evidence")

    def test_split_area_consistency(self):
        for change in (dict(remaining_area_m2=71), dict(planned_split_area_m2=100.3),
                       dict(parcel_area_m2=False), dict(remaining_area_m2=-1)):
            self.assertEqual(split(**change)["error_type"], "invalid_input")
        self.assertEqual(split(remaining_land_use_unchanged=False)["state"], "no_evidence")
        self.assertEqual(split(ordinary_minimum_area_rule_assumed=None)["missing_facts"],
                         ["ordinary_minimum_area_rule_assumed"])

    def test_split_date_scope(self):
        self.assertEqual(split(as_of=None)["missing_facts"], ["legal_as_of"])
        self.assertEqual(split(as_of="2024-07-31")["state"], "no_evidence")
        self.assertEqual(split(as_of="2024-08-01")["missing_facts"], ["land_location"])
        r = run_rule("parcel_split_area", {"as_of": "2025-07-02"}, legal_as_of="2025-07-03")
        self.assertEqual(r["error_type"], "invalid_input")

    def test_plan_footprint_requires_specific_evidence(self):
        r = plan(zoning_plan_known=True, distance_to_road_boundary_m=[1, 2])
        self.check_question(r, PLAN, ["L24-D76-K6"])
        self.assertIn("42,5 m²", r["clarifying_question"])
        self.assertIn("01/07/2025", r["clarifying_question"])
        self.assertIn("điều chỉnh", r["clarifying_question"])

    def test_plan_both_answers_are_limited(self):
        yes, no = [plan(**{PLAN: value}) for value in (True, False)]
        self.assertEqual((yes["state"], no["state"]), ("answer", "answer"))
        self.assertIn("khoản 7", yes["conclusion"])
        self.assertIn("có thời hạn", yes["conclusion"])
        self.assertIn("Chưa kết luận quyền xây dựng", no["conclusion"])

    def test_plan_invalid_year_area_flag(self):
        for change in ({"plan_year": 2024}, {"plan_year": 2025.0}, {PLAN: "false"},
                       {"planned_building_area_m2": 0}, {"planned_building_area_m2": float("inf")}):
            self.assertEqual(plan(**change)["error_type"], "invalid_input")

    def test_terrain_at_effective_date_without_fine(self):
        r = terrain()
        self.assertEqual(r["evidence_ids"], ["ND123_2024-D14-K2"])
        self.assertIn("hủy hoại đất", r["conclusion"])
        self.assertIn("khoản 2 Điều 14", r["conclusion"])
        self.assertNotIn("đồng", r["conclusion"])
        self.assertEqual(terrain(sanction_scope="fine")["state"], "no_evidence")

    def test_terrain_dates_invalid_or_too_early(self):
        self.assertEqual(terrain(detection_on="2024-10-03")["state"], "no_evidence")
        self.assertEqual(terrain(detection_on="2024-10-05")["error_type"], "invalid_input")
        self.assertEqual(terrain(detection_on="2024-02-30")["error_type"], "invalid_input")
        self.assertEqual(terrain(sanction_decision_on=None)["missing_facts"], ["sanction_decision_on"])

    def test_terrain_unknown_and_negative_conditions(self):
        for key in ("terrain_deformed", "surface_slope_changed", "permitted_use_capacity_reduced",
                    "lawful_land_improvement_exception"):
            self.check_question(terrain(**{key: None}), key, ["ND123_2024-D14-K2"])
            r = terrain(**{key: key == "lawful_land_improvement_exception"})
            self.assertEqual(r["state"], "no_evidence")
            self.assertEqual(r["evidence_ids"], [])
            self.assertEqual(terrain(**{key: 1})["error_type"], "invalid_input")

    def test_article_16_amendment_does_not_block_article_14(self):
        r = terrain(detection_on="2026-08-31", sanction_decision_on="2026-09-01")
        self.assertEqual(r["evidence_ids"], ["ND123_2024-D14-K2"])

    def test_support_by_effective_date(self):
        read = versioning.read_records
        for ref, call, before in (("ND151_2025-D22-K2", plan, "2025-06-30"),
                                  ("NQ254_2025-D11-K3", split, "2025-12-31")):
            def without(*args, **kwargs):
                rows = read(*args, **kwargs)
                rows.pop(ref, None)
                return rows

            with patch.object(versioning, "read_records", without):
                self.assertEqual(call()["error_type"], "data_read")
                self.assertEqual(call(as_of=before)["state"], "need_clarification")

    def test_missing_historical_or_sanction_ref(self):
        read = versioning.read_records
        for ref, call in (("TT33_2017-D6-K21", signed), ("TT10_2024-D42-K2", signed),
                          ("L24-D3-K27", terrain), ("ND123_2024-D34-K1", terrain)):
            def without(*args, **kwargs):
                rows = read(*args, **kwargs)
                rows.pop(ref, None)
                return rows

            with patch.object(versioning, "read_records", without):
                self.assertEqual(call()["error_type"], "data_read")

    def test_effective_date_mismatch_is_a_data_error(self):
        read = versioning.read_json
        for version_id, call in (("V-TT10-2024-08-01", signed), ("V-ND151-2025-07-01", plan),
                                 ("V-NQ254-2026-01-01", split), ("V-ND123-2024-10-04", terrain)):
            def wrong_date(path):
                doc = read(path)
                for row in doc.get("versions", []):
                    if row["version_id"] == version_id:
                        row["general_effective_from"] = "2030-01-01"
                return doc

            with self.subTest(version=version_id), patch.object(versioning, "read_json", wrong_date):
                self.assertEqual(call()["error_type"], "data_read")

    def test_targeted_amendment_requires_further_review(self):
        read = versioning.read_json

        def amend(path):
            doc = read(path)
            if "amendments" in doc:
                doc["amendments"].append({
                    "target_version_id": "V-ND123-2024-10-04",
                    "target_provision": {"article": 14, "clause": 2},
                    "effective_from": "2026-08-31", "amending_version_id": "V-ND281-2026-08-31",
                })
            return doc

        with patch.object(versioning, "read_json", amend):
            self.assertEqual(terrain(sanction_decision_on="2026-08-30")["state"], "answer")
            self.assertEqual(terrain(sanction_decision_on="2026-08-31")["state"], "no_evidence")
