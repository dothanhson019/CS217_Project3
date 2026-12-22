"""Suy diễn các nhánh S04 từ dữ kiện đã chuẩn hóa và kho căn cứ."""

from datetime import date
from decimal import Decimal
from math import isfinite
from unicodedata import normalize

from . import comparison_rules
from .comparison_rules import PROVINCE_REGIONS, regional_limit
from .decisions import (
    ND123, ND151, NQ254, _answer, _clarify, _decision, _invalid, _outside_scope,
    _trace, checked, checked_start, number_text,
)
from .versioning import (
    L13,
    L24,
    VERSIONS_FILE,
    DataReadError,
    general_land_law_at,
    iso_date,
    load_versions,
    version_start,
)


VARIATION = "L24-D133-K1-a"
VARIATION_TERM = "L24-D133-K3"
PENALTY = "ND123_2024-D16-K2"
USE_CUTOFF = date(1980, 12, 18)
DOCUMENT_CUTOFF = date(1993, 10, 15)
SINGLE_LAW_INTENTS = ("registration", "certificate", "limit")
EXCHANGE_TOPIC = "exchange_document_conditions"


# Dữ kiện được chuẩn hóa trên bản sao. Các chủ đề mới có thể được định
# tuyến trước khi có quy tắc suy diễn. Không suy từ mã ca hoặc đáp án.
REGION_ALIASES = {
    "đông nam bộ": "southeast",
    "đồng bằng sông cửu long": "mekong_delta",
    "khác": "other",
}
LAND_TYPE_ALIASES = {
    "đất trồng lúa": "rice",
    "đất trồng cây hằng năm": "annual_crops",
    "đất trồng cây hằng năm khác": "other_annual_crop",
    "đất trồng cây lâu năm": "perennial_crop",
    "đất rừng phòng hộ": "protection_forest",
    "đất nuôi trồng thủy sản": "aquaculture",
    "đất nông nghiệp": "agricultural",
}
CERTIFICATE_TOPICS = (
    EXCHANGE_TOPIC, "stable_use_period", "document_in_previous_holder_name",
    "court_settlement_decision", "house_liquidation_document",
    "spouse_names", "financial_condition", "existing_certificate_validity",
)
COMPARISON_TOPICS = (
    "gift_registration", "inheritance_deadline", "contribution_deadline",
    "asset_registration", "measured_area", "rice_transfer", "transfer_duration",
)
ANNUAL_SUBTYPES = ("rice", "specialized_rice", "other_annual_crop")
ANNUAL_CROPS = (*ANNUAL_SUBTYPES, "annual_crops")
DATED_INTENTS = ("parcel_split_area", "annual_land_use_plan")


def _token(value, field):
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} phải là chuỗi có nội dung hoặc null.")
    return " ".join(normalize("NFC", value).casefold().split())


def _topic(facts, field, choices, inferred):
    explicit = facts.get(field)
    if explicit is None:
        return inferred
    if explicit not in choices:
        raise ValueError(f"facts.{field} không thuộc các chủ đề đã hỗ trợ.")
    if inferred is not None and explicit != inferred:
        raise ValueError(f"facts.{field} mâu thuẫn với dữ kiện định tuyến.")
    return explicit


def _one_topic(candidates):
    matches = [topic for topic, active in candidates if active]
    if len(matches) > 1:
        raise ValueError("Dữ kiện chỉ ra nhiều chủ đề. Cần tách yêu cầu trước khi gọi.")
    return matches[0] if matches else None


def _certificate_topic(f):
    inferred = _one_topic([
        (EXCHANGE_TOPIC, f.get("exchange_document_year") is not None),
        ("spouse_names", f.get("joint_land_rights_assumed") is True
         or f.get("spouses_agreed_on_representative") is not None),
        ("financial_condition", f.get("scope") in (
            "ordinary_payment_branch", "exempt", "not_required", "deferred", "annual_rent",
        ) or f.get("land_use_fee_paid_in_full") is not None),
        ("existing_certificate_validity", f.get("new_form_only") is True),
    ])
    topic = _topic(f, "certificate_topic", CERTIFICATE_TOPICS, inferred)
    if topic == "stable_use_period" and f.get("has_land_rights_documents") is True:
        raise ValueError("Nhánh không giấy tờ mâu thuẫn với has_land_rights_documents.")
    if topic is None and f.get("has_land_rights_documents") is False:
        return "stable_use_period"
    return topic


def _comparison_topic(f):
    tx = f.get("transaction")
    inferred = _one_topic([
        ("asset_registration", f.get("asset_type") == "house"),
        ("measured_area", f.get("request_type") == "certificate_exchange"
         and (f.get("measured_area_m2") is not None or f.get("recorded_area_m2") is not None)),
        ("rice_transfer", tx == "transfer" and f.get("land_type") in ("rice", "specialized_rice")
         and (f.get("recipient_type") is not None or f.get("recipient_directly_produces_agriculture") is not None)),
        ("transfer_duration", tx == "transfer"
         and (f.get("legal_stable_long_term_status_assumed") is not None
              or f.get("land_use_purpose_unchanged_assumed") is not None)),
        ("contribution_deadline", tx == "capital_contribution"),
        ("gift_registration", tx == "gift"),
        ("inheritance_deadline", tx == "inheritance"
         or (tx is None and f.get("inheritance_procedure_on") is not None)),
    ])
    topic = _topic(f, "comparison_topic", COMPARISON_TOPICS, inferred)
    required_tx = {
        "gift_registration": "gift", "inheritance_deadline": "inheritance",
        "contribution_deadline": "capital_contribution",
        "transfer_duration": "transfer", "rice_transfer": "transfer",
    }.get(topic)
    if required_tx and tx is not None and tx != required_tx:
        raise ValueError("facts.comparison_topic mâu thuẫn với facts.transaction.")
    return topic


def _registration_topic(f):
    tx = f.get("transaction")
    return _one_topic([
        ("managed_land", f.get("allocation_purpose") == "management"),
        ("exchange", tx == "exchange_agricultural_land_use_rights"),
        ("sublease", tx == "sublease"),
        ("adjacent_right", f.get("established_adjacent_parcel_right") is not None),
        ("parcel_address", f.get("requested_change") == "parcel_address"),
        ("lost_certificate", f.get("certificate_lost") is True),
    ])


def _limit_topic(f):
    scope = f.get("allocation_scope")
    if scope not in (None, "general_limit", "inclusion"):
        raise ValueError("facts.allocation_scope nhận general_limit, inclusion hoặc null.")
    if scope == "inclusion" or (scope is None and f.get("tenure_type") == "state_lease"):
        return "inclusion"
    if f.get("land_type") in ANNUAL_CROPS:
        return "annual_crops"
    return {"perennial_crop": "perennial", "protection_forest": "protection_forest"}.get(
        f.get("land_type")
    )


