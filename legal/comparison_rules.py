"""So sánh quy tắc theo hai luật, không kết luận hiệu lực giao dịch cụ thể."""

from decimal import Decimal
from unicodedata import normalize

from .decisions import _answer, _clarify, _invalid, _outside_scope, _trace, checked, number_text
from .versioning import L13, L24


PROVINCE_REGIONS = {
    "cà mau": "mekong_delta", "nghệ an": "other",
    "hồ chí minh": "southeast", "hcm": "southeast", "tphcm": "southeast",
}


def regional_limit(region):
    if region in ("southeast", "mekong_delta"):
        return 3, "L24-D176-K1-a"
    if region == "other":
        return 2, "L24-D176-K1-b"
    raise ValueError("Chưa xác định nhóm địa bàn.")


def _pair(f, fields, refs13, refs24, old, new, explanation, *, request=False, old_fields=None):
    sides, trace = [], []
    used = [key for key in fields if key in f]
    if request:
        trace.append(_trace("R09", ("role_for_parcel", "asset_ref", "request_asset_registration"),
                            (), "Chủ sở hữu yêu cầu đăng ký tài sản này (asset_registration_requested = true)."))
    for year, version, refs, text in ((2013, L13, refs13, old), (2024, L24, refs24, new)):
        sides.append({"version_id": version, "conclusion": text, "evidence_ids": list(refs)})
        keys = old_fields if version == L13 and old_fields is not None else used
        trace.append(_trace(f"compare_law_{year}", keys, refs, text))
    conclusion = f"Theo Luật 2013, {old} Theo Luật 2024, {new}"
    if old == new:
        conclusion = f"Theo cả hai luật, {old}"
    return _answer(conclusion, explanation, trace, comparison_by_version=sides)


def _contribution(f):
    if f.get("comparison_scope") not in (None, "original_contribution"):
        return _outside_scope("Chỉ so sánh việc góp vốn ban đầu, chưa xét hủy hoặc sửa giao dịch.")
    if f.get("has_certificate") is None:
        return _clarify("has_certificate", "Cần kiểm điều kiện đăng ký biến động.",
                        "Trước khi góp vốn, thửa đất đã có Giấy chứng nhận chưa?")
    if not f["has_certificate"]:
        return _outside_scope("Chưa đủ cặp căn cứ cho trường hợp chưa có Giấy chứng nhận.")
    return _pair(
        f, ("transaction", "has_certificate", "comparison_scope"),
        ("L13-D95-K4-a", "L13-D95-K6"), ("L24-D133-K1-a", "L24-D133-K3"),
        "thời hạn đăng ký biến động do góp vốn ban đầu không quá 30 ngày kể từ ngày có biến động.",
        "thời hạn đăng ký biến động do góp vốn ban đầu là 30 ngày kể từ ngày có biến động.",
        "Không tự lấy ngày công chứng, cập nhật đăng ký hoặc hủy hợp đồng làm ngày có biến động.",
    )


def _asset(f):
    if f.get("asset_type") is None:
        return _clarify("asset_type", "Cần phân biệt đất với tài sản.", "Tài sản cần đăng ký là gì?")
    if f["asset_type"] != "house" or f.get("house_built") is False:
        return _outside_scope("Nhánh này chỉ so sánh đăng ký quyền sở hữu nhà ở đã có.")
    # TH2 R09 chỉ xác nhận yêu cầu cụ thể. CP01 đối chiếu nghĩa vụ cho từng đối tượng.
    request = (f.get("role_for_parcel") == "asset_owner" and bool(f.get("asset_ref"))
               and f.get("request_asset_registration") is True)
    text = ("đăng ký quyền sở hữu nhà ở thực hiện theo yêu cầu của chủ sở hữu. "
            "Đổi Giấy chứng nhận về đất không làm phát sinh nghĩa vụ đăng ký quyền sở hữu nhà.")
    return _pair(f, ("asset_type", "house_built", "planned_land_certificate_exchange"),
                 ("L13-D95-K1",), ("L24-D131-K2",), text, text,
                 "Theo CP01, cả hai luật phân biệt đăng ký đất đai bắt buộc với đăng ký tài sản theo yêu cầu.",
                 request=request)


