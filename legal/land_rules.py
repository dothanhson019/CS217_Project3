"""Suy diễn các nhánh S04 từ dữ kiện đã chuẩn hóa và kho căn cứ."""

from datetime import date

from .versioning import (
    L13,
    L24,
    VERSIONS_FILE,
    DataReadError,
    check_evidence,
    general_land_law_at,
    iso_date,
    load_versions,
    version_start,
)


ND123 = "V-ND123-2024-10-04"
VARIATION = "L24-D133-K1-a"
VARIATION_TERM = "L24-D133-K3"
PENALTY = "ND123_2024-D16-K2"
USE_CUTOFF = date(1980, 12, 18)
DOCUMENT_CUTOFF = date(1993, 10, 15)
PROVINCE_REGIONS = {"cà mau": "mekong_delta", "nghệ an": "other"}
SINGLE_LAW_INTENTS = ("registration", "certificate", "limit")
EXCHANGE_TOPIC = "exchange_document_conditions"


def _trace(step_id, fact_fields, evidence_ids, result):
    return {
        "step_id": step_id,
        "fact_fields": list(fact_fields),
        "evidence_ids": list(evidence_ids),
        "applicable_versions": {"procedure": None, "authority": None},
        "result": result,
    }


def _answer(conclusion, reason, trace, **details):
    evidence_ids = list(dict.fromkeys(ref for step in trace for ref in step["evidence_ids"]))
    return {
        "state": "answer", "conclusion": conclusion, "reason": reason,
        "evidence_ids": evidence_ids, "trace": trace, **details,
    }


def _outside_scope(reason):
    return {"state": "no_evidence", "reason": reason}


def _invalid(reason):
    return {"state": "error", "error_type": "invalid_input", "reason": reason}


def _clarify(field, reason, question):
    return {
        "state": "need_clarification", "reason": reason,
        "missing_facts": [field], "clarifying_question": question,
    }


def _registration(facts):
    registered = facts.get("land_registered")
    if registered is not None and type(registered) is not bool:
        return _invalid("facts.land_registered phải là Boolean hoặc null.")
    if facts.get("has_certificate") is True and facts.get("transaction") in (
        "transfer", "gift", "inheritance",
    ):
        reason = "Thửa đất đã có Giấy chứng nhận và phát sinh giao dịch thuộc điểm a khoản 1 Điều 133."
        trace = _trace("classify_registration", ("has_certificate", "transaction"), (VARIATION,), reason)
        return _answer("Thực hiện đăng ký biến động đất đai.", reason, [trace])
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
    if year is None or year == DOCUMENT_CUTOFF.year:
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
    step = _trace("check_exchange_document", fields, ("L24-D137-K1-d",), reason)
    return _answer(conclusion, reason, [step])


def _stable_use_period(facts):
    start = facts.get("stable_use_start_on")
    before_year = facts.get("stable_use_started_before_year")
    if before_year is not None and (type(before_year) is not int or not 1 <= before_year <= 9999):
        return _invalid("facts.stable_use_started_before_year phải là năm hợp lệ hoặc null.")
    fields = ["has_land_rights_documents", "stable_use_start_on"]
    if before_year is not None:
        fields.append("stable_use_started_before_year")
    if start is not None:
        try:
            start = iso_date(start)
        except ValueError:
            return _invalid("facts.stable_use_start_on phải là ngày dạng YYYY-MM-DD hoặc null.")
        if before_year is not None and start.year >= before_year:
            return _invalid("facts.stable_use_start_on mâu thuẫn với facts.stable_use_started_before_year.")
        if start >= DOCUMENT_CUTOFF:
            return _outside_scope("Kho lô này bao phủ khoản 1 và khoản 2 Điều 138, đến trước 15/10/1993.")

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
    return {
        "state": "need_clarification",
        "reason": reason,
        "evidence_ids": evidence_ids,
        "missing_facts": ["stable_use_start_on"],
        "clarifying_question": f"Gia đình bắt đầu sử dụng ổn định thửa đất trước ngày 18/12/1980 hay {later}?",
        "trace": [_trace("check_use_period", fields, evidence_ids, reason)],
    }