def prepare_land_case(payload):
    """Trả bản sao đầu vào và tên nhánh. Chưa đọc kho hay suy diễn."""
    intent = payload["intent"]
    f = payload["facts"].copy()
    data = {**payload, "facts": f}
    for field in ("land_type", "region", "transaction", "certificate_topic", "comparison_topic",
                  "allocation_scope", "allocation_purpose", "tenure_type", "request_type",
                  "requested_change", "conduct", "asset_type", "locality_group", "scope",
                  "recipient_type", "established_adjacent_parcel_right", "lessee_type",
                  "grantee_type", "land_rent_payment", "original_payment", "permitted_payment",
                  "role_for_parcel", "comparison_scope", "sanction_scope", "land_use", "court_level"):
        if f.get(field) is not None:
            f[field] = _token(f[field], f"facts.{field}")
    for field, aliases in (("region", REGION_ALIASES), ("land_type", LAND_TYPE_ALIASES)):
        if f.get(field) is not None:
            f[field] = aliases.get(f[field], f[field])
    for field in ("has_certificate", "land_registered", "land_in_use", "has_land_rights_documents",
                  "directly_produces_agriculture", "directly_farmed", "joint_land_rights_assumed",
                  "spouses_agreed_on_representative", "land_use_fee_paid_in_full",
                  "new_form_only", "certificate_lost", "legal_stable_long_term_status_assumed",
                  "infrastructure_construction_and_business_project", "state_allocation",
                  "applicant_requests_update", "recipient_directly_produces_agriculture",
                  "planned_building_area_subject_to_annual_recovery_or_conversion",
                  "agricultural_use_context", "same_parcel", "address_change_after_reorganization",
                  "applicant_is_registered_holder", "replacement_application_received",
                  "first_certificate_application", "certification_eligibility_assumed",
                  "financial_verified", "rental_decision", "rental_contract",
                  "transferred_under_procedure_before_transition", "applicant_and_parcel_match",
                  "already_has_certificate", "actual_enforcement_verified", "contract_transfers_house",
                  "contract_transfers_land_use_rights", "company_manages_land", "legally_issued_assumed",
                  "certificate_revoked", "individual_grantee_eligibility_assumed",
                  "house_built", "planned_land_certificate_exchange", "request_asset_registration",
                  "boundaries_unchanged", "adjacent_boundary_dispute", "lawful_transfer_assumed",
                  "land_use_purpose_unchanged_assumed", "no_other_rice_land_to_aggregate_assumed",
                  "ordinary_minimum_area_rule_assumed", "remaining_land_use_unchanged",
                  "terrain_deformed", "surface_slope_changed", "permitted_use_capacity_reduced",
                  "lawful_land_improvement_exception", "use_before_1993_cutoff"):
        if f.get(field) is not None and type(f[field]) is not bool:
            raise ValueError(f"facts.{field} phải là Boolean hoặc null.")
    if intent == "registration" and f.get("has_certificate") is True and f.get("land_registered") is False:
        raise ValueError("Không thể vừa có Giấy chứng nhận vừa chưa từng đăng ký cho cùng thửa tại cùng mốc.")
    if intent == "compare" or intent in DATED_INTENTS:
        for key in ("area_m2", "other_rice_area_m2", "recorded_area_m2", "measured_area_m2",
                    "parcel_area_m2", "planned_split_area_m2", "remaining_area_m2",
                    "planned_building_area_m2"):
            area = f.get(key)
            if area is not None and (type(area) not in (int, float)
                                     or (isinstance(area, float) and not isfinite(area))
                                     or area < 0 or (area == 0 and key != "other_rice_area_m2")):
                raise ValueError(f"facts.{key} cần diện tích hữu hạn hợp lệ theo m² hoặc null.")
        for key in ("asset_ref", "locality", "province"):
            if f.get(key) is not None:
                _token(f[key], f"facts.{key}")
    if intent in SINGLE_LAW_INTENTS:
        for field in ("certificate_issued_on", "land_register_confirmed_on", "transfer_document_on",
                      "court_decision_effective_on", "land_use_fee_notice_on", "document_dated_on",
                      "actual_signature_on", "commune_and_cooperative_confirmed_on"):
            if f.get(field) is not None:
                try:
                    iso_date(f[field])
                except ValueError as exc:
                    raise ValueError(f"facts.{field} phải là ngày ISO YYYY-MM-DD hoặc null.") from exc
        area = f.get("area_m2")
        if area is not None and (type(area) not in (int, float) or area <= 0
                                 or (isinstance(area, float) and not isfinite(area))):
            raise ValueError("facts.area_m2 phải là số dương hữu hạn hoặc null.")
        number = f.get("court_decision_number")
        if number is not None and (not isinstance(number, str) or not number.strip()):
            raise ValueError("facts.court_decision_number phải là chuỗi có nội dung hoặc null.")
    if intent in DATED_INTENTS:
        if f.get("land_location") is not None:
            if not isinstance(f["land_location"], str) or not f["land_location"].strip():
                raise ValueError("facts.land_location phải là chuỗi có nội dung hoặc null.")
            f["land_location"] = f["land_location"].strip()
        outer, inner = data.get("legal_as_of"), f.get("as_of")
        if outer is not None and inner is not None and outer != inner:
            raise ValueError("legal_as_of mâu thuẫn với facts.as_of.")
        when = outer if outer is not None else inner
        if when is not None:
            try:
                iso_date(when)
            except ValueError as exc:
                raise ValueError("Mốc xét phải là ngày ISO YYYY-MM-DD.") from exc
            data["legal_as_of"] = when
        return data, intent
    if intent == "limit":
        groups = {"đồng bằng": "plain", "trung du": "midland", "miền núi": "mountainous"}
        if f.get("locality_group") in groups:
            f["locality_group"] = groups[f["locality_group"]]
        if f.get("region") not in (None, "southeast", "mekong_delta", "other"):
            raise ValueError("facts.region không thuộc các nhóm địa bàn đã hỗ trợ.")
        farm, alias = f.get("directly_produces_agriculture"), f.get("directly_farmed")
        if farm is not None and alias is not None and farm != alias:
            raise ValueError("Hai trường về trực tiếp sản xuất nông nghiệp mâu thuẫn.")
        topic = _limit_topic(f)
    elif intent == "certificate":
        topic = _certificate_topic(f)
    elif intent == "compare":
        topic = _comparison_topic(f)
    elif intent == "registration":
        topic = _registration_topic(f)
    elif intent == "sanction" and f.get("conduct") == "mechanical_grading":
        outer, inner = data.get("legal_as_of"), f.get("as_of")
        if outer is not None and inner is not None and outer != inner:
            raise ValueError("legal_as_of mâu thuẫn với facts.as_of.")
        when = outer if outer is not None else inner
        if when is not None:
            iso_date(when)
            if f.get("sanction_decision_on") not in (None, when):
                raise ValueError("Mốc xét khác ngày xử phạt. Cần tách hai yêu cầu.")
            data["legal_as_of"] = when
        if f.get("violation_month") is not None:
            try:
                iso_date(f"{f['violation_month']}-01")
            except ValueError as exc:
                raise ValueError("facts.violation_month phải là tháng YYYY-MM.") from exc
        for key in ("detection_on", "sanction_decision_on", "conduct_on"):
            if f.get(key) is not None:
                try:
                    iso_date(f[key])
                except ValueError as exc:
                    raise ValueError(f"facts.{key} phải là ngày ISO YYYY-MM-DD.") from exc
        if f.get("transaction") is not None:
            raise ValueError("Tách xử phạt về địa hình với xử phạt giao dịch.")
        topic = "terrain_deformation"
    else:
        topic = None
    return data, f"{intent}.{topic}" if topic else intent


def pending_rule(route):
    """Không dùng kết quả này để xác nhận nhãn thiếu nguồn của bộ chấm."""
    return {
        "state": "no_evidence",
        "routing": {"route": route, "status": "pending_rule"},
        "reason": f"S04 đã nhận diện nhánh {route} nhưng chưa triển khai quy tắc suy diễn. "
                  "Chưa xác minh phạm vi chứng cứ của chỉ mục.",
    }


def _managed_land(f):
    # TH2 R19: giao quản lý và chưa đăng ký. R11 về cấp giấy là vấn đề khác.
    ref = "L24-D132-K1-c"
    fields = ("allocation_purpose", "state_allocation", "land_registered")
    if f.get("state_allocation") is None:
        return _decision(f, "check_management", ref, fields,
                         "Thửa đất có được Nhà nước giao để quản lý không?",
                         "Cần xác định căn cứ giao quản lý.", missing="state_allocation")
    if not f["state_allocation"]:
        return _outside_scope("Chưa xác lập trường hợp Nhà nước giao đất để quản lý.")
    if f.get("land_registered") is None:
        return _decision(f, "check_management", ref, fields,
                         "Tại thời điểm cần xét, thửa đất được giao quản lý đã đăng ký chưa?",
                         "Tình trạng đăng ký quyết định việc áp dụng điểm c khoản 1 Điều 132.",
                         missing="land_registered")
    text = ("Thửa đất đã đăng ký nên không thuộc trường hợp đăng ký lần đầu tại điểm c khoản 1 Điều 132."
            if f["land_registered"] else
            "Thực hiện đăng ký đất đai lần đầu vì tại thời điểm xét, thửa đất được Nhà nước "
            "giao để quản lý và chưa đăng ký.")
    return _decision(f, "classify_managed_land", ref, fields, text)


# Mỗi sự kiện có điều kiện riêng ngoài việc thửa đất đã có GCN.
_VARIATIONS = {
    "registration.exchange": (
        VARIATION, "transaction", "chuyển đổi quyền sử dụng đất nông nghiệp", (),
    ),
    "registration.sublease": (
        VARIATION, "transaction",
        "cho thuê lại quyền sử dụng đất trong dự án xây dựng kinh doanh kết cấu hạ tầng",
        (("infrastructure_construction_and_business_project",
          "Việc cho thuê lại có thuộc dự án xây dựng kinh doanh kết cấu hạ tầng không?"),),
    ),
    "registration.adjacent_right": (
        "L24-D133-K1-l", "established_adjacent_parcel_right",
        "xác lập quyền về lối đi đối với thửa đất liền kề", (),
    ),
    "registration.parcel_address": (
        "L24-D133-K1-d", "requested_change", "thay đổi địa chỉ của chính thửa đất theo yêu cầu",
        (("same_parcel", "Địa chỉ mới có thuộc chính thửa đất ghi trên Giấy chứng nhận không?"),
         ("applicant_requests_update", "Người sử dụng đất có yêu cầu cập nhật địa chỉ thửa đất không?")),
    ),
    "registration.lost_certificate": (
        "L24-D133-K1-o", "certificate_lost", "yêu cầu cấp lại Giấy chứng nhận đã mất",
        (("applicant_is_registered_holder", "Người yêu cầu có đứng tên trên Giấy chứng nhận đã mất không?"),
         ("replacement_application_received", "Cơ quan đã tiếp nhận yêu cầu cấp lại giấy do mất chưa?")),
    ),
}


