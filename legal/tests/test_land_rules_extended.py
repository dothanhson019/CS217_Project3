"""Kiểm định tuyến bằng dữ kiện kỹ thuật độc lập, không đọc bộ giữ riêng."""

import unittest
from copy import deepcopy
from unicodedata import normalize

from legal.service import prepare_case, resolve_case
from legal.versioning import L24


def request(intent, **facts):
    data = {"case_id": "technical", "intent": intent, "question": "Kiểm định tuyến", "facts": facts}
    if intent in ("limit", "certificate", "registration"):
        data["legal_version_id"] = L24
    return data


def pending_application(**facts):
    return request("transition", accepted_by_competent_authority_on="2024-07-21",
                   transition_date="2024-08-01", issued_at_transition=False,
                   requests_law_2024=None, **facts)


class RoutingTests(unittest.TestCase):
    def assert_invalid(self, data):
        result = resolve_case(data)
        self.assertEqual(result["state"], "error")
        self.assertEqual(result["error_type"], "invalid_input")
        self.assertFalse(result["evidence_ids"])

    def test_canonical_values_and_input_isolation(self):
        data = request("limit", land_type="  ĐẤT TRỒNG CÂY HẰNG NĂM KHÁC ",
                       region=normalize("NFD", " ĐÔNG   NAM BỘ "), nested=[{"value": None}])
        data.update(review={"hint": True}, expected={"state": "answer"})
        original = deepcopy(data)
        clean, route = prepare_case(data)
        self.assertEqual(route, "limit.annual_crops")
        self.assertEqual(clean["facts"]["land_type"], "other_annual_crop")
        self.assertEqual(clean["facts"]["region"], "southeast")
        self.assertEqual(prepare_case(clean), (clean, route))
        self.assertNotIn("review", clean)
        self.assertNotIn("expected", clean)
        clean["facts"]["nested"][0]["value"] = False
        self.assertEqual(data, original)

    def test_annual_subtype_uses_classification_in_both_regions(self):
        for region, point, value in (("southeast", "a", "03"), ("other", "b", "02")):
            with self.subTest(region=region):
                data = request("limit", region=region, land_type="other_annual_crop",
                               directly_produces_agriculture=True)
                result = resolve_case(data)
                self.assertEqual(result["state"], "answer")
                self.assertIn(value + " ha", result["conclusion"])
                refs = [f"L24-D176-K1-{point}", "L24-D9-K2-a"]
                self.assertEqual(result["evidence_ids"], refs)
                self.assertEqual(result["trace"][0]["evidence_ids"], refs)
                self.assertIn("Điều 9", result["trace"][0]["result"])
                self.assertIn("cây hằng năm khác", result["conclusion"])
                self.assertEqual(data["facts"]["land_type"], "other_annual_crop")

    def test_limit_keeps_generic_type_and_validates_aliases(self):
        data = request("limit", land_type="annual_crops", region="Đồng bằng sông Cửu Long",
                       directly_produces_agriculture=None, directly_farmed=True)
        self.assertEqual(resolve_case(data)["evidence_ids"], ["L24-D176-K1-a"])
        data["facts"]["directly_produces_agriculture"] = False
        self.assert_invalid(data)
        self.assert_invalid(request("limit", province="Cà Mau", region="other"))

    def test_limit_object_and_purpose(self):
        for facts, topic in [
            ({"land_type": "perennial_crop"}, "perennial"),
            ({"land_type": "protection_forest"}, "protection_forest"),
            ({"tenure_type": "state_lease", "land_type": "annual_crops"}, "inclusion"),
            ({"allocation_scope": "inclusion"}, "inclusion"),
            ({"allocation_scope": "general_limit", "land_type": "rice"}, "annual_crops"),
        ]:
            with self.subTest(topic=topic):
                self.assertEqual(prepare_case(request("limit", **facts))[1], "limit." + topic)

    def test_registration_specific_events_precede_generic_land_use(self):
        for key, value, topic in [
            ("allocation_purpose", "management", "managed_land"),
            ("transaction", "sublease", "sublease"),
            ("transaction", "exchange_agricultural_land_use_rights", "exchange"),
            ("established_adjacent_parcel_right", "passage", "adjacent_right"),
            ("requested_change", "parcel_address", "parcel_address"),
            ("certificate_lost", True, "lost_certificate"),
        ]:
            with self.subTest(topic=topic):
                data = request("registration", land_in_use=True, land_registered=False, **{key: value})
                self.assertEqual(prepare_case(data)[1], "registration." + topic)
                self.assertNotIn("L24-D132-K1-a", resolve_case(data)["evidence_ids"])

    def test_document_topics_preserved_and_unknown_rejected(self):
        for topic in ("document_in_previous_holder_name", "court_settlement_decision",
                      "house_liquidation_document"):
            data = request("certificate", certificate_topic=topic, exchange_document_year=None)
            self.assertEqual(prepare_case(data)[1], "certificate." + topic)
            self.assertNotEqual(resolve_case(data)["state"], "error")
        self.assert_invalid(request("certificate", certificate_topic="unrecognized"))

    def test_known_subject_preserves_unknown_boolean(self):
        for key, signal, topic in [
            ("spouses_agreed_on_representative", {"joint_land_rights_assumed": True}, "spouse_names"),
            ("land_use_fee_paid_in_full", {"scope": "ordinary_payment_branch"}, "financial_condition"),
        ]:
            for value in (None, False, True):
                data = request("certificate", **signal, **{key: value})
                clean, route = prepare_case(data)
                self.assertEqual(route, "certificate." + topic)
                self.assertIs(clean["facts"][key], value)
        self.assertEqual(prepare_case(request("certificate", new_form_only=True))[1],
                         "certificate.existing_certificate_validity")

    def test_compare_without_transaction(self):
        for facts, topic in [
            ({"asset_type": "house"}, "asset_registration"),
            ({"comparison_topic": "asset_registration"}, "asset_registration"),
            ({"request_type": "certificate_exchange", "recorded_area_m2": 500}, "measured_area"),
            ({"comparison_topic": "measured_area", "transaction": None}, "measured_area"),
        ]:
            with self.subTest(facts=facts):
                data = request("compare", **facts)
                self.assertEqual(prepare_case(data)[1], "compare." + topic)
                self.assertNotIn("transaction", resolve_case(data)["missing_facts"])

    def test_distinct_transfer_topics(self):
        for facts, topic in [
            ({"transaction": "transfer", "land_type": "rice", "recipient_type": "individual"},
             "rice_transfer"),
            ({"transaction": "transfer", "legal_stable_long_term_status_assumed": True},
             "transfer_duration"),
            ({"transaction": "capital_contribution"}, "contribution_deadline"),
        ]:
            self.assertEqual(prepare_case(request("compare", **facts))[1], "compare." + topic)
        self.assert_invalid(request("compare", transaction="gift", comparison_topic="rice_transfer"))

    def test_nulls_do_not_select_unrelated_topics(self):
        data = request("compare", asset_type=None, comparison_topic=None, inheritance_procedure_on=None)
        self.assertEqual(resolve_case(data)["missing_facts"], ["transaction"])
        data = pending_application(collection_notice_before_transition=None)
        self.assertEqual(prepare_case(data)[1], "transition.pending_application")
        self.assertEqual(resolve_case(data)["missing_facts"], ["requests_law_2024"])

    def test_explanation_does_not_select_a_procedure(self):
        for value in (None, False, True):
            data = pending_application(question_covers_both_branches=True)
            data["facts"]["requests_law_2024"] = value
            original = deepcopy(data)
            result = resolve_case(data)
            self.assertEqual(result["state"], "answer")
            self.assertIsNone(result["applicable_versions"]["procedure"])
            self.assertIsNone(result["applicable_versions"]["authority"])
            self.assertEqual(result["missing_facts"], [])
            self.assertIsNone(result["clarifying_question"])
            self.assertEqual(result["evidence_ids"], ["L43_2024-D1-K2", "L24-D256-K2"])
            for term in ("không tự động", "45/2013/QH13", "31/2024/QH15"):
                self.assertIn(term, result["conclusion"])
                self.assertIn(term, result["trace"][-1]["result"])
            self.assertEqual(result["trace"][-1]["fact_fields"], ["question_covers_both_branches"])
            self.assertEqual(data, original)

    def test_explanation_still_checks_intake_and_purposes(self):
        data = pending_application(question_covers_both_branches=True)
        del data["facts"]["requests_law_2024"]
        data["requested_purposes"] = ["authority"]
        self.assert_invalid(data)
        data["requested_purposes"] = ["procedure", "authority"]
        self.assertEqual(resolve_case(data)["applicable_versions"], {"authority": L24, "procedure": None})
        data["facts"]["accepted_by_competent_authority_on"] = None
        self.assertEqual(resolve_case(data)["missing_facts"], ["accepted_before_transition"])
        data["facts"]["accepted_by_competent_authority_on"] = "2024-08-01"
        self.assertEqual(resolve_case(data)["state"], "no_evidence")

    def test_signed_uncollected_has_its_own_input(self):
        for flag in (None, False, True):
            data = request("transition", transition_date="2024-08-01",
                           certificate_signed_before_transition=True,
                           original_received_before_transition=False,
                           collection_notice_before_transition=flag)
            clean, route = prepare_case(data)
            self.assertEqual(route, "transition.signed_uncollected")
            self.assertIs(clean["facts"]["collection_notice_before_transition"], flag)
            self.assertNotIn("issued_at_transition", clean["facts"])
            self.assertNotEqual(resolve_case(data)["state"], "error")
        self.assert_invalid(pending_application(certificate_signed_before_transition=True))

    def test_dated_intents_require_consistent_date(self):
        for intent in ("parcel_split_area", "annual_land_use_plan"):
            data = request(intent, as_of="2025-10-10")
            clean, route = prepare_case(data)
            self.assertEqual(route, intent)
            self.assertEqual(clean["legal_as_of"], "2025-10-10")
            self.assertNotIn("legal_as_of", data)
            self.assertEqual(resolve_case(request(intent))["missing_facts"], ["legal_as_of"])
            self.assert_invalid(dict(data, legal_as_of="2025-10-11"))
            self.assert_invalid(request(intent, as_of="2025-02-29"))

    def test_pending_route_is_not_an_index_check(self):
        data = request("sanction", conduct="mechanical_grading")
        result = resolve_case(data)
        self.assertEqual(result["routing"], {"route": "sanction.terrain_deformation",
                                            "status": "pending_rule"})
        self.assertEqual(result["evidence_ids"], [])
        self.assertEqual(result["trace"], [])
        self.assertNotIn("error_type", result)

    def test_no_truthiness_or_invalid_discriminators(self):
        for data in (
            request("certificate", spouses_agreed_on_representative=1),
            request("limit", region=[], land_type="rice"),
            request("compare", transaction={}),
            request("transition", transition_topic="other"),
            pending_application(question_covers_both_branches="false"),
            request("registration", certificate_lost=True, requested_change="parcel_address"),
        ):
            with self.subTest(data=data):
                self.assert_invalid(data)