def _certificate(facts):
    topic = facts.get("certificate_topic")
    if topic is not None and topic != EXCHANGE_TOPIC:
        return _invalid(f"facts.certificate_topic phải là {EXCHANGE_TOPIC!r} hoặc null.")
    if topic == EXCHANGE_TOPIC or facts.get("exchange_document_year") is not None:
        return _exchange_document_conditions(facts)
    if facts.get("has_land_rights_documents") is False:
        return _stable_use_period(facts)
    return _outside_scope("Kho lô này bao phủ giấy đổi đất và phân nhóm thời điểm sử dụng đất không có giấy tờ.")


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
    else:
        return _outside_scope("Kho lô này chưa có cặp căn cứ so sánh cho giao dịch đã mô tả.")
    by_version = [
        {"version_id": version_id, "conclusion": text, "evidence_ids": [ref]}
        for version_id, text, ref in sides
    ]
    trace = [
        _trace(f"compare_law_{year}", fields, (ref,), text)
        for year, (_, text, ref) in zip((2013, 2024), sides)
    ]
    return _answer(conclusion, conclusion, trace, comparison_by_version=by_version)


def _annual_crop_limit(facts):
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
        "directly_produces_agriculture" if "directly_produces_agriculture" in facts
        else "directly_farmed"
    )
    land_type = facts.get("land_type")
    if land_type not in ("rice", "specialized_rice", "annual_crops") or facts.get(farm_field) is not True:
        return _outside_scope("Nhánh hạn mức xét cá nhân trực tiếp sản xuất với đất trồng cây hằng năm.")
    if region is None:
        return _outside_scope("Chưa có nhóm địa bàn để áp dụng khoản 1 Điều 176 cho tỉnh được hỏi.")
    three_hectares = region in ("southeast", "mekong_delta")
    hectares = "03" if three_hectares else "02"
    limit_ref = "L24-D176-K1-a" if three_hectares else "L24-D176-K1-b"
    group = "Đông Nam Bộ hoặc đồng bằng sông Cửu Long" if three_hectares else "nhóm tỉnh, thành phố khác"
    refs = [limit_ref]
    if land_type in ("rice", "specialized_rice"):
        refs.append("L24-D9-K2-a")
    fields = [field for field in ("province", "region") if facts.get(field) is not None]
    fields.extend(("land_type", farm_field))
    reason = f"Áp dụng trần hạn mức cho cá nhân trực tiếp sản xuất tại {group}."
    trace = _trace("select_annual_crop_limit", fields, refs, reason)
    return _answer(f"Không quá {hectares} ha cho mỗi loại đất.", reason, [trace])