def _variation(f, route):
    ref, trigger, event, checks = _VARIATIONS[route]
    if route == "registration.adjacent_right" and f[trigger] != "passage":
        return _outside_scope("Nhánh này xét quyền về lối đi đã được xác lập.")
    if route == "registration.exchange" and f.get("agricultural_use_context") is False:
        return _invalid("Loại chuyển đổi đất nông nghiệp mâu thuẫn với agricultural_use_context.")
    if route == "registration.lost_certificate" and f.get("has_certificate") is False:
        return _invalid("Mất giấy đã cấp mâu thuẫn với has_certificate = false.")
    fields = [trigger]
    if route == "registration.exchange":
        fields.append("agricultural_use_context")
    for field, question in (("has_certificate", "Thửa đất đã được cấp Giấy chứng nhận chưa?"), *checks):
        fields.append(field)
        if f.get(field) is None:
            return _decision(f, "check_variation", ref, fields, question,
                             f"Cần xác định điều kiện {field} để phân loại việc {event}.",
                             missing=field)
        if not f[field]:
            return _outside_scope(f"Chưa đủ điều kiện áp dụng nhánh {event}. "
                                  f"Dữ kiện {field} có giá trị false.")
    text = f"Thửa đất đã có Giấy chứng nhận. Thực hiện đăng ký biến động đất đai do {event}."
    if route == "registration.parcel_address":
        fields.append("address_change_after_reorganization")
        if f.get("address_change_after_reorganization") is True:
            text += " Không suy ra mọi người đều phải đổi giấy ngay sau sắp xếp hành chính."
    return _decision(f, "classify_variation", ref, fields, text)


def _registration(facts):
    registered = facts.get("land_registered")
    if registered is not None and type(registered) is not bool:
        return _invalid("facts.land_registered phải là Boolean hoặc null.")
    if facts.get("has_certificate") is True and facts.get("transaction") in (
        "transfer", "gift", "inheritance",
    ):
        reason = "Thửa đất đã có Giấy chứng nhận và phát sinh giao dịch thuộc điểm a khoản 1 Điều 133."
        trace = _trace("classify_registration", ("has_certificate", "transaction"), (VARIATION,), reason)
        conclusion = "Thực hiện đăng ký biến động đất đai."
        if facts["transaction"] == "inheritance":
            conclusion = ("Thực hiện đăng ký biến động đất đai do thay đổi người sử dụng "
                          "thửa đất đã có Giấy chứng nhận sau khi nhận thừa kế.")
        return _answer(conclusion, reason, [trace])
    if facts.get("land_in_use") is True:
        if registered is None:
            return _clarify(
                "land_registered",
                "Tình trạng đăng ký quyết định có thuộc trường hợp đăng ký lần đầu hay không.",
                "Thửa đất đã đăng ký đất đai hay chưa?",
            )
        if registered is False:
            reason = "Thửa đất đang sử dụng và chưa đăng ký thuộc điểm a khoản 1 Điều 132."
            trace = _trace("classify_registration", ("land_in_use", "land_registered"), ("L24-D132-K1-a",), reason)
            return _answer("Thực hiện đăng ký đất đai lần đầu.", reason, [trace])
    return _outside_scope("Kho lô này thiếu căn cứ cho loại hồ sơ đăng ký đã mô tả.")


def _exchange_document_conditions(facts):
    year = facts.get("exchange_document_year")
    if year is not None and (type(year) is not int or not 1 <= year <= 9999):
        return _invalid("facts.exchange_document_year phải là năm hợp lệ hoặc null.")
    signed = facts.get("actual_signature_on")
    if signed is not None:
        when = iso_date(signed)
        relation = "trước" if when < DOCUMENT_CUTOFF else "từ"
        time_note = f"Ngày ký thực tế {when:%d/%m/%Y} thuộc giai đoạn {relation} 15/10/1993."
        if year is not None and year != when.year:
            time_note += f" Cần đối chiếu riêng năm lập giấy {year} do khác năm ký."
    elif year is None or year == DOCUMENT_CUTOFF.year:
        time_note = "Cần xác định ngày lập giấy so với 15/10/1993."
    elif year < DOCUMENT_CUTOFF.year:
        time_note = f"Năm lập giấy {year} thuộc thời kỳ trước 15/10/1993."
    else:
        time_note = f"Năm lập giấy {year} nằm sau mốc 15/10/1993."
    reason = (
        f"{time_note} Xác nhận của hợp tác xã và xác nhận của UBND cấp xã là hai dữ kiện riêng."
    )
    conclusion = (
        "Kiểm việc sử dụng đất ổn định, giấy lập trước 15/10/1993 có nội dung thuộc nhóm "
        "giấy tờ chuyển nhượng và xác nhận của UBND cấp xã về việc đã sử dụng đất trước 15/10/1993."
    )
    fields = [key for key in ("certificate_topic", "exchange_document_year") if key in facts]
    # Ngày ghi trên giấy và ngày xác nhận không thay thế thời điểm lập thực tế.
    notes = []
    for key, label in (("document_dated_on", "ngày đề trên giấy"),
                       ("commune_and_cooperative_confirmed_on", "ngày xác nhận")):
        if facts.get(key) is not None:
            fields.append(key)
            notes.append(f"{label} {iso_date(facts[key]):%d/%m/%Y}")
    if "actual_signature_on" in facts:
        fields.append("actual_signature_on")
    if signed or notes:
        if signed:
            conclusion += " " + time_note
        elif notes:
            conclusion += " Không thể suy ngày ký thực tế chỉ từ " + " và ".join(notes) + "."
        conclusion += (" Cần kiểm nội dung chuyển quyền, chữ ký và mô tả ranh giới "
                       "có khớp đúng phần đất xin cấp giấy hay không.")
        reason = conclusion + " " + reason
    step = _trace("check_exchange_document", fields, ("L24-D137-K1-d",), reason)
    return _answer(conclusion, reason, [step])


def _stable_use_period(facts):
    start = facts.get("stable_use_start_on")
    before_year = facts.get("stable_use_started_before_year")
    if before_year is not None and (type(before_year) is not int or not 1 <= before_year <= 9999):
        return _invalid("facts.stable_use_started_before_year phải là năm hợp lệ hoặc null.")
    prior = facts.get("use_before_1993_cutoff")
    fields = [key for key in ("has_land_rights_documents", "stable_use_start_on",
                              "use_before_1993_cutoff", "land_use") if key in facts]
    if prior is False and before_year is not None and before_year <= DOCUMENT_CUTOFF.year:
        return _invalid("Giới hạn năm bắt đầu sử dụng mâu thuẫn với mốc 15/10/1993.")
    if before_year is not None:
        fields.append("stable_use_started_before_year")
    if start is not None:
        try:
            start = iso_date(start)
        except ValueError:
            return _invalid("facts.stable_use_start_on phải là ngày dạng YYYY-MM-DD hoặc null.")
        if before_year is not None and start.year >= before_year:
            return _invalid("facts.stable_use_start_on mâu thuẫn với facts.stable_use_started_before_year.")
        if prior is not None and (start < DOCUMENT_CUTOFF) != prior:
            return _invalid("Ngày bắt đầu sử dụng mâu thuẫn với dữ kiện sử dụng trước 15/10/1993.")
        if start >= DOCUMENT_CUTOFF:
            return _outside_scope("Kho lô này bao phủ khoản 1 và khoản 2 Điều 138, đến trước 15/10/1993.")

    if prior is False:
        return _outside_scope("Chưa có căn cứ Điều 138 cho nhóm sử dụng từ 15/10/1993 trở đi.")
    if start is not None or (before_year is not None and before_year <= USE_CUTOFF.year):
        first_period = start is None or start < USE_CUTOFF
        if first_period:
            evidence = "L24-D138-K1"
            conclusion = "Thuộc nhóm sử dụng đất trước ngày 18/12/1980 tại khoản 1 Điều 138."
        else:
            evidence = "L24-D138-K2"
            conclusion = "Thuộc nhóm sử dụng đất từ 18/12/1980 đến trước 15/10/1993 tại khoản 2 Điều 138."
        return _answer(conclusion, conclusion, [_trace("classify_use_period", fields, (evidence,), conclusion)])

    evidence_ids = ["L24-D138-K1", "L24-D138-K2"]
    reason = "Cần xác định mốc bắt đầu sử dụng ổn định so với 18/12/1980 để chọn khoản của Điều 138."
    if before_year is not None and before_year <= DOCUMENT_CUTOFF.year:
        later = f"trong khoảng từ ngày 18/12/1980 đến trước năm {before_year}"
    else:
        later = "từ ngày 18/12/1980 trở đi"
    purpose = " vào mục đích ở" if facts.get("land_use") == "residential" else ""
    question = f"Gia đình bắt đầu sử dụng ổn định thửa đất{purpose} trước ngày {USE_CUTOFF:%d/%m/%Y}"
    if prior is True and (before_year is None or before_year > DOCUMENT_CUTOFF.year):
        question += f", hay từ ngày đó đến trước ngày {DOCUMENT_CUTOFF:%d/%m/%Y}?"
        reason += " Đã biết việc sử dụng trước mốc 15/10/1993, chưa biết ngày bắt đầu."
    else:
        question += f" hay {later}?"
    return {
        "state": "need_clarification",
        "reason": reason,
        "evidence_ids": evidence_ids,
        "missing_facts": ["stable_use_start_on"],
        "clarifying_question": question,
        "trace": [_trace("check_use_period", fields, evidence_ids, reason)],
    }