def _measured(f):
    if f.get("request_type") not in (None, "certificate_exchange"):
        return _outside_scope("Chỉ so sánh diện tích khi cấp đổi Giấy chứng nhận.")
    questions = {
        "has_certificate": "Thửa đất đã có Giấy chứng nhận chưa?",
        "recorded_area_m2": "Giấy chứng nhận ghi diện tích bao nhiêu m²?",
        "measured_area_m2": "Diện tích đo thực tế là bao nhiêu m²?",
        "boundaries_unchanged": "Ranh giới có giữ nguyên so với khi cấp giấy không?",
        "adjacent_boundary_dispute": "Có tranh chấp với người sử dụng đất liền kề không?",
    }
    if (f.get("has_certificate") is False or f.get("boundaries_unchanged") is False
            or f.get("adjacent_boundary_dispute") is True):
        return _outside_scope("Không áp dụng nhánh cấp đổi có ranh giới giữ nguyên và không tranh chấp.")
    for key, question in questions.items():
        if f.get(key) is None:
            return _clarify(key, "Cần kiểm điều kiện xử lý chênh lệch diện tích.", question)
    area = number_text(f["measured_area_m2"])
    if f["recorded_area_m2"] == f["measured_area_m2"]:
        text = f"không có chênh lệch cần xử lý, cả hai số liệu đều là {area} m²."
    else:
        text = (f"diện tích ghi khi cấp đổi theo số đo thực tế là {area} m² vì ranh giới "
                "không thay đổi và không có tranh chấp với người sử dụng đất liền kề.")
    return _pair(f, ("request_type", *questions), ("L13-D98-K5",), ("L24-D135-K6",),
                 text, text, "So sánh số đo thực tế với diện tích đã ghi, không tự lấy số nhỏ hơn.")


def _duration(f):
    conditions = {
        "legal_stable_long_term_status_assumed": "Thửa đất có chế độ sử dụng ổn định lâu dài hợp pháp không?",
        "lawful_transfer_assumed": "Việc chuyển nhượng có hợp pháp không?",
        "land_use_purpose_unchanged_assumed": "Bên nhận có giữ nguyên mục đích sử dụng đất không?",
    }
    if any(f.get(key) is False for key in conditions):
        return _outside_scope("Không đủ điều kiện áp dụng nhánh tiếp tục sử dụng ổn định lâu dài.")
    for key, question in conditions.items():
        if f.get(key) is None:
            return _clarify(key, "Không tự suy chế độ sử dụng từ loại đất.", question)
    text = ("bên nhận chuyển nhượng hợp pháp tiếp tục sử dụng đất ổn định lâu dài khi đất đã "
            "có chế độ này hợp pháp và mục đích sử dụng được giữ nguyên.")
    return _pair(f, ("transaction", *conditions), ("L13-D128-K2",), ("L24-D174-K2",),
                 text, text, "Đối chiếu thời hạn sau chuyển quyền trên các giả thiết đã xác nhận.")


def _province_region(value):
    if not value:
        return None
    name = normalize("NFC", value.split(",")[-1]).casefold().replace(".", " ")
    name = " ".join(name.split())
    for prefix in ("tỉnh ", "thành phố ", "tp "):
        if name.startswith(prefix):
            name = name[len(prefix):]
            break
    return PROVINCE_REGIONS.get(name)