def _sanction(facts, versions, amendments):
    transaction = facts.get("transaction")
    if transaction not in ("gift", "transfer") or facts.get("has_certificate") is not True:
        return _outside_scope(
            "Nhánh xử phạt S04 hiện bao phủ việc không đăng ký biến động sau tặng cho hoặc "
            "chuyển nhượng đối với trường hợp đã có Giấy chứng nhận."
        )
    start_field = "gift_on" if transaction == "gift" else "transfer_on"
    fields = (start_field, "unregistered_through_on", "sanction_decision_on")
    missing = [field for field in fields if facts.get(field) is None]
    if missing:
        return {
            "state": "need_clarification",
            "reason": "Cần đủ mốc phát sinh biến động, mốc còn chưa đăng ký và ngày xử lý.",
            "missing_facts": missing,
            "clarifying_question": "Biến động phát sinh ngày nào, đến ngày nào vẫn chưa đăng ký và quyết định xử lý ban hành ngày nào?",
        }
    dates = []
    for field in fields:
        try:
            dates.append(iso_date(facts[field]))
        except ValueError:
            return _invalid(f"facts.{field} phải là ngày dạng YYYY-MM-DD.")
    event, still_unregistered, decision = dates
    if not event <= still_unregistered <= decision:
        return _invalid("Các mốc phát sinh biến động, chưa đăng ký và xử lý cần theo đúng thứ tự.")
    tracked_days = (still_unregistered - event).days
    if tracked_days <= 30:
        return _outside_scope("Dữ kiện chưa xác lập việc không đăng ký sau thời hạn 30 ngày.")

    legal_start = version_start(versions, L24)
    penalty_start = version_start(versions, ND123)
    if event < legal_start or still_unregistered < penalty_start or decision < penalty_start:
        return _outside_scope("Các mốc vụ việc cần căn cứ của giai đoạn trước bộ quy định đã nạp.")

    for amendment in amendments:
        if amendment.get("target_version_id") != ND123:
            continue
        target = amendment.get("target_provision") or {}
        if target.get("clause_id") != PENALTY:
            continue
        try:
            effective = iso_date(amendment.get("effective_from"))
        except ValueError as exc:
            raise DataReadError(f"{VERSIONS_FILE}: mốc sửa đổi {PENALTY} chưa hợp lệ.") from exc
        if effective != version_start(versions, amendment.get("amending_version_id")):
            raise DataReadError(f"{VERSIONS_FILE}: mốc sửa đổi {PENALTY} lệch phiên bản.")
        if decision >= effective:
            return _outside_scope(f"Cần căn cứ sửa đổi và chuyển tiếp cho mốc xử lý từ {effective}.")

    obligation = "Giao dịch đối với thửa đất đã có Giấy chứng nhận thuộc diện đăng ký biến động."
    time_reason = (
        f"Từ {event} đến {still_unregistered} đã {tracked_days} ngày và hồ sơ vẫn chưa đăng ký, "
        "quá thời hạn 30 ngày của khoản 3 Điều 133."
    )
    penalty_reason = (
        f"Tại mốc xử lý {decision}, đối chiếu khoản 2 Điều 16 Nghị định 123/2024/NĐ-CP "
        f"bản gốc có hiệu lực từ {penalty_start}."
    )
    trace = [
        _trace("check_registration_obligation", ("transaction", "has_certificate"), (VARIATION,), obligation),
        _trace("check_registration_deadline", fields[:2], (VARIATION_TERM,), time_reason),
        _trace("select_sanction_at_decision", fields, (PENALTY, "ND123_2024-D34-K1"), penalty_reason),
    ]
    return _answer(
        "Hành vi thuộc khoản 2 Điều 16 Nghị định 123/2024/NĐ-CP tại mốc xử lý vụ việc.",
        f"{time_reason} {penalty_reason}", trace,
    )


LAND_HANDLERS = {
    "registration": _registration,
    "certificate": _certificate,
    "compare": _comparison,
    "limit": _annual_crop_limit,
}
LAND_INTENTS = (*LAND_HANDLERS, "sanction")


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


def resolve_land_case(root, payload):
    intent, facts = payload["intent"], payload["facts"]
    versions, amendments = load_versions(root)
    if intent in SINGLE_LAW_INTENTS:
        unresolved = _single_law_scope(payload, versions)
        if unresolved is not None:
            return unresolved

    if intent == "sanction":
        decision = _sanction(facts, versions, amendments)
    else:
        decision = LAND_HANDLERS[intent](facts)
    if decision.get("evidence_ids"):
        clauses = check_evidence(root, decision["evidence_ids"], versions)
        if intent in SINGLE_LAW_INTENTS:
            for ref, clause in clauses.items():
                if clause["version_id"] != L24:
                    raise DataReadError(f"{ref} lệch phiên bản {L24} cho nhánh {intent}.")
        for side in decision.get("comparison_by_version", []):
            for ref in side["evidence_ids"]:
                if clauses[ref]["version_id"] != side["version_id"]:
                    raise DataReadError(f"{ref} lệch phiên bản {side['version_id']}.")
    return decision