def _certificate(facts):
    topic = facts.get("certificate_topic")
    if topic == EXCHANGE_TOPIC or facts.get("exchange_document_year") is not None:
        return _exchange_document_conditions(facts)
    if facts.get("has_land_rights_documents") is False:
        return _stable_use_period(facts)
    return _outside_scope("Kho lô này bao phủ giấy đổi đất và phân nhóm thời điểm sử dụng đất không có giấy tờ.")


def _spouse_names(f):
    # TH2 R06: không thỏa thuận khác thì ghi cả hai. Chưa biết khác với không.
    ref = "L24-D135-K4"
    joint = "joint_land_rights_assumed"
    agreed = "spouses_agreed_on_representative"
    fields = ("certificate_topic", joint, "first_certificate_application",
              "certification_eligibility_assumed", agreed)
    if f.get(joint) is None:
        return _decision(f, "check_joint_rights", ref, fields,
                         "Quyền sử dụng đất có là tài sản chung của vợ chồng không?",
                         "Việc cùng sử dụng đất chưa xác định chế độ tài sản.", missing=joint)
    if not f[joint] or f.get("first_certificate_application") is False:
        return _outside_scope("Nhánh ghi tên khi cấp lần đầu chỉ xét quyền chung của vợ chồng.")
    if f.get("certification_eligibility_assumed") is False:
        return _outside_scope("Chưa đáp ứng giả thiết đủ điều kiện cấp giấy.")
    if f.get(agreed) is None:
        return _decision(f, "check_spouse_agreement", ref, fields,
                         "Hai vợ chồng anh chị đã thỏa thuận để một người đứng tên đại diện "
                         "cho cả hai trên Giấy chứng nhận chưa?",
                         "Quyền là tài sản chung. Cách ghi tên phụ thuộc thỏa thuận đại diện.",
                         missing=agreed)
    text = ("Theo thỏa thuận, có thể ghi tên một người đại diện cho cả hai vợ chồng."
            if f[agreed] else
            "Không có thỏa thuận đại diện nên phải ghi họ tên của cả hai vợ chồng.")
    return _decision(f, "determine_spouse_names", ref, fields, text,
                     "Chỉ xét việc ghi tên đối với quyền chung khi cấp giấy. " + text)


def _financial_condition(f):
    # TH2 R10: chỉ kết luận về nghĩa vụ tài chính được hỏi.
    ref = "L24-D135-K3"
    paid = "land_use_fee_paid_in_full"
    scope = f.get("scope")
    fields = ("certificate_topic", "scope", "land_use_fee_notice_on", paid)
    if scope in ("exempt", "not_required", "deferred"):
        key = "financial_verified"
        fields = ("certificate_topic", "scope", key)
        if f.get(key) is None:
            return _decision(f, "verify_financial_exception", ref, fields,
                             "Cơ quan có thẩm quyền đã xác nhận diện miễn, ghi nợ hoặc không phải nộp chưa?",
                             "Cần xác nhận đúng diện áp dụng.", missing=key)
        text = ("Đã có xác nhận của cơ quan có thẩm quyền về diện áp dụng."
                if f[key] else "Chưa xác nhận được diện ngoại lệ để áp dụng.")
    elif scope == "annual_rent":
        fields = ("certificate_topic", "scope", "rental_decision", "rental_contract")
        for key, question in (("rental_decision", "Đã có quyết định cho thuê đất chưa?"),
                              ("rental_contract", "Đã ký hợp đồng thuê đất chưa?")):
            if f.get(key) is None:
                return _decision(f, "verify_annual_rent", ref, fields, question,
                                 "Cần kiểm quyết định và hợp đồng thuê đất.", missing=key)
            if not f[key]:
                return _decision(f, "verify_annual_rent", ref, fields,
                                 "Chưa đủ cả quyết định cho thuê và hợp đồng thuê đất.")
        text = "Đã có quyết định cho thuê và hợp đồng thuê đất trả tiền hằng năm."
    elif scope in (None, "ordinary_payment_branch"):
        if f.get(paid) is None:
            return _decision(f, "verify_fee_payment", ref, fields,
                             "Anh/chị đã nộp đủ khoản tiền sử dụng đất theo thông báo của chính hồ sơ này chưa?",
                             "Thông báo tiền sử dụng đất chưa chứng minh việc nộp đủ tiền.",
                             missing=paid)
        text = ("Đã nộp đủ nên đáp ứng điều kiện đối với riêng khoản tiền sử dụng đất này."
                if f[paid] else "Chưa nộp đủ nên chưa đáp ứng điều kiện đối với khoản tiền này.")
    else:
        return _invalid("facts.scope không thuộc các nhánh điều kiện tài chính.")
    return _decision(f, "check_financial_condition", ref, fields,
                     text + " Chưa thể kết luận về toàn bộ điều kiện cấp Giấy chứng nhận.")


def _previous_holder(f, effective):
    cutoff = effective.strftime("%d/%m/%Y")
    first = "L24-D137-K1-c"
    second = "L24-D137-K5"
    key = "transferred_under_procedure_before_transition"
    register = (
        "Kiểm việc sử dụng đất ổn định, sổ đăng ký ruộng đất hoặc sổ địa chính được lập "
        "trước 15/10/1993 và tên người sử dụng trước trong sổ."
    )
    link = (
        "Đối chiếu giấy chuyển quyền với đúng người và đúng phần đất đang sử dụng, "
        f"kiểm việc chưa thực hiện thủ tục chuyển quyền theo quy định trước {cutoff} "
        "và tình trạng đất không có tranh chấp."
    )
    # Câu hỏi danh mục điều kiện vẫn trả lời được khi chưa biết tình trạng thủ tục.
    fields = [k for k in ("certificate_topic", "land_register_confirmed_on") if k in f]
    check = _trace("check_land_register", fields, [first], register)
    fields = [k for k in ("scope", "transfer_document_on", key, "commune_no_dispute_confirmation_on")
              if k in f]
    if f.get("scope") == "assess_eligibility":
        if f.get(key) is None:
            result = _decision(f, "check_transfer_chain", second, fields,
                               f"Trước {cutoff}, thủ tục chuyển quyền đã được thực hiện theo quy định chưa?",
                               link, missing=key)
            result["trace"].insert(0, check)
            result["evidence_ids"].insert(0, first)
            return result
        if f[key]:
            link = f"Đã làm thủ tục trước {cutoff} nên không thỏa điều kiện chưa làm thủ tục tại khoản 5."
        else:
            link += " Việc chưa làm thủ tục mới là một trong các điều kiện cần xét."
    trace = [check, _trace("check_transfer_chain", fields, [second], link)]
    return _answer(register + " " + link, "Ngày xác nhận sổ và ngày lập sổ cần được phân biệt. "
                   "Chưa kết luận đủ mọi điều kiện cấp giấy.", trace)


def _court_document(f):
    ref = "L24-D137-K6"
    match = "applicant_and_parcel_match"
    fields = ("certificate_topic", "court_decision_number", "court_decision_effective_on",
              match, "area_m2", "already_has_certificate", "actual_enforcement_verified")
    if f.get("already_has_certificate") is True or f.get("has_certificate") is True:
        return _outside_scope("Cần phân biệt hồ sơ cấp lần đầu với phần đất đã có giấy.")
    if f.get(match) is None:
        return _decision(f, "check_decision_scope", ref, fields,
                         "Quyết định có công nhận đúng người xin cấp giấy và đúng phần đất này không?",
                         "Phải đối chiếu cả chủ thể và phạm vi đất.", missing=match)
    if not f[match]:
        return _decision(f, "check_decision_scope", ref, fields,
                         "Quyết định chưa chứng minh quyền cho đúng người và phần đất trong hồ sơ.")
    number = f.get("court_decision_number")
    when = f.get("court_decision_effective_on")
    label = "quyết định công nhận sự thỏa thuận của Tòa án"
    if number:
        label += f" số {number}"
    if when:
        label += " có hiệu lực ngày " + iso_date(when).strftime("%d/%m/%Y")
    else:
        label += " nếu đã có hiệu lực"
    area = _area_text(f)
    text = (f"Có thể nộp {label} để xem xét cấp Giấy chứng nhận lần đầu cho đúng người "
            f"và phần đất {area}được công nhận. Hiệu lực của quyết định không tự chứng minh "
            "việc thi hành thực tế. Cần đối chiếu điều kiện tại khoản 6 Điều 137 "
            "và nghĩa vụ tài chính liên quan trước khi quyết định cấp giấy.")
    reason = ("Hồ sơ đã có thông tin xác minh thi hành. Vẫn phải kiểm các điều kiện còn lại."
              if f.get("actual_enforcement_verified") is True else
              "Chỉ xét giá trị giấy tờ. Chưa xác minh việc thi hành thực tế.")
    return _decision(f, "check_court_document", ref, fields, text, reason)