class LandRuleBoundaryTests(unittest.TestCase):
    """Đối chứng theo từng điều kiện, dùng hồ sơ giả lập riêng."""

    def check(self, intent, facts, *refs, missing=None, contains=()):
        data = request(intent, **facts)
        original = deepcopy(data)
        result = resolve_case(data)
        self.assertEqual(data, original)
        self.assertEqual(resolve_case(dict(data, case_id="unused", question="Khác")), result)
        self.assertNotIn("routing", result)
        self.assertEqual(result["state"], "need_clarification" if missing else "answer", result)
        self.assertEqual(result["missing_facts"], [missing] if missing else [])
        self.assertEqual(result["evidence_ids"], list(refs))
        self.assertEqual(result["applicable_versions"], {"procedure": None, "authority": None})
        trace = result["trace"]
        self.assertTrue(trace)
        self.assertEqual(len(trace), len({s["step_id"] for s in trace}))
        self.assertEqual({ref for step in trace for ref in step["evidence_ids"]}, set(refs))
        for step in trace:
            self.assertTrue(step["result"])
            self.assertTrue(set(step["fact_fields"]) <= set(facts))
        if missing:
            self.assertIsNone(result["conclusion"])
            self.assertTrue(result["clarifying_question"].endswith("?"))
        else:
            self.assertIsNone(result["clarifying_question"])
            self.assertTrue(result["conclusion"])
        for word in contains:
            self.assertIn(word, result["conclusion"] or result["clarifying_question"])
        return result

    def outside(self, intent, **facts):
        result = resolve_case(request(intent, **facts))
        self.assertEqual(result["state"], "no_evidence", result)
        self.assertNotIn("routing", result)
        self.assertEqual(result["evidence_ids"], [])

    def test_management_registered_unknown_and_unregistered(self):
        f = dict(allocation_purpose="management", state_allocation=True, land_in_use=True)
        for value, text in ((False, "đăng ký đất đai lần đầu"), (True, "đã đăng ký")):
            self.check("registration", dict(f, land_registered=value), "L24-D132-K1-c",
                       contains=[text])
        self.check("registration", f, "L24-D132-K1-c", missing="land_registered")
        self.check("registration", dict(f, state_allocation=None), "L24-D132-K1-c",
                   missing="state_allocation")
        self.outside("registration", **dict(f, state_allocation=False, land_registered=False))
        self.check("registration", dict(f, allocation_purpose="use", land_registered=False),
                   "L24-D132-K1-a")

    def test_exchange_events_and_historical_documents_are_distinct(self):
        f = dict(transaction="exchange_agricultural_land_use_rights")
        self.check("registration", f, "L24-D133-K1-a", missing="has_certificate")
        self.check("registration", dict(f, has_certificate=True), "L24-D133-K1-a",
                   contains=["biến động", "chuyển đổi"])
        self.outside("registration", **f, has_certificate=False)
        self.check("certificate", {"exchange_document_year": 1988}, "L24-D137-K1-d")

    def test_sublease_checks_project(self):
        f = dict(transaction="sublease", has_certificate=True)
        key = "infrastructure_construction_and_business_project"
        self.check("registration", f, "L24-D133-K1-a", missing=key)
        self.outside("registration", **f, **{key: False})
        self.check("registration", {**f, key: True}, "L24-D133-K1-a",
                   contains=["cho thuê lại", "kết cấu hạ tầng"])

    def test_adjacent_right_requires_establishment(self):
        f = dict(established_adjacent_parcel_right="passage")
        self.check("registration", f, "L24-D133-K1-l", missing="has_certificate")
        self.check("registration", dict(f, has_certificate=True), "L24-D133-K1-l",
                   contains=["xác lập", "lối đi"])
        self.outside("registration", has_certificate=True, established_adjacent_parcel_right=None)
        self.outside("registration", has_certificate=True, established_adjacent_parcel_right="proposed")

    def test_address_request_and_identity(self):
        f = dict(requested_change="parcel_address", same_parcel=True, has_certificate=True)
        self.check("registration", f, "L24-D133-K1-d", missing="applicant_requests_update")
        self.outside("registration", **f, applicant_requests_update=False)
        self.outside("registration", **dict(f, same_parcel=False, applicant_requests_update=True))
        self.check("registration", dict(f, applicant_requests_update=True,
                                         address_change_after_reorganization=True),
                   "L24-D133-K1-d", contains=["theo yêu cầu", "địa chỉ", "sắp xếp"])
        self.outside("registration", has_certificate=True, requested_change="company_office")

    def test_loss_and_replacement_are_separate(self):
        f = dict(has_certificate=True, certificate_lost=True, applicant_is_registered_holder=True)
        self.check("registration", f, "L24-D133-K1-o", missing="replacement_application_received")
        f.update(replacement_application_received=True)
        self.check("registration", f, "L24-D133-K1-o", contains=["biến động", "cấp lại", "mất"])
        self.outside("registration", **dict(f, applicant_is_registered_holder=False))
        self.outside("registration", **dict(f, certificate_lost=False))

    def test_spouse_agreement_three_values(self):
        f = dict(joint_land_rights_assumed=True, first_certificate_application=True)
        field = "spouses_agreed_on_representative"
        self.check("certificate", {**f, field: None}, "L24-D135-K4", missing=field,
                   contains=["thỏa thuận", "đại diện"])
        for flag, text in ((True, "một người đại diện"), (False, "họ tên của cả hai")):
            self.check("certificate", {**f, field: flag}, "L24-D135-K4", contains=[text])

    def test_spouses_not_inferred_from_list(self):
        self.check("certificate", dict(certificate_topic="spouse_names", both_spouses_are_users=True),
                   "L24-D135-K4", missing="joint_land_rights_assumed")
        self.outside("certificate", certificate_topic="spouse_names", joint_land_rights_assumed=False)

    def test_fee_payment_three_values(self):
        f = dict(scope="ordinary_payment_branch", land_use_fee_notice_on="2025-01-12")
        self.check("certificate", f, "L24-D135-K3", missing="land_use_fee_paid_in_full",
                   contains=["nộp đủ"])
        for paid, text in ((True, "Đã nộp đủ"), (False, "Chưa nộp đủ")):
            self.check("certificate", dict(f, land_use_fee_paid_in_full=paid), "L24-D135-K3",
                       contains=[text, "Chưa thể kết luận"])

    def test_financial_exception_requires_verification(self):
        for scope in ("deferred", "not_required", "exempt"):
            f = dict(scope=scope, land_use_fee_paid_in_full=False)
            self.check("certificate", f, "L24-D135-K3", missing="financial_verified")
            self.check("certificate", dict(f, financial_verified=True), "L24-D135-K3",
                       contains=["Đã có xác nhận"])
            self.check("certificate", dict(f, financial_verified=False), "L24-D135-K3",
                       contains=["Chưa xác nhận"])

    def test_annual_rent_checks_decision_and_contract(self):
        self.check("certificate", {"scope": "annual_rent"}, "L24-D135-K3", missing="rental_decision")
        f = dict(scope="annual_rent", rental_decision=True)
        self.check("certificate", f, "L24-D135-K3", missing="rental_contract")
        for contract, word in ((False, "Chưa đủ"), (True, "Đã có")):
            self.check("certificate", dict(f, rental_contract=contract), "L24-D135-K3",
                       contains=[word])

    def test_previous_holder_checklist_vs_individual_scope(self):
        f = dict(certificate_topic="document_in_previous_holder_name",
                 land_register_confirmed_on="1994-02-10")
        refs = ("L24-D137-K1-c", "L24-D137-K5")
        out = self.check("certificate", f, *refs, contains=["15/10/1993", "01/08/2024", "tranh chấp"])
        self.assertEqual(len(out["trace"]), 2)
        f.update(scope="assess_eligibility")
        key = "transferred_under_procedure_before_transition"
        self.check("certificate", f, *refs, missing=key)
        self.check("certificate", {**f, key: True}, *refs, contains=["không thỏa"])
        self.check("certificate", {**f, key: False}, *refs, contains=["một trong các điều kiện"])

    def test_decision_scope_and_execution(self):
        f = dict(certificate_topic="court_settlement_decision", area_m2=430.25)
        self.check("certificate", f, "L24-D137-K6", missing="applicant_and_parcel_match")
        self.check("certificate", dict(f, applicant_and_parcel_match=False), "L24-D137-K6",
                   contains=["chưa chứng minh"])
        f.update(applicant_and_parcel_match=True)
        self.check("certificate", f, "L24-D137-K6",
                   contains=["nếu đã có hiệu lực", "430,25 m²", "thi hành thực tế"])
        self.check("certificate", dict(f, court_decision_number="TEST-72",
                                       court_decision_effective_on="2025-06-15"),
                   "L24-D137-K6", contains=["TEST-72", "15/06/2025", "nghĩa vụ tài chính"])
        self.outside("certificate", **f, already_has_certificate=True)

    def test_sale_of_house_is_not_automatically_sale_of_land(self):
        f = dict(certificate_topic="house_liquidation_document", contract_transfers_house=True)
        self.check("certificate", f, "L24-D137-K3-b", missing="contract_transfers_land_use_rights")
        self.check("certificate", dict(f, contract_transfers_land_use_rights=False), "L24-D137-K3-b",
                   contains=["Chưa đủ căn cứ", "chỉ ghi mua nhà"])
        self.check("certificate", dict(f, contract_transfers_land_use_rights=True), "L24-D137-K3-b",
                   contains=["Cần đối chiếu"])

    def test_old_form_effective_date_boundary(self):
        f = dict(new_form_only=True, legally_issued_assumed=True)
        self.check("certificate", f, "L24-D256-K3", missing="certificate_issued_on")
        self.outside("certificate", **f, certificate_issued_on="2024-08-01")
        f.update(certificate_issued_on="2024-07-31")
        self.check("certificate", f, "L24-D256-K3", contains=["vẫn có giá trị", "Không bắt buộc"])
        self.check("certificate", dict(f, legally_issued_assumed=None), "L24-D256-K3",
                   missing="legally_issued_assumed")
        for flag in ("certificate_revoked", "certificate_lost"):
            self.outside("certificate", **f, **{flag: True})

    def test_perennial_limit_group_and_grantee(self):
        f = dict(land_type="perennial_crop")
        self.check("limit", f, "L24-D176-K2", missing="grantee_type")
        self.outside("limit", **f, grantee_type="organization", locality_group="plain")
        f.update(grantee_type="individual")
        self.check("limit", f, "L24-D176-K2", missing="locality_group")
        for region, cap in (("plain", 10), ("trung du", 30), ("mountainous", 30)):
            self.check("limit", dict(f, locality_group=region), "L24-D176-K2", contains=[f"{cap} ha"])

    def test_forest_limit_distinguishes_subject_from_source(self):
        f = dict(land_type="protection_forest", source_certificate_holder_type="household")
        self.check("limit", f, "L24-D176-K3-a", missing="grantee_type")
        self.check("limit", dict(f, individual_grantee_eligibility_assumed=True),
                   "L24-D176-K3-a", contains=["rừng phòng hộ", "30 ha"])
        self.outside("limit", **f, grantee_type="company")

    def test_lease_inclusion_does_not_depend_on_payment(self):
        f = dict(tenure_type="state_lease", land_type="aquaculture", lessee_type="individual",
                 area_m2=17005.75, original_payment="annual", permitted_payment="one_time")
        for value in (None, False, True):
            self.check("limit", dict(f, actual_payment_verified=value), "L24-D176-K7",
                       contains=["Không tính 17.005,75 m²", "trả một lần", "cho thuê"])
        self.outside("limit", **dict(f, land_type="residential"))
        self.check("limit", dict(f, lessee_type=None), "L24-D176-K7", missing="lessee_type")
        self.outside("limit", **dict(f, lessee_type="organization"))

    def test_no_land_branch_leaks_2024_into_2013(self):
        for data in (request("registration", transaction="sublease", has_certificate=True,
                             infrastructure_construction_and_business_project=True),
                     request("certificate", joint_land_rights_assumed=True),
                     request("limit", land_type="perennial_crop", grantee_type="individual")):
            data["legal_version_id"] = "V-L13-2014-07-01"
            out = resolve_case(data)
            self.assertEqual(out["state"], "no_evidence")
            self.assertEqual(out["evidence_ids"], [])
            self.assertEqual(out["trace"], [])

    def test_bad_input_has_no_inference(self):
        for data in (
            request("registration", transaction="exchange_agricultural_land_use_rights",
                    agricultural_use_context=False),
            request("registration", has_certificate=False, certificate_lost=True),
            request("registration", same_parcel="false", requested_change="parcel_address"),
            request("certificate", certificate_topic="court_settlement_decision",
                    court_decision_effective_on="2024-11-31"),
            request("certificate", certificate_topic="spouse_names", joint_land_rights_assumed=1),
            request("certificate", scope="exempt", financial_verified="true"),
            request("limit", land_type="perennial_crop", grantee_type="individual", locality_group="x"),
            request("limit", tenure_type="state_lease", area_m2=-2),
            request("limit", tenure_type="state_lease", area_m2=True),
            request("limit", tenure_type="state_lease", area_m2=float("nan")),
        ):
            with self.subTest(facts=data["facts"]):
                result = resolve_case(data)
                self.assertEqual(result.get("error_type"), "invalid_input", result)
                self.assertEqual(result["trace"], [])
                self.assertEqual(result["evidence_ids"], [])

    def test_missing_direct_evidence_blocks_answer(self):
        from unittest.mock import patch
        from legal import versioning

        read = versioning.read_records

        def without_clause(path, key, **kwargs):
            rows = read(path, key, **kwargs)
            if key == "clause_id":
                del rows["L24-D137-K5"]
            return rows

        data = request("certificate", certificate_topic="document_in_previous_holder_name")
        with patch.object(versioning, "read_records", without_clause):
            result = resolve_case(data)
        self.assertEqual(result["error_type"], "data_read")
        self.assertIn("L24-D137-K5", result["reason"])
        self.assertIsNone(result["conclusion"])
        self.assertEqual(result["evidence_ids"], [])

    def test_bad_evidence_also_blocks_clarification(self):
        from unittest.mock import patch
        from legal import versioning

        read = versioning.read_records
        data = request("certificate", joint_land_rights_assumed=True)
        for change in ({"source_id": "L13", "version_id": "V-L13-2014-07-01"},
                       {"clause": 3}, {"verbatim_text": " "}):
            def changed(path, key, **kwargs):
                rows = read(path, key, **kwargs)
                if key == "clause_id":
                    rows["L24-D135-K4"].update(change)
                return rows

            with self.subTest(change=change), patch.object(versioning, "read_records", changed):
                result = resolve_case(data)
                self.assertEqual(result["error_type"], "data_read")
                self.assertIn("L24-D135-K4", result["reason"])
                self.assertIsNone(result["clarifying_question"])
                self.assertEqual(result["trace"], [])
