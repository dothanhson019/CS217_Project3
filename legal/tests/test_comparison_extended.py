"""Ca kỹ thuật độc lập cho các phép so sánh theo cặp luật."""

import unittest
from copy import deepcopy
from unittest.mock import patch

from legal import versioning
from legal.service import resolve_case
from legal.versioning import L13, L24


def compare(**facts):
    return resolve_case({"case_id": "comparison", "intent": "compare", "question": "", "facts": facts})


def rice(**changes):
    f = dict(transaction="transfer", land_type="rice", recipient_type="individual",
             recipient_directly_produces_agriculture=False, region="other", area_m2=18000,
             no_other_rice_land_to_aggregate_assumed=True)
    return compare(**{**f, **changes})


def measure(**changes):
    f = dict(request_type="certificate_exchange", has_certificate=True, recorded_area_m2=200,
             measured_area_m2=210.25, boundaries_unchanged=True, adjacent_boundary_dispute=False)
    return compare(**{**f, **changes})


class ComparisonTests(unittest.TestCase):
    def assert_pair(self, result, old, new):
        self.assertEqual(result["state"], "answer")
        sides = result["comparison_by_version"]
        self.assertEqual([(s["version_id"], s["evidence_ids"]) for s in sides], [(L13, old), (L24, new)])
        self.assertEqual(result["evidence_ids"], old + new)
        self.assertEqual([s["evidence_ids"] for s in result["trace"][-2:]], [old, new])
        return [s["conclusion"] for s in sides]

    def test_contribution_has_two_refs_per_side(self):
        f = dict(transaction="capital_contribution", has_certificate=True)
        r = compare(**f)
        old, new = self.assert_pair(r, ["L13-D95-K4-a", "L13-D95-K6"], ["L24-D133-K1-a", "L24-D133-K3"])
        self.assertIn("không quá 30 ngày kể từ ngày có biến động", old)
        self.assertIn("30 ngày kể từ ngày có biến động", new)
        self.assertNotIn("không quá", new)
        self.assertEqual(r, compare(**f, notarized_on="2015-06-03", cancellation_on="2026-01-09"))

    def test_contribution_scope(self):
        f = dict(transaction="capital_contribution")
        self.assertEqual(compare(**f)["missing_facts"], ["has_certificate"])
        self.assertEqual(compare(**f, has_certificate=False)["state"], "no_evidence")
        self.assertEqual(compare(**f, has_certificate=True, comparison_scope="cancellation")["state"],
                         "no_evidence")

    def test_cp01_without_request(self):
        for request in (None, False, True):
            r = compare(asset_type="house", request_asset_registration=request,
                        planned_land_certificate_exchange=True)
            for text in self.assert_pair(r, ["L13-D95-K1"], ["L24-D131-K2"]):
                self.assertIn("theo yêu cầu của chủ sở hữu", text)
            self.assertEqual(len(r["trace"]), 2)
            self.assertIn("CP01", r["reason"])

    def test_r09_requires_all_three_conditions(self):
        f = dict(asset_type="house", role_for_parcel="asset_owner", asset_ref="house-a",
                 request_asset_registration=True)
        baseline = compare(**f)
        self.assertEqual(baseline["trace"][0]["step_id"], "R09")
        for update in (dict(role_for_parcel="tenant"), dict(asset_ref=None),
                       dict(request_asset_registration=False), dict(request_asset_registration=None)):
            r = compare(**{**f, **update})
            self.assertNotIn("R09", [s["step_id"] for s in r["trace"]])
            self.assertEqual(r["conclusion"], baseline["conclusion"])

    def test_asset_missing_or_outside_scope(self):
        self.assertEqual(compare(comparison_topic="asset_registration")["missing_facts"], ["asset_type"])
        self.assertEqual(compare(asset_type="house", house_built=False)["state"], "no_evidence")
        self.assertEqual(compare(asset_type="house", asset_ref=" ")["error_type"], "invalid_input")

    def test_measured_area_both_directions_and_equal(self):
        for area, expected in ((210.25, "210,25"), (196, "196"), (200, "200")):
            r = measure(measured_area_m2=area)
            for text in self.assert_pair(r, ["L13-D98-K5"], ["L24-D135-K6"]):
                self.assertIn(expected + " m²", text)
                self.assertEqual("không có chênh lệch" in text, area == 200)

    def test_measurement_incomplete_or_disputed(self):
        for key in ("has_certificate", "recorded_area_m2", "measured_area_m2",
                    "boundaries_unchanged", "adjacent_boundary_dispute"):
            self.assertEqual(measure(**{key: None})["missing_facts"], [key])
        for change in (dict(has_certificate=False), dict(boundaries_unchanged=False),
                       dict(adjacent_boundary_dispute=True)):
            self.assertEqual(measure(**change)["state"], "no_evidence")

    def test_invalid_numeric_or_boolean_types(self):
        for value in (0, -1, True, "50", float("nan"), float("inf")):
            self.assertEqual(measure(measured_area_m2=value)["error_type"], "invalid_input")
            self.assertEqual(rice(area_m2=value)["error_type"], "invalid_input")
        self.assertEqual(measure(adjacent_boundary_dispute=0)["error_type"], "invalid_input")
        self.assertEqual(rice(no_other_rice_land_to_aggregate_assumed=1)["error_type"], "invalid_input")

    def test_regional_thresholds_strictly_above(self):
        for region, limit in (("southeast", 30000), ("mekong_delta", 30000), ("other", 20000)):
            for delta, relation in ((-0.01, "dưới"), (0, "bằng"), (0.01, "vượt")):
                with self.subTest(region=region, delta=delta):
                    r = rice(region=region, area_m2=limit + delta)
                    old, new = self.assert_pair(r, ["L13-D191-K3"], ["L24-D45-K7"])
                    self.assertIn("cấm", old)
                    self.assertIn(relation + " hạn mức", new)
                    self.assertEqual("chưa phải" in new, delta <= 0)

    def test_region_is_not_guessed(self):
        self.assertEqual(rice(region=None, locality="xã A")["missing_facts"], ["region"])
        for place in ("TP.HCM", "thành phố Hồ Chí Minh", "TP HCM", "Cà Mau"):
            self.assertIn("03 ha", rice(region=None, locality=place)["conclusion"])
        self.assertEqual(rice(locality="Cà Mau")["error_type"], "invalid_input")
        self.assertEqual(rice(region="unknown")["error_type"], "invalid_input")

    def test_aggregate_and_missing_other_land(self):
        for flag in (None, False):
            args = dict(no_other_rice_land_to_aggregate_assumed=flag)
            self.assertEqual(rice(**args)["missing_facts"], ["other_rice_area_m2"])
            self.assertIn("vượt", rice(**args, other_rice_area_m2=2001)["conclusion"])
        self.assertEqual(rice(other_rice_area_m2=5)["error_type"], "invalid_input")
        self.assertEqual(rice(other_rice_area_m2=-1)["error_type"], "invalid_input")

    def test_recipient_status(self):
        self.assertEqual(rice(recipient_type=None)["missing_facts"], ["recipient_type"])
        self.assertEqual(rice(recipient_type="company")["state"], "no_evidence")
        self.assertEqual(rice(recipient_directly_produces_agriculture=None)["missing_facts"],
                         ["recipient_directly_produces_agriculture"])
        self.assertIn("không áp dụng", rice(recipient_directly_produces_agriculture=True,
                                          area_m2=None, region=None)["conclusion"])

    def test_duration_conditions(self):
        f = dict(transaction="transfer", comparison_topic="transfer_duration",
                 legal_stable_long_term_status_assumed=True, lawful_transfer_assumed=True,
                 land_use_purpose_unchanged_assumed=True)
        r = compare(**f)
        for text in self.assert_pair(r, ["L13-D128-K2"], ["L24-D174-K2"]):
            self.assertIn("ổn định lâu dài", text)
        for key in list(f)[2:]:
            self.assertEqual(compare(**{**f, key: None})["missing_facts"], [key])
            self.assertEqual(compare(**{**f, key: False})["state"], "no_evidence")

    def test_direct_and_support_records_required(self):
        read = versioning.read_records
        for ref in ("L13-D191-K3", "L24-D45-K7", "L24-D176-K1-b", "L24-D9-K2-a", "L24-D131-K1"):
            def without(*args, **kwargs):
                rows = read(*args, **kwargs)
                rows.pop(ref, None)
                return rows

            with self.subTest(ref=ref), patch.object(versioning, "read_records", without):
                r = compare(asset_type="house") if ref == "L24-D131-K1" else rice()
                self.assertEqual(r["error_type"], "data_read")
                self.assertEqual(r["trace"], [])

    def test_wrong_version_locator_or_text(self):
        read = versioning.read_records
        for change in (dict(article=999), dict(verbatim_text=" "), dict(version_id=L13, source_id="L13")):
            def corrupt(*args, **kwargs):
                rows = read(*args, **kwargs)
                if "L24-D135-K6" in rows:
                    rows["L24-D135-K6"].update(change)
                return rows

            with patch.object(versioning, "read_records", corrupt):
                self.assertEqual(measure()["error_type"], "data_read")

    def test_no_gold_dependency_or_input_mutation(self):
        d = dict(case_id="probe", question="x", intent="compare", facts=dict(asset_type="house"))
        original = deepcopy(d)
        r = resolve_case(d)
        self.assertEqual(d, original)
        self.assertEqual(r, resolve_case({**d, "case_id": "other", "question": "y",
                                         "expected": {"state": "error"}, "review": {"intent_reference": "limit"}}))