def _liquidation_document(f):
    ref = "L24-D137-K3-b"
    fields = ("certificate_topic", "contract_transfers_house", "contract_transfers_land_use_rights",
              "company_manages_land", "land_rent_payment")
    for key, question in (("contract_transfers_house", "Hợp đồng có ghi việc mua thanh lý nhà không?"),
                          ("contract_transfers_land_use_rights",
                           "Hợp đồng có ghi chuyển quyền sử dụng đất kèm nhà không?")):
        if f.get(key) is None:
            return _decision(f, "check_contract_scope", ref, fields, question,
                             "Phải xác định phạm vi của hợp đồng thanh lý.", missing=key)
        if not f[key]:
            break
    if not f["contract_transfers_house"]:
        text = "Hợp đồng không ghi việc mua nhà nên chưa chứng minh việc thanh lý nhà gắn với đất ở."
    elif not f["contract_transfers_land_use_rights"]:
        text = "Chưa đủ căn cứ. Hợp đồng chỉ ghi mua nhà."
        if f.get("company_manages_land") and f.get("land_rent_payment") == "annual":
            text += " Công ty vẫn quản lý đất và trả tiền thuê đất hằng năm."
        text += " Riêng hợp đồng này chưa chứng minh việc thanh lý, hóa giá nhà ở gắn liền với đất ở."
    else:
        text = ("Cần đối chiếu việc thanh lý, hóa giá nhà ở gắn liền với đất ở. "
                "Việc hợp đồng ghi chuyển quyền chưa đủ để kết luận về toàn bộ hồ sơ.")
    return _decision(f, "check_contract_scope", ref, fields, text)


def _existing_certificate(f, effective):
    ref = "L24-D256-K3"
    fields = ("certificate_topic", "new_form_only", "has_certificate", "certificate_issued_on",
              "legally_issued_assumed", "certificate_lost", "certificate_revoked")
    if f.get("certificate_revoked") or f.get("certificate_lost"):
        return _outside_scope("Cần xử lý riêng việc thu hồi hoặc mất giấy.")
    if f.get("has_certificate") is False or f.get("new_form_only") is False:
        return _outside_scope("Phạm vi này chỉ xét giá trị của giấy đã cấp khi có mẫu mới.")
    for key, question in (("certificate_issued_on", "Giấy chứng nhận được cấp ngày nào?"),
                          ("legally_issued_assumed", "Giấy đã được cấp đúng quy định pháp luật chưa?")):
        if f.get(key) is None:
            return _decision(f, "check_existing_certificate", ref, fields, question,
                             "Phải kiểm mốc cấp giấy và tính hợp pháp của việc cấp.", missing=key)
    if not f["legally_issued_assumed"] or iso_date(f["certificate_issued_on"]) >= effective:
        return _outside_scope("Chưa thỏa điều kiện giấy cấp hợp pháp trước ngày Luật 2024 có hiệu lực.")
    return _decision(f, "check_existing_certificate", ref, fields,
                     "Giấy chứng nhận cấp hợp pháp vẫn có giá trị pháp lý. Không bắt buộc cấp đổi "
                     "chỉ vì có mẫu mới. Người sử dụng đất có thể đề nghị cấp đổi nếu có nhu cầu.",
                     f"Giấy cấp đúng quy định trước {effective:%d/%m/%Y}, thuộc khoản 3 Điều 256.")


def _comparison(facts):
    transaction = facts.get("transaction")
    inferred_from_date = transaction is None and facts.get("inheritance_procedure_on") is not None
    if inferred_from_date:
        try:
            iso_date(facts["inheritance_procedure_on"])
        except ValueError:
            return _invalid("facts.inheritance_procedure_on phải là ngày ISO hoặc null.")
    elif transaction is None:
        return _clarify(
            "transaction", "Chưa xác định giao dịch cần so sánh.",
            "Bạn muốn so sánh quy định cho loại giao dịch nào?",
        )
    elif not isinstance(transaction, str) or not transaction.strip():
        return _invalid("facts.transaction phải là chuỗi có nội dung hoặc null.")

    court_fields = ()
    if transaction == "gift" and facts.get("has_certificate") is True:
        sides = (
            (L13, "Đăng ký biến động", "L13-D95-K4-a"),
            (L24, "Đăng ký biến động", VARIATION),
        )
        conclusion = (
            "Cả hai luật cùng xếp việc tặng cho quyền sử dụng thửa đất đã có Giấy chứng nhận "
            "vào trường hợp đăng ký biến động."
        )
        fields = ("transaction", "has_certificate")
        sequence = facts.get("gift_sequence")
        if sequence is not None:
            if type(sequence) is not int or sequence < 1:
                return _invalid("facts.gift_sequence phải là số thứ tự dương.")
            fields += ("gift_sequence",)
            scope = f"Riêng lần tặng cho thứ {sequence} đối với thửa đất đã có Giấy chứng nhận"
            conclusion = f"{scope} thuộc đăng ký biến động theo cả hai luật."
            sides = [(version, f"{scope} thuộc đăng ký biến động.", ref) for version, _, ref in sides]
    elif transaction == "inheritance" or inferred_from_date:
        sides = (
            (L13, "Ngày phân chia xong quyền sử dụng đất là di sản thừa kế", "L13-D95-K6"),
            (L24, "Ngày phân chia xong quyền sử dụng đất là di sản thừa kế theo pháp luật dân sự, "
                  "hoặc ngày bản án, quyết định của Tòa án có hiệu lực pháp luật trong trường hợp tương ứng",
             VARIATION_TERM),
        )
        conclusion = (
            "Cả hai luật đều có mốc phân chia xong di sản. Luật 2024 nêu thêm mốc bản án hoặc "
            "quyết định của Tòa án có hiệu lực pháp luật."
        )
        fields = ("inheritance_procedure_on",) if inferred_from_date else ("transaction",)
        division_keys = ("actual_inheritance_division_completed_on", "inheritance_divided_on")
        dates = {}
        for key in (*division_keys, "court_decision_effective_on"):
            if facts.get(key) is not None:
                try:
                    dates[key] = iso_date(facts[key])
                except ValueError:
                    return _invalid(f"facts.{key} phải là ngày ISO YYYY-MM-DD.")
        known = {dates[key] for key in division_keys if key in dates}
        if len(known) > 1:
            return _invalid("Hai mốc phân chia xong di sản không thống nhất.")
        effective = dates.get("court_decision_effective_on")
        if effective or known:
            divided = next(iter(known), None)
            old = "Tính từ ngày phân chia xong quyền sử dụng đất là di sản thừa kế."
            old += (f" Ngày phân chia xong là {divided:%d/%m/%Y}." if divided
                    else " Hồ sơ chưa xác định ngày phân chia xong.")
            new = ("Tính từ ngày phân chia xong di sản theo pháp luật dân sự hoặc ngày bản án, "
                   "quyết định của Tòa án có hiệu lực pháp luật, tùy trường hợp.")
            if effective:
                court_fields = tuple(k for k in ("court_level", "court_decision_effective_on") if k in facts)
                label = "bản án phúc thẩm" if facts.get("court_level") == "appeal" else "bản án, quyết định"
                new += f" Với nhánh {label}, mốc có hiệu lực là {effective:%d/%m/%Y}."
            elif divided:
                new += f" Với nhánh phân chia theo pháp luật dân sự, mốc là {divided:%d/%m/%Y}."
            sides = ((L13, old, "L13-D95-K6"), (L24, new, VARIATION_TERM))
            conclusion = (f"Theo Luật 2013, thời hạn được tính {old.removeprefix('Tính ')} "
                          f"Theo Luật 2024, thời hạn được tính {new.removeprefix('Tính ')}")
            fields += tuple(k for k in division_keys if k in facts)
    else:
        return _outside_scope("Kho lô này chưa có cặp căn cứ so sánh cho giao dịch đã mô tả.")
    by_version = [
        {"version_id": version_id, "conclusion": text, "evidence_ids": [ref]}
        for version_id, text, ref in sides
    ]
    trace = [
        _trace(f"compare_law_{year}", fields if version == L13 else fields + court_fields, (ref,), text)
        for year, (version, text, ref) in zip((2013, 2024), sides)
    ]
    return _answer(conclusion, conclusion, trace, comparison_by_version=by_version)