def _rice(f, support):
    fields = ("transaction", "land_type", "recipient_type", "recipient_directly_produces_agriculture")
    questions = ("Có phải giao dịch nhận chuyển nhượng không?", "Đất nhận chuyển nhượng là loại gì?",
                 "Bên nhận là cá nhân hay tổ chức?", "Bên nhận có trực tiếp sản xuất nông nghiệp không?")
    for key, question in zip(fields, questions):
        if f.get(key) is None:
            return _clarify(key, "Cần xác định đúng giao dịch và người nhận.", question)
    if (f["transaction"] != "transfer" or f["land_type"] not in ("rice", "specialized_rice")
            or f["recipient_type"] != "individual"):
        return _outside_scope("Chỉ xét cá nhân nhận chuyển nhượng đất trồng lúa.")
    refs = (("L13-D191-K3",), ("L24-D45-K7",))
    reason = "Chỉ so sánh điều kiện người nhận và diện tích, không kết luận hiệu lực giao dịch."
    if f["recipient_directly_produces_agriculture"]:
        text = "điều kiện riêng với cá nhân không trực tiếp sản xuất nông nghiệp không áp dụng."
        return _pair(f, fields, *refs, text, text, reason)
    region = f.get("region")
    if region not in (None, "southeast", "mekong_delta", "other"):
        return _invalid("Nhóm địa bàn không hợp lệ.")
    for key in ("locality", "province"):
        known = _province_region(f.get(key))
        if known and region and known != region:
            return _invalid("Nhóm địa bàn mâu thuẫn với địa phương.")
        region = region or known
    if not region:
        return _clarify("region", "Hạn mức phụ thuộc địa bàn.", "Đất thuộc vùng nào theo Điều 176?")
    if f.get("area_m2") is None:
        return _clarify("area_m2", "Thiếu diện tích.", "Diện tích nhận chuyển nhượng là bao nhiêu m²?")
    only = f.get("no_other_rice_land_to_aggregate_assumed")
    extra = f.get("other_rice_area_m2")
    if extra is not None and only is not None and (extra == 0) != only:
        return _invalid("Diện tích đất lúa khác mâu thuẫn với giả thiết cộng gộp.")
    if only is not True and extra is None:
        return _clarify("other_rice_area_m2", "Chưa đủ căn cứ tính tổng diện tích.",
                        "Có bao nhiêu m² đất lúa khác cần cộng thêm tại địa bàn xét hạn mức (0 nếu không có)?")
    total = Decimal(str(f["area_m2"])) + Decimal(str(extra or 0))
    limit, ref = regional_limit(region)
    support.extend(("L24-D9-K2-a", ref))
    threshold = limit * 10000
    relation = "vượt" if total > threshold else "bằng" if total == threshold else "dưới"
    duty = "phải" if relation == "vượt" else "chưa phải"
    recipient_fields = fields
    fields += ("locality", "province", "region", "area_m2", "other_rice_area_m2",
               "no_other_rice_land_to_aggregate_assumed")
    return _pair(
        f, fields, *refs,
        "cá nhân không trực tiếp sản xuất nông nghiệp bị cấm nhận chuyển nhượng đất trồng lúa.",
        "riêng việc không trực tiếp sản xuất nông nghiệp không làm cá nhân bị cấm nhận chuyển nhượng. "
        f"Tổng diện tích {number_text(total / 10000)} ha {relation} hạn mức {limit:02} ha tại địa bàn, "
        f"nên {duty} thành lập tổ chức kinh tế và có phương án sử dụng đất trồng lúa được phê duyệt "
        "theo khoản 7 Điều 45.", reason, old_fields=recipient_fields,
    )


HANDLERS = {
    "compare.contribution_deadline": _contribution,
    "compare.asset_registration": _asset,
    "compare.measured_area": _measured,
    "compare.transfer_duration": _duration,
}


def resolve_comparison(root, versions, route, facts):
    support = []
    if route == "compare.rice_transfer":
        result = _rice(facts, support)
    else:
        if route == "compare.asset_registration":
            support.append("L24-D131-K1")
        result = HANDLERS[route](facts)
    return checked(root, versions, result, support=support)
