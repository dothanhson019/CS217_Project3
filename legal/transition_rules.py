"""Giấy đã ký chưa trao. Không dùng quy tắc chọn luật cho hồ sơ đang giải quyết."""

from .decisions import TT10, _decision, _invalid, checked, checked_start
from .versioning import iso_date, load_versions


def resolve_signed_certificate(root, payload):
    f = payload["facts"]
    versions, _ = load_versions(root)
    when = checked_start(versions, TT10)
    if iso_date(f["transition_date"]) != when or payload.get("legal_version_id") not in (None, TT10):
        return _invalid("Mốc chuyển tiếp hoặc phiên bản không khớp Thông tư 10/2024/TT-BTNMT.")
    try:
        issued = iso_date(f["certificate_issued_on"]) if f.get("certificate_issued_on") is not None else None
        if payload.get("legal_as_of") is not None and iso_date(payload["legal_as_of"]) < when:
            return _invalid("Mốc xét trước hiệu lực Thông tư 10/2024/TT-BTNMT.")
    except ValueError:
        return _invalid("Ngày cấp giấy và mốc xét phải là ngày ISO YYYY-MM-DD.")
    signed = "certificate_signed_before_transition"
    received = "original_received_before_transition"
    notice = "collection_notice_before_transition"
    if issued and f.get(signed) is not None and (issued < when) != f[signed]:
        return _invalid("Ngày cấp giấy mâu thuẫn với tình trạng ký trước mốc chuyển tiếp.")
    if f.get(signed) is False and (f.get(received) is True or f.get(notice) is True):
        return _invalid("Thông báo hoặc nhận bản gốc không khớp tình trạng ký của cùng giấy.")
    date_text = when.strftime("%d/%m/%Y")
    which = "Giấy chứng nhận" + (issued.strftime(" cấp ngày %d/%m/%Y") if issued else "")
    conditions = {
        signed: (True, f"{which} đã được ký trước ngày {date_text} chưa?"),
        received: (False, f"Trước ngày {date_text}, gia đình đã nhận bản gốc của {which} chưa?"),
        notice: (True, f"Trước ngày {date_text}, cơ quan có thẩm quyền đã thông báo cho gia đình "
                       f"đến nhận bản gốc của chính {which} chưa?"),
    }
    reason = (f"Trước {date_text} phải có chữ ký và thông báo đến nhận của cơ quan có thẩm quyền "
              "đối với cùng giấy, nhưng người sử dụng đất vẫn chưa nhận giấy.")
    missing = None
    if any(f.get(key) is not None and f[key] != wanted for key, (wanted, _) in conditions.items()):
        text = "Không thuộc trường hợp xử lý giấy đã ký chưa trao theo khoản 2 Điều 42 Thông tư 10/2024."
    else:
        missing = next((key for key in conditions if f.get(key) is None), None)
        text = conditions[missing][1] if missing else (
            "Thuộc khoản 2 Điều 42 Thông tư 10/2024. Văn phòng đăng ký đất đai rà soát, thông báo "
            "cho cơ quan lưu giữ nộp lại giấy, xác nhận lý do chưa nhận và lưu trữ. Khi có nhu cầu "
            "nhận giấy, Văn phòng xác nhận lý do nhận vào mục Những thay đổi sau khi cấp Giấy chứng nhận."
        )
    result = _decision(f, "signed_uncollected", "TT10_2024-D42-K2",
                       ("transition_date", "certificate_issued_on", *conditions),
                       text, reason, missing=missing)
    return checked(root, versions, result, support=("TT33_2017-D6-K21",))