def _annual_crop_limit(facts):
    if facts.get("grantee_type") not in (None, "individual"):
        return _outside_scope("Hạn mức này chỉ xét cá nhân được giao đất.")
    province = facts.get("province")
    region = facts.get("region")
    if province is not None and not isinstance(province, str):
        return _invalid("facts.province phải là chuỗi hoặc null.")
    if region is not None and region not in ("southeast", "mekong_delta", "other"):
        return _invalid("facts.region phải là southeast, mekong_delta, other hoặc null.")
    known_region = PROVINCE_REGIONS.get(province.strip().casefold()) if province else None
    if region is not None and known_region is not None and region != known_region:
        return _invalid("facts.region mâu thuẫn với facts.province.")
    region = region or known_region
    farm_field = (
        "directly_produces_agriculture" if facts.get("directly_produces_agriculture") is not None
        else "directly_farmed"
    )
    land_type = facts.get("land_type")
    if land_type not in ANNUAL_CROPS or facts.get(farm_field) is not True:
        return _outside_scope("Nhánh hạn mức xét cá nhân trực tiếp sản xuất với đất trồng cây hằng năm.")
    if region is None:
        return _outside_scope("Chưa có nhóm địa bàn để áp dụng khoản 1 Điều 176 cho tỉnh được hỏi.")
    limit, limit_ref = regional_limit(region)
    three_hectares = limit == 3
    hectares = f"{limit:02}"
    group = "Đông Nam Bộ hoặc đồng bằng sông Cửu Long" if three_hectares else "nhóm tỉnh, thành phố khác"
    refs = [limit_ref]
    if land_type in ANNUAL_SUBTYPES:
        refs.append("L24-D9-K2-a")
    fields = [field for field in ("province", "region") if facts.get(field) is not None]
    if facts.get("grantee_type") is not None:
        fields.append("grantee_type")
    fields.extend(("land_type", farm_field))
    reason = f"Áp dụng trần hạn mức cho cá nhân trực tiếp sản xuất tại {group}."
    conclusion = f"Không quá {hectares} ha cho mỗi loại đất."
    if land_type == "other_annual_crop":
        area = {"southeast": "Đông Nam Bộ", "mekong_delta": "đồng bằng sông Cửu Long",
                "other": "nhóm tỉnh, thành phố khác"}[region]
        reason = (
            "Đất trồng cây hằng năm khác thuộc nhóm đất trồng cây hằng năm theo điểm a "
            f"khoản 2 Điều 9. Áp dụng hạn mức chung tại {area} theo khoản 1 Điều 176."
        )
        conclusion = (
            f"Tại {area}, hạn mức giao đất trồng cây hằng năm khác cho cá nhân trực tiếp "
            f"sản xuất nông nghiệp là không quá {hectares} ha cho mỗi loại đất."
        )
    trace = _trace("select_annual_crop_limit", fields, refs, reason)
    return _answer(conclusion, reason, [trace])


def _area_text(f):
    area = f.get("area_m2")
    if area is None:
        return ""
    # Giữ phần thập phân do bên gọi cung cấp, dùng quy ước số Việt Nam.
    return number_text(area) + " m² "


def _individual_limit(f):
    forest = f["land_type"] == "protection_forest"
    ref = "L24-D176-K3-a" if forest else "L24-D176-K2"
    fields = ("land_type", "allocation_scope", "grantee_type", "individual_grantee_eligibility_assumed")
    assumed = f.get("individual_grantee_eligibility_assumed")
    grantee = f.get("grantee_type")
    if grantee is None and assumed is None:
        return _decision(f, "check_grantee", ref, fields,
                         "Đối tượng được giao đất trong câu hỏi là cá nhân hay chủ thể khác?",
                         "Cần xác định chủ thể được giao đất.", missing="grantee_type")
    if grantee not in (None, "individual") and assumed is True:
        return _invalid("Chủ thể được giao đất mâu thuẫn với giả thiết cá nhân đủ điều kiện.")
    if grantee not in (None, "individual") or assumed is False:
        return _outside_scope("Hạn mức này xét cá nhân thuộc đối tượng được giao đất.")
    if forest:
        return _decision(f, "determine_forest_limit", ref, fields,
                         "Hạn mức giao đất rừng phòng hộ cho mỗi cá nhân đủ điều kiện là không quá 30 ha.",
                         "Xét cá nhân được giao đất rừng phòng hộ theo điểm a khoản 3 Điều 176.")
    groups = {"plain": ("đồng bằng", 10), "midland": ("trung du", 30), "mountainous": ("miền núi", 30)}
    group = f.get("locality_group")
    fields += ("locality_group",)
    if group is None:
        return _decision(f, "check_locality_group", ref, fields,
                         "Địa bàn giao đất thuộc đồng bằng, trung du hay miền núi?",
                         "Hạn mức đất trồng cây lâu năm phụ thuộc nhóm địa bàn.", missing="locality_group")
    if group not in groups:
        return _invalid("facts.locality_group nhận plain, midland, mountainous hoặc null.")
    label, maximum = groups[group]
    return _decision(f, "determine_perennial_limit", ref, fields,
                     f"Hạn mức chung khi giao đất trồng cây lâu năm cho cá nhân tại địa bàn "
                     f"{label} là không quá {maximum} ha.",
                     "Dùng nhóm địa bàn theo giả thiết của câu hỏi, không suy từ tỉnh hoặc diện tích hồ sơ.")


def _limit_inclusion(f):
    ref = "L24-D176-K7"
    fields = ("allocation_scope", "tenure_type", "lessee_type", "land_type", "area_m2",
              "original_payment", "permitted_payment")
    if f.get("tenure_type") is None:
        return _decision(f, "check_tenure", ref, fields,
                         "Lô đất được Nhà nước giao, cho thuê hay có nguồn gốc khác?",
                         "Hình thức sử dụng quyết định việc tính diện tích.", missing="tenure_type")
    if f["tenure_type"] != "state_lease":
        return _outside_scope("Quy tắc loại trừ này xét diện tích được Nhà nước cho thuê.")
    for key, question in (("lessee_type", "Người thuê đất là cá nhân hay tổ chức?"),
                          ("land_type", "Lô đất thuê thuộc loại đất nào?")):
        if f.get(key) is None:
            return _decision(f, "check_agricultural_lease", ref, fields, question,
                             "Phải xác định đất nông nghiệp do cá nhân thuê.", missing=key)
    if f["lessee_type"] != "individual" or f["land_type"] not in (
        *ANNUAL_CROPS, "perennial_crop", "aquaculture", "protection_forest", "agricultural",
    ):
        return _outside_scope("Chưa xác lập trường hợp cá nhân thuê đất nông nghiệp.")
    text = (f"Không tính {_area_text(f)}đất nông nghiệp được Nhà nước cho thuê vào hạn mức "
            "giao đất nông nghiệp của cá nhân theo khoản 7 Điều 176.")
    if f.get("original_payment") == "annual" and f.get("permitted_payment") == "one_time":
        text += (" Việc chuyển từ trả tiền hằng năm sang trả một lần chỉ thay đổi cách trả tiền thuê. "
                 "Lô đất vẫn là đất được Nhà nước cho thuê.")
    return _decision(f, "exclude_state_lease", ref, fields, text,
                     "Căn cứ vào quan hệ thuê đất. Chưa cần xác định việc thanh toán thực tế.")


def _amendment_guard(versions, amendments, ref, decision, *, basis="xử lý"):
    for amendment in amendments:
        if amendment.get("target_version_id") != ND123:
            continue
        target = amendment.get("target_provision") or {}
        article, clause = ref.split("-D")[1].split("-K")
        same_provision = (target.get("article") == int(article)
                          and target.get("clause") in (None, int(clause)))
        if target.get("clause_id") != ref and not same_provision:
            continue
        try:
            effective = iso_date(amendment.get("effective_from"))
        except ValueError as exc:
            raise DataReadError(f"{VERSIONS_FILE}: mốc sửa đổi {ref} chưa hợp lệ.") from exc
        if effective != version_start(versions, amendment.get("amending_version_id")):
            raise DataReadError(f"{VERSIONS_FILE}: mốc sửa đổi {ref} lệch phiên bản.")
        if decision >= effective:
            return _outside_scope(f"Cần căn cứ sửa đổi và chuyển tiếp cho mốc {basis} từ {effective}.")
    return None


def _split_area(f, when):
    refs = ("L24-D220-K2-a", "L24-D220-K4")
    fields = ("scope", "as_of", "land_type", "parcel_area_m2", "planned_split_area_m2",
              "remaining_area_m2", "remaining_land_use_unchanged", "ordinary_minimum_area_rule_assumed",
              "land_location")
    if f.get("scope") not in (None, "minimum_area_of_remainder"):
        return _outside_scope("Chỉ xét diện tích tối thiểu của phần còn lại.")
    total, split, remain = (Decimal(str(f[k])) if f.get(k) is not None else None
                            for k in ("parcel_area_m2", "planned_split_area_m2", "remaining_area_m2"))
    if total is not None and split is not None:
        if split >= total or (remain is not None and total - split != remain):
            return _invalid("Diện tích còn lại phải dương và bằng diện tích thửa trừ phần tách.")
        remain = total - split
    if total is not None and remain is not None and remain >= total:
        return _invalid("Diện tích còn lại phải nhỏ hơn diện tích ban đầu.")
    if f.get("remaining_land_use_unchanged") is False or f.get("ordinary_minimum_area_rule_assumed") is False:
        return _outside_scope("Cần kiểm riêng việc đổi mục đích hoặc ngoại lệ tách, hợp thửa.")
    reason = ("Diện tích tối thiểu phụ thuộc loại đất và quy định của UBND cấp tỉnh "
              f"tại ngày {when:%d/%m/%Y}.")
    questions = {
        "ordinary_minimum_area_rule_assumed": "Có áp dụng điều kiện diện tích tối thiểu thông thường không?",
        "remaining_land_use_unchanged": "Phần còn lại có giữ nguyên mục đích sử dụng không?",
        "land_type": "Phần còn lại đang sử dụng vào loại đất nào?",
        "remaining_area_m2": "Diện tích còn lại sau khi tách là bao nhiêu m²?",
        "land_location": "Thửa đất nằm tại xã hoặc phường nào, thuộc tỉnh hoặc thành phố nào?",
    }
    if remain is not None:
        reason += f" Phần còn lại là {number_text(remain)} m²."
        del questions["remaining_area_m2"]
    for field, question in questions.items():
        if f.get(field) is None:
            return _decision(f, "minimum_remainder", refs, fields, question, reason, missing=field)
    return _outside_scope(reason + " Kho chưa có quyết định địa phương để đối chiếu ngưỡng.")


