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


class RegistrationSanctionTests(unittest.TestCase):
    refs = ["L24-D133-K1-a", "L24-D133-K3", "ND123_2024-D16-K2", "ND123_2024-D34-K1"]

    def payload(self, **changes):
        facts = dict(transaction="gift", gift_on="2025-03-03", has_certificate=True,
                     unregistered_through_on="2025-04-15", sanction_scope="classification")
        return request("sanction", **{**facts, **changes})

    def assess(self, *, at=None, **changes):
        return resolve_case({**self.payload(**changes), "legal_as_of": at})

    def assert_answer(self, result, when="2025-04-15", *, historical=False):
        self.assertEqual(result["state"], "answer")
        self.assertEqual(result["evidence_ids"], self.refs)
        self.assertEqual(result["missing_facts"], [])
        self.assertIsNone(result["clarifying_question"])
        self.assertEqual(result["applicable_versions"], {"procedure": None, "authority": None})
        trace = result["trace"]
        self.assertEqual([step["step_id"] for step in trace], [
            "check_registration_obligation", "check_registration_deadline",
            "select_sanction_at_decision" if historical else "select_sanction_at_observation",
        ])
        self.assertEqual([step["evidence_ids"] for step in trace],
                         [self.refs[:1], self.refs[1:2], self.refs[2:]])
        self.assertIn(when, trace[-1]["result"])
        self.assertEqual("sanction_decision_on" in trace[-1]["fact_fields"], historical)
        self.assertIn("khoản 2 Điều 16", result["conclusion"])

    def assert_asks(self, result, *fields):
        self.assertEqual(result["state"], "need_clarification")
        self.assertEqual(result["missing_facts"], list(fields))
        self.assertEqual(result["clarifying_question"].count("?"), len(fields))
        self.assertIsNone(result["conclusion"])
        self.assertEqual(result["evidence_ids"], [])

    def assert_invalid(self, **changes):
        result = self.assess(**changes)
        self.assertEqual(result["state"], "error")
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertEqual(result["evidence_ids"], [])

    def assert_blocked(self, reason, **changes):
        result = self.assess(**changes)
        self.assertEqual(result["state"], "no_evidence")
        self.assertIn(reason, result["reason"])
        self.assertEqual(result["evidence_ids"], [])

    # A. Mục đích và tương thích với hợp đồng cũ.
    def test_outer_observation_date(self):
        self.assert_answer(self.assess(at="2025-04-15"))

    def test_inner_observation_date(self):
        r = self.assess(as_of="2025-04-15")
        self.assert_answer(r)
        self.assertIn("as_of", r["trace"][-1]["fact_fields"])

    def test_explicit_classification_uses_observation(self):
        self.assert_answer(self.assess(sanction_scope=" Classification "))

    def test_null_decision_does_not_block_classification(self):
        self.assert_answer(self.assess(sanction_decision_on=None))

    def test_later_decision_does_not_select_version_for_observation(self):
        r = self.assess(at="2025-04-15", sanction_decision_on="2026-09-15")
        self.assert_answer(r)
        for token in ("2026-09-15", "15/09/2026", "sanction_decision_on"):
            self.assertNotIn(token, str(r))

    def test_explicit_decision_mode(self):
        self.assert_answer(self.assess(sanction_scope="historical_enforcement",
                                       sanction_decision_on="2025-04-18", at="2025-04-18"),
                           "2025-04-18", historical=True)

    def test_legacy_payload_without_scope(self):
        d = self.payload(sanction_decision_on="2025-04-18")
        del d["facts"]["sanction_scope"]
        self.assert_answer(resolve_case(d), "2025-04-18", historical=True)

    def test_decision_mode_asks_only_for_decision(self):
        r = self.assess(sanction_scope="historical_enforcement", sanction_decision_on=None,
                        at="2025-04-15")
        self.assert_asks(r, "sanction_decision_on")
        self.assertEqual(r["clarifying_question"], "Quyết định xử phạt được ban hành vào ngày nào?")

    def test_ambiguous_scope_even_with_reference_date(self):
        for at in (None, "2025-04-15"):
            with self.subTest(at=at):
                self.assert_asks(self.assess(sanction_scope=None, at=at), "sanction_scope")

    def test_transfer_at_observation(self):
        r = self.assess(transaction="transfer", transfer_on="2025-03-03", gift_on=None)
        self.assert_answer(r)
        self.assertIn("nhận chuyển nhượng", r["conclusion"])
        self.assertEqual(r["trace"][1]["fact_fields"], ["transfer_on", "unregistered_through_on"])

    # B. Dữ kiện thiếu, không hợp lệ và mâu thuẫn.
    def test_missing_gift_date_not_inferred_from_notarization(self):
        r = self.assess(gift_on=None, notarized_on="2025-03-03")
        self.assert_asks(r, "gift_on")
        self.assertIn("tặng cho", r["clarifying_question"])

    def test_missing_transfer_date_not_inferred_from_gift(self):
        self.assert_asks(self.assess(transaction="transfer"), "transfer_on")

    def test_missing_observation(self):
        self.assert_asks(self.assess(unregistered_through_on=None), "unregistered_through_on")

    def test_multiple_missing_facts(self):
        r = self.assess(gift_on=None, unregistered_through_on=None, has_certificate=None)
        self.assert_asks(r, "has_certificate", "gift_on", "unregistered_through_on")
        self.assertNotIn("quyết định", r["clarifying_question"])

    def test_bad_date_precedes_clarification(self):
        for key in ("unregistered_through_on", "at", "as_of", "sanction_decision_on"):
            for value in ("2025-02-29", "20250415", "", False, 5, []):
                with self.subTest(key=key, value=value):
                    self.assert_invalid(gift_on=None, **{key: value})

    def test_matching_scope_dates(self):
        self.assert_answer(self.assess(at="2025-04-15", as_of="2025-04-15"))

    def test_conflicting_scope_dates(self):
        self.assert_invalid(at="2025-04-15", as_of="2025-04-16")
        for scope in (None, "historical_enforcement"):
            self.assert_invalid(at="2025-04-15", sanction_decision_on="2025-04-18",
                                sanction_scope=scope)

    def test_observation_before_transaction(self):
        self.assert_invalid(unregistered_through_on="2025-03-02")
        self.assert_invalid(at="2025-03-02")

    def test_decision_out_of_order(self):
        for day in ("2025-03-01", "2025-04-01"):
            self.assert_invalid(sanction_scope="historical_enforcement", sanction_decision_on=day)

    def test_no_interpolation_between_dates(self):
        for day in ("2025-04-14", "2025-04-16"):
            r = self.assess(at=day)
            self.assert_asks(r, "unregistered_through_on")
            self.assertIn(day[-2:] + "/04/2025", r["clarifying_question"])

    # C. F06 và F07 giữ cách tính theo số ngày lịch.
    def test_before_day_thirty(self):
        self.assert_blocked("30 ngày", unregistered_through_on="2025-04-01")

    def test_day_thirty(self):
        self.assert_blocked("30 ngày", unregistered_through_on="2025-04-02")

    def test_day_thirty_one(self):
        r = self.assess(unregistered_through_on="2025-04-03")
        self.assert_answer(r, "2025-04-03")
        self.assertIn("31 ngày", r["trace"][1]["result"])

    def test_before_penalty_effective_date(self):
        self.assert_blocked("giai đoạn trước", gift_on="2024-08-10",
                            unregistered_through_on="2024-10-03")

    def test_before_amendment(self):
        self.assert_answer(self.assess(unregistered_through_on="2026-08-30"), "2026-08-30")

    def test_amendment_first_day(self):
        self.assert_blocked("mốc quan sát từ 2026-08-31", unregistered_through_on="2026-08-31")

    def test_after_amendment(self):
        self.assert_blocked("2026-08-31", unregistered_through_on="2026-09-01")

    def test_historical_across_amendment(self):
        self.assert_blocked("chuyển tiếp", sanction_scope="historical_enforcement",
                            unregistered_through_on="2026-08-29", violation_minutes_on="2026-08-28",
                            sanction_decision_on="2026-09-01")

    # D. Phạm vi, định tuyến và tính độc lập với đối chứng.
    def test_fine_is_out_of_scope(self):
        self.assert_blocked("Chỉ hỗ trợ", sanction_scope="fine", sanction_decision_on="2025-04-19")

    def test_other_conduct_is_not_late_registration(self):
        self.assert_blocked("hành vi khác", conduct="unauthorized_conversion")
        r = resolve_case(request("sanction", conduct="mechanical_grading"))
        self.assertEqual(r["routing"]["route"], "sanction.terrain_deformation")

    def test_no_gold_or_id_dependency(self):
        d = self.payload()
        original = deepcopy(d)
        result = resolve_case(d)
        self.assert_answer(result)
        other = {**d, "case_id": "irrelevant", "question": "khác", "split": "other",
                 "expected": {"state": "error"}, "review": {"answer": False},
                 "legal_context": {"as_of": "2030-01-01"}, "evidence_ids": ["fake"],
                 "situation_source": [{"issued_on": "2030-01-01"}]}
        self.assertEqual(resolve_case(other), result)
        self.assertEqual(resolve_case(prepare_case(d)[0]), result)
        self.assertEqual(d, original)

    def test_asset_and_trace_do_not_invent_decision(self):
        r = self.assess(asset_type="apartment")
        self.assert_answer(r)
        self.assertIn("tài sản gắn liền với đất", r["trace"][0]["result"])
        self.assertNotIn("quyền sử dụng thửa đất", r["reason"])
        self.assertNotIn("quyết định", str(r))
        self.assertIn("quan sát", r["trace"][-1]["result"])