def _annual_plan(f, when):
    year = f.get("plan_year")
    if year is not None and (type(year) is not int or year != when.year):
        return _invalid("Năm kế hoạch cần khớp năm xét trong nhánh kế hoạch hằng năm.")
    key = "planned_building_area_subject_to_annual_recovery_or_conversion"
    area = f.get("planned_building_area_m2")
    footprint = f"{number_text(area)} m² dự kiến xây" if area is not None else "phần đất dự kiến xây"
    fields = ("as_of", "plan_year", "planned_building_area_m2", key)
    reason = ("Phải đối chiếu chính phần dự kiến xây với kế hoạch đang áp dụng và các điều chỉnh "
              "có hiệu lực. Quy hoạch hoặc khoảng cách tới đường không xác định được điều này.")
    if f.get(key) is None:
        question = (f"Tại ngày {when:%d/%m/%Y}, trong phạm vi {footprint} có diện tích nào được xác định "
                    f"phải thu hồi hoặc chuyển mục đích theo kế hoạch sử dụng đất năm {when.year} đang "
                    "áp dụng, kể cả các điều chỉnh có hiệu lực, hay không?")
        return _decision(f, "annual_plan", "L24-D76-K6", fields, question, reason, missing=key)
    if f[key]:
        text = ("Riêng phần thuộc diện thu hồi hoặc chuyển mục đích theo kế hoạch bị hạn chế xây mới "
                "theo khoản 6 Điều 76, có quy định về giấy phép xây dựng có thời hạn. Cần kiểm khoản 7 "
                "về 02 năm liên tục chưa có quyết định thu hồi hoặc chưa được phép chuyển mục đích. "
                "Nếu thuộc trường hợp đó mà không điều chỉnh, hủy bỏ hoặc không công bố công khai "
                "việc điều chỉnh, hủy bỏ thì không bị hạn chế quyền theo kế hoạch này.")
    else:
        text = ("Không phát sinh hạn chế theo riêng nhánh kế hoạch hằng năm này. "
                "Chưa kết luận quyền xây dựng hoặc các căn cứ hạn chế khác.")
    return _decision(f, "annual_plan", "L24-D76-K6", fields, text, reason)


def _terrain(f, versions, amendments, as_of):
    route = "sanction.terrain_deformation"
    ref = "ND123_2024-D14-K2"
    dates = ("conduct_on", "violation_month", "detection_on", "sanction_decision_on", "as_of")
    conditions = {
        "terrain_deformed": (True, "Địa hình thửa đất có bị biến dạng không?"),
        "surface_slope_changed": (True, "Độ dốc bề mặt đất có bị thay đổi không?"),
        "permitted_use_capacity_reduced": (True, "Khả năng sử dụng theo mục đích đã xác định có bị giảm hoặc mất không?"),
        "lawful_land_improvement_exception": (False, "Có thuộc ngoại lệ cải tạo đất hợp pháp không?"),
    }
    if as_of is None and all(f.get(k) is None for k in (*dates, *conditions)):
        result = pending_rule(route)
        result["reason"] = "Chỉ biết phương thức san gạt, chưa xác định hành vi cụ thể và thời điểm xử lý."
        return result
    if f.get("sanction_scope") not in (None, "classification"):
        return _outside_scope("Chỉ phân loại hành vi, chưa tính tiền phạt.")
    instant = f.get("sanction_decision_on") or as_of
    detected = f.get("detection_on")
    day = f.get("conduct_on")
    month = f.get("violation_month")
    if not (detected or day or month):
        return _clarify("detection_on", "Cần thời điểm hành vi hoặc phát hiện để kiểm hiệu lực.",
                        "Hành vi xảy ra vào tháng nào hoặc được phát hiện ngày nào?")
    if instant is None:
        return _clarify("sanction_decision_on", "Cần mốc xét quy định xử phạt.",
                        "Ngày quyết định xử phạt hoặc ngày cần đối chiếu quy định là ngày nào?")
    decision = iso_date(instant)
    if detected and detected > instant:
        return _invalid("Ngày phát hiện sau mốc xét xử phạt.")
    # Các ngày đã chuẩn hóa ISO. Chỉ đối chiếu tháng với tháng, không đặt ngày giả.
    if day and month and day[:7] != month:
        return _invalid("Ngày hành vi không thuộc tháng đã nêu.")
    if (day and day > (detected or instant)) or (month and month > (detected or instant)[:7]):
        return _invalid("Hành vi xảy ra sau mốc phát hiện hoặc mốc xét.")
    start = max(checked_start(versions, ND123), checked_start(versions, L24))
    if month and not day:
        if month == start.isoformat()[:7] and start.day > 1:
            return _clarify("conduct_on", "Tháng xảy ra hành vi bao gồm mốc đổi quy định.",
                            f"Hành vi xảy ra ngày nào trong tháng {month}?")
        earlier = month < start.isoformat()[:7]
    else:
        earlier = iso_date(day or detected) < start
    if earlier:
        return _outside_scope("Cần kiểm căn cứ giai đoạn trước hoặc quy định chuyển tiếp về xử phạt.")
    blocked = _amendment_guard(versions, amendments, ref, decision)
    if blocked:
        return blocked
    fields = ("conduct", *dates, *conditions)
    reason = (f"Đối chiếu thay đổi độ dốc, ảnh hưởng khả năng sử dụng theo mục đích và ngoại lệ "
              f"cải tạo đất tại mốc đối chiếu {decision:%d/%m/%Y}.")
    if any(f.get(key) is not None and f[key] != wanted for key, (wanted, _) in conditions.items()):
        return _outside_scope("Không đủ điều kiện của nhánh thay đổi độ dốc này. Chưa loại trừ hành vi khác.")
    for key, (_, question) in conditions.items():
        if f.get(key) is None:
            return _decision(f, "terrain_deformation", ref, fields, question, reason, missing=key)
    text = ("Hành vi thuộc nhóm hủy hoại đất do làm biến dạng địa hình theo khoản 2 Điều 14 "
            "Nghị định 123/2024/NĐ-CP tại mốc được hỏi. Không xác định mức tiền phạt.")
    reason = (f"Tại mốc đối chiếu {decision:%d/%m/%Y}, việc san gạt làm thay đổi độ dốc, "
              "gây biến dạng địa hình và giảm khả năng sử dụng đất theo mục đích đã xác định. "
              "Theo giả thiết, không thuộc ngoại lệ cải tạo đất hợp pháp.")
    return _decision(f, "terrain_deformation", ref, fields, text, reason)


def _registration_dates(facts, start_field, legal_as_of):
    """Kiểm các mốc đã khai trước khi hỏi bổ sung, kể cả khi thiếu mốc ở giữa."""
    inner = facts.get("as_of")
    if legal_as_of is not None and inner is not None and legal_as_of != inner:
        raise ValueError("legal_as_of mâu thuẫn với facts.as_of.")
    dates = {}
    for key in (start_field, "unregistered_through_on", "sanction_decision_on", "as_of"):
        value = legal_as_of if key == "as_of" and legal_as_of is not None else facts.get(key)
        if value is not None:
            try:
                dates[key] = iso_date(value)
            except ValueError as exc:
                label = "legal_as_of" if key == "as_of" and legal_as_of is not None else f"facts.{key}"
                raise ValueError(f"{label} phải là ngày hợp lệ dạng YYYY-MM-DD.") from exc

    event = dates.get(start_field)
    observed = dates.get("unregistered_through_on")
    decision = dates.get("sanction_decision_on")
    at = dates.get("as_of")
    if event and any(day < event for day in (observed, decision, at) if day):
        raise ValueError("Mốc quan sát, xét luật hoặc xử lý không được trước ngày phát sinh biến động.")
    if observed and decision and decision < observed:
        raise ValueError("Ngày quyết định phải từ mốc xác nhận chưa đăng ký trở đi.")
    return event, observed, decision, at


def _sanction(facts, versions, amendments, legal_as_of):
    transaction = facts.get("transaction")
    if transaction not in ("gift", "transfer") or facts.get("has_certificate") is False:
        return _outside_scope(
            "Nhánh xử phạt S04 hiện bao phủ việc không đăng ký biến động sau tặng cho hoặc "
            "chuyển nhượng đối với trường hợp đã có Giấy chứng nhận."
        )
    if facts.get("conduct") not in (None, "failure_to_register_variation"):
        return _outside_scope("Không dùng thời hạn đăng ký biến động để phân loại hành vi khác.")
    scope = facts.get("sanction_scope")
    if scope not in (None, "classification", "historical_enforcement"):
        return _outside_scope("Chỉ hỗ trợ phân loại hành vi và đối chiếu điều khoản của quyết định.")
    start_field = "gift_on" if transaction == "gift" else "transfer_on"
    try:
        event, observed, decision, at = _registration_dates(facts, start_field, legal_as_of)
    except ValueError as exc:
        return _invalid(str(exc))

    classify = scope == "classification"
    if not classify and at and decision and at != decision:
        return _invalid("Mốc xét hồ sơ lịch sử khác ngày quyết định. Cần tách hai yêu cầu.")

    event_name = "nhận tặng cho" if transaction == "gift" else "nhận chuyển nhượng"
    questions = {}
    if facts.get("has_certificate") is None:
        questions["has_certificate"] = "Đã có Giấy chứng nhận chưa?"
    if not event:
        questions[start_field] = f"Bạn {event_name} ngày nào?"
    if classify and at and at != observed:
        questions["unregistered_through_on"] = f"Đến hết ngày {at:%d/%m/%Y}, bạn đã đăng ký biến động chưa?"
    elif not observed:
        questions["unregistered_through_on"] = "Đến hết ngày nào bạn vẫn chưa đăng ký biến động?"
    if scope is None and not decision:
        questions["sanction_scope"] = (
            "Bạn muốn xác định điều khoản tại mốc quan sát hay đối chiếu quyết định đã ban hành?"
        )
    elif not classify and not decision:
        questions["sanction_decision_on"] = "Quyết định xử phạt được ban hành vào ngày nào?"
    if questions:
        return {
            "state": "need_clarification",
            "reason": "Cần làm rõ phạm vi hoặc dữ kiện để đối chiếu điều khoản xử phạt.",
            "missing_facts": list(questions),
            "clarifying_question": " ".join(questions.values()),
        }

    # Chỉ dùng ngày quan sát khi mục đích phân loại đã rõ. Không tạo ngày quyết định.
    selected = (at or observed) if classify else decision
    tracked_days = (observed - event).days
    if tracked_days <= 30:
        return _outside_scope("Dữ kiện chưa xác lập việc không đăng ký sau thời hạn 30 ngày.")

    legal_start = version_start(versions, L24)
    penalty_start = version_start(versions, ND123)
    if event < legal_start or observed < penalty_start or selected < penalty_start:
        return _outside_scope("Các mốc vụ việc cần căn cứ của giai đoạn trước bộ quy định đã nạp.")

    basis = "quan sát" if classify else "xử lý"
    blocked = _amendment_guard(versions, amendments, PENALTY, selected, basis=basis)
    if blocked:
        return blocked

    obligation = (
        f"Việc {event_name} quyền sử dụng đất hoặc tài sản gắn liền với đất "
        "đã có Giấy chứng nhận thuộc diện đăng ký biến động."
    )
    time_reason = (
        f"Từ {event} đến {observed} đã {tracked_days} ngày và hồ sơ vẫn chưa đăng ký, "
        "quá thời hạn 30 ngày của khoản 3 Điều 133."
    )
    penalty_reason = (
        f"Tại mốc {basis} {selected}, đối chiếu khoản 2 Điều 16 Nghị định 123/2024/NĐ-CP "
        f"bản gốc có hiệu lực từ {penalty_start}."
    )
    deadline_fields = (start_field, "unregistered_through_on")
    fields = list(deadline_fields)
    if scope:
        fields.append("sanction_scope")
    if facts.get("as_of") is not None:
        fields.append("as_of")
    if not classify:
        fields.append("sanction_decision_on")
    step = "select_sanction_at_observation" if classify else "select_sanction_at_decision"
    trace = [
        _trace("check_registration_obligation", ("transaction", "has_certificate"), (VARIATION,), obligation),
        _trace("check_registration_deadline", deadline_fields, (VARIATION_TERM,), time_reason),
        _trace(step, fields, (PENALTY, "ND123_2024-D34-K1"), penalty_reason),
    ]
    conclusion = "Hành vi thuộc khoản 2 Điều 16 Nghị định 123/2024/NĐ-CP tại mốc xử lý vụ việc."
    if classify or transaction == "transfer":
        conclusion = (
            f"Đến {observed:%d/%m/%Y}, sau {tracked_days} ngày, việc chưa đăng ký biến động "
            f"sau khi {event_name} thuộc khoản 2 Điều 16 Nghị định 123/2024/NĐ-CP bản gốc."
        )
        if not classify:
            conclusion += f" Ngày xử phạt là {decision:%d/%m/%Y}."
    return _answer(conclusion, f"{obligation} {time_reason} {penalty_reason}", trace)


EFFECTIVE_DATE_HANDLERS = {
    "certificate.document_in_previous_holder_name": _previous_holder,
    "certificate.existing_certificate_validity": _existing_certificate,
}


LAND_HANDLERS = {
    "registration.managed_land": _managed_land,
    "certificate.spouse_names": _spouse_names,
    "certificate.financial_condition": _financial_condition,
    "certificate.court_settlement_decision": _court_document,
    "certificate.house_liquidation_document": _liquidation_document,
    "limit.perennial": _individual_limit,
    "limit.protection_forest": _individual_limit,
    "limit.inclusion": _limit_inclusion,
    "registration": _registration,
    "certificate": _certificate,
    "certificate.exchange_document_conditions": _exchange_document_conditions,
    "certificate.stable_use_period": _certificate,
    "compare": _comparison,
    "compare.gift_registration": _comparison,
    "compare.inheritance_deadline": _comparison,
    "limit": _annual_crop_limit,
    "limit.annual_crops": _annual_crop_limit,
}
LAND_INTENTS = (*SINGLE_LAW_INTENTS, "compare", "sanction", *DATED_INTENTS)


def _single_law_scope(payload, versions):
    version_id = payload.get("legal_version_id")
    as_of = payload.get("legal_as_of")
    if version_id is not None:
        if not isinstance(version_id, str) or not version_id.strip():
            return _invalid("legal_version_id phải là chuỗi ID phiên bản hoặc null.")
        if version_id not in versions:
            return _invalid(f"legal_version_id {version_id!r} không có trong {VERSIONS_FILE}.")
    if as_of is not None:
        try:
            as_of = iso_date(as_of)
        except ValueError:
            return _invalid("legal_as_of phải là ngày ISO YYYY-MM-DD hoặc null.")
    if version_id is None and as_of is None:
        return _clarify(
            "legal_version_id",
            "Cần xác định phạm vi luật được hỏi.",
            "Bạn muốn hỏi theo phiên bản Luật Đất đai nào hoặc tại ngày áp dụng pháp luật nào?",
        )
    if version_id is not None and version_id not in (L13, L24):
        return _outside_scope(f"Phiên bản {version_id} nằm ngoài hai Luật Đất đai của nhánh này.")

    if as_of is not None:
        at_date = general_land_law_at(versions, as_of)
        if version_id is not None and version_id != at_date:
            return _invalid(f"legal_version_id {version_id} mâu thuẫn với legal_as_of {as_of}.")
        version_id = at_date
    if version_id != L24:
        detail = f" cho phiên bản {version_id}" if version_id else f" tại mốc {as_of}"
        return _outside_scope(
            f"Nhánh {payload['intent']} hiện có căn cứ cho Luật Đất đai 2024. Chưa có căn cứ{detail}."
        )
    return None


def resolve_land_case(root, payload, *, route=None):
    if route is None:
        try:
            payload, route = prepare_land_case(payload)
        except ValueError as exc:
            return _invalid(str(exc))
    intent, facts = payload["intent"], payload["facts"]
    versions, amendments = load_versions(root)
    if intent in DATED_INTENTS and payload.get("legal_as_of") is None:
        return _clarify("legal_as_of", "Cần xác định mốc xét.",
                        "Bạn cần đối chiếu quy định tại ngày nào?")
    if intent in SINGLE_LAW_INTENTS or intent in DATED_INTENTS:
        unresolved = _single_law_scope(payload, versions)
        if unresolved is not None:
            return unresolved

    if route in comparison_rules.HANDLERS or route == "compare.rice_transfer":
        return comparison_rules.resolve_comparison(root, versions, route, facts)
    support = []
    if route == "parcel_split_area":
        when = iso_date(payload["legal_as_of"])
        decision = _split_area(facts, when)
        if when >= checked_start(versions, NQ254):
            support.append("NQ254_2025-D11-K3")
    elif route == "annual_land_use_plan":
        when = iso_date(payload["legal_as_of"])
        decision = _annual_plan(facts, when)
        support.extend(("L24-D76-K4", "L24-D76-K7"))
        if when >= checked_start(versions, ND151):
            support.append("ND151_2025-D22-K2")
    elif route == "sanction.terrain_deformation":
        decision = _terrain(facts, versions, amendments, payload.get("legal_as_of"))
        support.extend(("L24-D3-K27", "ND123_2024-D34-K1"))
    elif route == "sanction":
        decision = _sanction(facts, versions, amendments, payload.get("legal_as_of"))
    elif route in _VARIATIONS:
        decision = _variation(facts, route)
    elif route in EFFECTIVE_DATE_HANDLERS:
        decision = EFFECTIVE_DATE_HANDLERS[route](facts, version_start(versions, L24))
    elif route in LAND_HANDLERS:
        decision = LAND_HANDLERS[route](facts)
    else:
        return pending_rule(route)
    law = L24 if intent in SINGLE_LAW_INTENTS or intent in DATED_INTENTS else None
    return checked(root, versions, decision, support=support, required_version=law)
