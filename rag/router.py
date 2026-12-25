"""T02: Question classifier and structured fact extractor aligned with contracts/io_schema.md."""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from .index import strip_accents
from .llm import BaseLLMClient, LLMServiceError


VALID_INTENTS = (
    "transition",
    "registration",
    "certificate",
    "compare",
    "limit",
    "sanction",
    "parcel_split_area",
    "annual_land_use_plan",
    "out_of_scope",
)

# Standard Vietnam provincial grouping for annual-crop land allocation limits (Article 176)
SOUTHEAST_PROVINCES = {
    "tp hồ chí minh", "thành phố hồ chí minh", "hồ chí minh", "bà rịa - vũng tàu",
    "bà rịa vũng tàu", "bình dương", "bình phước", "đồng nai", "tây ninh",
}
MEKONG_DELTA_PROVINCES = {
    "an giang", "bạc liêu", "bến tre", "cà mau", "cần thơ", "thành phố cần thơ",
    "đồng tháp", "hậu giang", "kiên giang", "long an", "sóc trăng", "tiền giang",
    "trà vinh", "vĩnh long",
}

PROVINCE_CANONICAL: Dict[str, Tuple[str, str]] = {
    "cà mau": ("Cà Mau", "mekong_delta"),
    "nghệ an": ("Nghệ An", "other"),
    "an giang": ("An Giang", "mekong_delta"),
    "bạc liêu": ("Bạc Liêu", "mekong_delta"),
    "bến tre": ("Bến Tre", "mekong_delta"),
    "cần thơ": ("Cần Thơ", "mekong_delta"),
    "đồng tháp": ("Đồng Tháp", "mekong_delta"),
    "hậu giang": ("Hậu Giang", "mekong_delta"),
    "kiên giang": ("Kiên Giang", "mekong_delta"),
    "long an": ("Long An", "mekong_delta"),
    "sóc trăng": ("Sóc Trăng", "mekong_delta"),
    "tiền giang": ("Tiền Giang", "mekong_delta"),
    "trà vinh": ("Trà Vinh", "mekong_delta"),
    "vĩnh long": ("Vĩnh Long", "mekong_delta"),
    "bình dương": ("Bình Dương", "southeast"),
    "bình phước": ("Bình Phước", "southeast"),
    "đồng nai": ("Đồng Nai", "southeast"),
    "tây ninh": ("Tây Ninh", "southeast"),
    "bà rịa - vũng tàu": ("Bà Rịa - Vũng Tàu", "southeast"),
    "bà rịa vũng tàu": ("Bà Rịa - Vũng Tàu", "southeast"),
    "hồ chí minh": ("Thành phố Hồ Chí Minh", "southeast"),
    "hà nội": ("Hà Nội", "other"),
    "hải phòng": ("Hải Phòng", "other"),
    "đà nẵng": ("Đà Nẵng", "other"),
    "thanh hóa": ("Thanh Hóa", "other"),
    "đắk lắk": ("Đắk Lắk", "other"),
    "lạng sơn": ("Lạng Sơn", "other"),
    "hà tĩnh": ("Hà Tĩnh", "other"),
    "bắc giang": ("Bắc Giang", "other"),
    "bắc ninh": ("Bắc Ninh", "other"),
}

ROUTER_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "intent": {
            "type": "string",
            "enum": list(VALID_INTENTS),
            "description": "Legal intent branch per contracts/io_schema.md.",
        },
        "legal_version_id": {
            "type": ["string", "null"],
            "description": "Explicitly named law version: V-L24-2024-08-01, V-L13-2014-07-01, or null.",
        },
        "legal_as_of": {
            "type": ["string", "null"],
            "description": "ISO date YYYY-MM-DD for applicable law date, or null.",
        },
        "requested_purposes": {
            "type": ["array", "null"],
            "items": {"type": "string", "enum": ["procedure", "authority"]},
            "description": "For transition intent only: procedure, authority, or both.",
        },
        "facts": {
            "type": "object",
            "description": "Structured facts explicitly stated in the situation/question. Leave unmentioned fields as null.",
            "properties": {
                "accepted_by_competent_authority_on": {"type": ["string", "null"]},
                "accepted_before_transition": {"type": ["boolean", "null"]},
                "promised_result_on": {"type": ["string", "null"]},
                "transition_date": {"type": ["string", "null"]},
                "transition_topic": {
                    "type": ["string", "null"],
                    "enum": ["pending_application", "signed_uncollected", None],
                },
                "issued_at_transition": {"type": ["boolean", "null"]},
                "requests_law_2024": {"type": ["boolean", "null"]},
                "question_covers_both_branches": {"type": ["boolean", "null"]},
                "certificate_signed_before_transition": {"type": ["boolean", "null"]},
                "original_received_before_transition": {"type": ["boolean", "null"]},
                "collection_notice_before_transition": {"type": ["boolean", "null"]},
                "application_type": {
                    "type": ["string", "null"],
                    "enum": ["land_registration", "asset_registration", "certificate_issuance", None],
                },
                "has_certificate": {"type": ["boolean", "null"]},
                "transaction": {
                    "type": ["string", "null"],
                    "enum": [
                        "transfer",
                        "gift",
                        "inheritance",
                        "exchange_agricultural_land_use_rights",
                        "sublease",
                        "capital_contribution",
                        None,
                    ],
                },
                "land_in_use": {"type": ["boolean", "null"]},
                "land_registered": {"type": ["boolean", "null"]},
                "certificate_topic": {
                    "type": ["string", "null"],
                    "enum": [
                        "exchange_document_conditions",
                        "stable_use_period",
                        "document_in_previous_holder_name",
                        "court_settlement_decision",
                        "house_liquidation_document",
                        "spouse_names",
                        "financial_condition",
                        "existing_certificate_validity",
                        None,
                    ],
                },
                "exchange_document_year": {"type": ["integer", "null"]},
                "has_land_rights_documents": {"type": ["boolean", "null"]},
                "stable_use_start_on": {"type": ["string", "null"]},
                "stable_use_started_before_year": {"type": ["integer", "null"]},
                "inheritance_procedure_on": {"type": ["string", "null"]},
                "comparison_topic": {
                    "type": ["string", "null"],
                    "enum": [
                        "gift_registration",
                        "inheritance_deadline",
                        "contribution_deadline",
                        "asset_registration",
                        "measured_area",
                        "rice_transfer",
                        "transfer_duration",
                        None,
                    ],
                },
                "province": {"type": ["string", "null"]},
                "region": {
                    "type": ["string", "null"],
                    "enum": ["southeast", "mekong_delta", "other", None],
                },
                "land_type": {
                    "type": ["string", "null"],
                    "enum": [
                        "rice",
                        "specialized_rice",
                        "annual_crops",
                        "other_annual_crop",
                        "perennial_crop",
                        "protection_forest",
                        "aquaculture",
                        None,
                    ],
                },
                "directly_produces_agriculture": {"type": ["boolean", "null"]},
                "gift_on": {"type": ["string", "null"]},
                "transfer_on": {"type": ["string", "null"]},
                "unregistered_through_on": {"type": ["string", "null"]},
                "sanction_decision_on": {"type": ["string", "null"]},
                "sanction_scope": {
                    "type": ["string", "null"],
                    "enum": ["classification", "historical_enforcement", None],
                    "description": "classification: điều khoản tại mốc quan sát; historical_enforcement: đối chiếu quyết định đã ban hành.",
                },
                "conduct": {"type": ["string", "null"]},
                "land_location": {"type": ["string", "null"]},
                "as_of": {"type": ["string", "null"]},
                "parcel_area_m2": {"type": ["number", "null"]},
                "planned_split_area_m2": {"type": ["number", "null"]},
                "remaining_area_m2": {"type": ["number", "null"]},
                "remaining_land_use_unchanged": {"type": ["boolean", "null"]},
                "ordinary_minimum_area_rule_assumed": {"type": ["boolean", "null"]},
                "planned_building_area_m2": {"type": ["number", "null"]},
                "planned_building_area_subject_to_annual_recovery_or_conversion": {
                    "type": ["boolean", "null"]
                },
                "plan_year": {"type": ["integer", "null"]},
            },
        },
        "missing_fact_hints": {
            "type": "array",
            "items": {"type": "string"},
            "description": "List of fact fields that appear unknown or need clarification.",
        },
        "reasoning": {
            "type": "string",
            "description": "Brief rationale for intent and extracted facts.",
        },
    },
    "required": ["intent", "facts"],
}

ROUTER_SYSTEM_INSTRUCTION = """Bạn là bộ phân loại truy vấn và trích xuất dữ kiện pháp lý cho Trợ lý Luật Đất đai 2013 & 2024 (CS217).

Nhiệm vụ: Đọc `situation` và `question`, trả về JSON đúng schema để đưa vào mô-đun pháp lý S04 (`legal/service.py`).

Các nhánh `intent`:
1. `transition`: Hồ sơ đăng ký đất đai / cấp GCN đã tiếp nhận trước mốc 01/08/2024 và chưa cấp GCN tại mốc, hỏi luật về thủ tục và/hoặc thẩm quyền.
   - `facts` bắt buộc: `accepted_by_competent_authority_on` (YYYY-MM-DD hoặc null), `transition_date` ("2024-08-01"), `issued_at_transition` (boolean), `requests_law_2024` (boolean hoặc null).
   - `facts` tùy chọn: `accepted_before_transition` (boolean hoặc null — chỉ đặt true nếu văn bản khẳng định đã tiếp nhận trước 01/08/2024 hoặc có phiếu hẹn trả kết quả trước 01/08/2024 của cùng hồ sơ), `promised_result_on` (YYYY-MM-DD hoặc null), `application_type` ("land_registration"|"asset_registration"|"certificate_issuance"|null).
   - `requested_purposes`: ["authority"] nếu chỉ hỏi thẩm quyền; ["procedure"] nếu chỉ hỏi thủ tục; ["procedure", "authority"] nếu hỏi cả hai.
2. `compare`: Câu hỏi yêu cầu rõ đối chiếu cùng lúc Luật Đất đai 2013 và Luật Đất đai 2024 ("theo từng luật", "so sánh", "Luật 2013 và Luật 2024 quy định..."). Không dùng `compare` khi câu hỏi chỉ hỏi một luật mà nhắc luật kia làm bối cảnh, hoặc khi là câu hỏi chuyển tiếp hỏi luật nào điều chỉnh.
   - `facts`: `transaction` ("gift"|"inheritance"|"transfer"|null), `has_certificate` (boolean|null), `inheritance_procedure_on` (YYYY-MM-DD|null).
3. `registration`: Hỏi loại đăng ký đất đai (lần đầu vs biến động) theo một luật.
   - `facts`: `has_certificate` (boolean|null), `transaction` ("transfer"|"gift"|"inheritance"|null), `land_in_use` (boolean|null), `land_registered` (boolean|null).
   - Bắt buộc trích xuất `legal_version_id` ("V-L24-2024-08-01" nếu câu hỏi nêu Luật 2024, "V-L13-2014-07-01" nếu nêu Luật 2013) hoặc `legal_as_of`.
4. `certificate`: Hỏi điều kiện cấp Giấy chứng nhận lần đầu (giấy đổi đất theo Điều 137 hoặc đất không có giấy tờ theo Điều 138).
   - `facts`: nếu hỏi giấy đổi đất -> `certificate_topic: "exchange_document_conditions"`, `exchange_document_year` (int|null); nếu đất không có giấy tờ -> `has_land_rights_documents: false`, `stable_use_start_on` (YYYY-MM-DD|null), `stable_use_started_before_year` (int|null).
   - Chỉ điền `stable_use_start_on` khi đề nêu ngày bắt đầu sử dụng ổn định cụ thể. Nếu đề chỉ nêu "trước năm N" thì điền `stable_use_started_before_year: N` và để `stable_use_start_on: null`; không tự suy ra ngày 01/01/N. Không lấy ngày lập hồ sơ, ngày xác nhận, ngày luật có hiệu lực hoặc ngày dùng để so sánh làm ngày bắt đầu sử dụng. Nếu đề nêu cả ngày cụ thể và giới hạn năm, giữ đúng cả hai như đề (kể cả khi mâu thuẫn để S04 kiểm tra). Với "khoảng năm", "sau năm" hoặc "trước ngày", không quy thành "trước năm N"; để trống và hỏi lại nếu cần.
   - Trích xuất `legal_version_id` hoặc `legal_as_of`.
5. `limit`: Hỏi hạn mức giao đất nông nghiệp / đất trồng cây hằng năm / đất trồng lúa.
   - `facts`: `province` (tên tỉnh/TP), `region` ("southeast"|"mekong_delta"|"other"|null), `land_type` ("rice"|"specialized_rice"|"annual_crops"|null), `directly_produces_agriculture` (boolean|null).
   - Trích xuất `legal_version_id` hoặc `legal_as_of`.
6. `sanction`: Hỏi điều khoản xử phạt vi phạm hành chính trong lĩnh vực đất đai.
   - Nếu là hành vi không đăng ký biến động sau tặng cho/chuyển nhượng: `transaction` ("gift"|"transfer"), `has_certificate` (true), `gift_on` hoặc `transfer_on` (YYYY-MM-DD|null), `unregistered_through_on` (YYYY-MM-DD|null).
   - `sanction_scope`: `classification` khi câu hỏi yêu cầu xét hành vi tại mốc quan sát ("chỉ xét tại ngày...", "tại ngày ...", "tính đến ngày ...", "với các mốc trên, hành vi..."); `historical_enforcement` khi đối tượng câu hỏi là quyết định xử phạt đã ban hành/áp dụng. "Với các mốc trên" chỉ là lời dẫn, không tự quyết định mục đích; xét đối tượng thực sự được hỏi. Xác định mục đích từ câu hỏi; ngày quyết định trong tình huống không tự chuyển câu hỏi xét tại mốc quan sát sang `historical_enforcement`. Nếu câu hỏi nhắc quyết định chỉ để loại trừ, vẫn dùng mục đích còn lại. Nếu không rõ, đặt `null` để hỏi lại. Chỉ điền `sanction_decision_on` khi đề nêu ngày ban hành quyết định; không lấy từ metadata.
   - Nếu là hành vi vi phạm khác (ví dụ tự ý chuyển mục đích đất trồng lúa): vẫn chọn `sanction` nhưng KHÔNG gán `transaction` thành gift/transfer.
7. `parcel_split_area`: Hỏi diện tích tối thiểu của phần còn lại sau khi tách thửa (đất trồng cây lâu năm, cây hằng năm...).
   - `facts`: `land_location`, `land_type`, `parcel_area_m2`, `planned_split_area_m2`, `remaining_area_m2`, `remaining_land_use_unchanged`, `ordinary_minimum_area_rule_assumed`.
   - Nếu đề nêu ngày xét thì điền `legal_as_of` ở cấp ngoài; không lấy ngày giao dịch thay cho ngày xét.
8. `annual_land_use_plan`: Hỏi kế hoạch sử dụng đất hằng năm có hạn chế xây dựng nhà mới / thu hồi / chuyển mục đích hay không.
   - `facts`: `planned_building_area_m2`, `planned_building_area_subject_to_annual_recovery_or_conversion`, `plan_year`.
   - Không tự điền mốc xét hoặc kết quả đối chiếu kế hoạch.
9. `out_of_scope`: Câu hỏi hoàn toàn ngoài các lĩnh vực trên.

NGUYÊN TẮC BẮT BUỘC:
- KHÔNG tự bịa ngày tháng hoặc giá trị Boolean không có trong văn bản. Nếu không rõ, đặt `null`.
- Giữ đúng định dạng ngày ISO `YYYY-MM-DD`.
"""


def _parse_vn_date(day: str, month: str, year: str) -> Optional[str]:
    try:
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return None


def _extract_all_dates(text: str) -> List[Tuple[str, int]]:
    """Extract (iso_date, char_index) pairs from dd/mm/yyyy or yyyy-mm-dd in text."""
    results: List[Tuple[str, int]] = []
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", text):
        iso = _parse_vn_date(m.group(1), m.group(2), m.group(3))
        if iso:
            results.append((iso, m.start()))
    for m in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", text):
        iso = _parse_vn_date(m.group(3), m.group(2), m.group(1))
        if iso:
            results.append((iso, m.start()))
    results.sort(key=lambda item: item[1])
    return results


def _find_date_near(text: str, pattern: str, window: int = 80, lookback: int = 50) -> Optional[str]:
    for m in re.finditer(pattern, text, flags=re.IGNORECASE):
        start = max(0, m.start() - lookback)
        end = min(len(text), m.end() + window)
        snippet = text[start:end]
        dates = _extract_all_dates(snippet)
        if dates:
            return dates[0][0]
    return None


def _detect_law_version_in_question(question: str) -> Optional[str]:
    q_low = question.lower()
    has_2024 = bool(re.search(r"luật đất đai\s*(số\s*31/)?2024|luật\s*2024", q_low))
    has_2013 = bool(re.search(r"luật đất đai\s*(số\s*45/)?2013|luật\s*2013", q_low))
    if has_2024 and not has_2013:
        return "V-L24-2024-08-01"
    if has_2013 and not has_2024:
        return "V-L13-2014-07-01"
    if has_2024 and has_2013 and not _question_requests_comparison(question):
        # Single-law question may mention the other law only as background (e.g. "thay thế Luật ...").
        lead_2024 = re.search(
            r"(?:theo|áp\s+dụng|đối\s+với|theo\s+quy\s+định\s+của)\s+luật\s*(?:đất\s*đai\s*)?(?:số\s*31/)?2024\b",
            q_low,
        )
        lead_2013 = re.search(
            r"(?:theo|áp\s+dụng|đối\s+với|theo\s+quy\s+định\s+của)\s+luật\s*(?:đất\s*đai\s*)?(?:số\s*45/)?2013\b",
            q_low,
        )
        if lead_2024 and not lead_2013:
            return "V-L24-2024-08-01"
        if lead_2013 and not lead_2024:
            return "V-L13-2014-07-01"
    return None


def _detect_transaction(text_low: str) -> Optional[str]:
    if "thừa kế" in text_low or "di sản" in text_low:
        return "inheritance"
    if "tặng cho" in text_low:
        return "gift"
    if "chuyển nhượng" in text_low:
        return "transfer"
    return None


def _detect_has_certificate(text_low: str) -> Optional[bool]:
    if re.search(r"chưa được cấp giấy chứng nhận|chưa có giấy chứng nhận|không có giấy tờ", text_low):
        return False
    if re.search(r"đã (được )?cấp giấy chứng nhận|đã có giấy chứng nhận|đã có sổ đỏ", text_low):
        return True
    return None


def _detect_province_and_region(text_low: str) -> Tuple[Optional[str], Optional[str]]:
    folded = strip_accents(text_low)
    for key, (canonical, region) in PROVINCE_CANONICAL.items():
        if key in text_low or strip_accents(key) in folded:
            return canonical, region
    if "đông nam bộ" in text_low:
        return None, "southeast"
    if "đồng bằng sông cửu long" in text_low:
        return None, "mekong_delta"
    return None, None


def _question_law_years(question: str) -> Tuple[bool, bool]:
    q_low = question.lower()
    has_2013 = bool(re.search(r"luật\s*(?:đất\s*đai\s*)?(?:số\s*)?(?:45/)?2013\b|\bluật\s*2013\b", q_low))
    has_2024 = bool(re.search(r"luật\s*(?:đất\s*đai\s*)?(?:số\s*)?(?:31/)?2024\b|\bluật\s*2024\b", q_low))
    if not (has_2013 and has_2024):
        both = re.search(
            r"(?:luật\s*(?:đất\s*đai\s*)?)?(?:số\s*)?(?:45/)?2013\s*(?:và|hay|hoặc)\s*"
            r"(?:luật\s*(?:đất\s*đai\s*)?)?(?:số\s*)?(?:31/)?2024\b"
            r"|(?:luật\s*(?:đất\s*đai\s*)?)?(?:số\s*)?(?:31/)?2024\s*(?:và|hay|hoặc)\s*"
            r"(?:luật\s*(?:đất\s*đai\s*)?)?(?:số\s*)?(?:45/)?2013\b",
            q_low,
        )
        if both and "luật" in q_low:
            return True, True
    return has_2013, has_2024


def _looks_like_transition(situation: str, question: str) -> bool:
    full_low = f"{situation}\n{question}".lower()
    q_low = question.lower()
    return "chuyển tiếp" in full_low or (
        "tiếp nhận" in full_low
        and ("thẩm quyền" in q_low or "thủ tục" in q_low)
        and "luật" in q_low
    )


def _question_requests_comparison(question: str, situation: str = "") -> bool:
    """True only when the question asks to compare both law versions, not merely mentions both years."""
    if _looks_like_transition(situation, question):
        return False
    q_low = question.lower()
    has_2013, has_2024 = _question_law_years(question)
    explicit = bool(
        re.search(
            r"so\s+sánh|đối\s+chiếu|theo\s+từng\s+luật|cả\s+hai\s+luật|khác\s+nhau|khác\s+biệt|giống\s+nhau|khác\s+gì",
            q_low,
        )
    )
    conjunction = bool(
        re.search(
            r"(?:luật\s*(?:đất\s*đai\s*)?)?(?:số\s*)?(?:45/)?2013\s*(?:và|hay|hoặc)\s*"
            r"(?:luật\s*(?:đất\s*đai\s*)?)?(?:số\s*)?(?:31/)?2024\b"
            r"|(?:luật\s*(?:đất\s*đai\s*)?)?(?:số\s*)?(?:31/)?2024\s*(?:và|hay|hoặc)\s*"
            r"(?:luật\s*(?:đất\s*đai\s*)?)?(?:số\s*)?(?:45/)?2013\b",
            q_low,
        )
        and "luật" in q_low
    )
    if explicit and (has_2013 and has_2024 or "so sánh" in q_low):
        return True
    return conjunction


def _extract_as_of_from_question(question: str) -> Optional[str]:
    """Extract the consideration date attached to an observation cue, not contract/decision dates."""
    pattern = (
        r"(?:chỉ\s+xét(?:\s+tại)?|tại\s+ngày|xét\s+tại|tính\s+đến\s+ngày)"
        r"\s*(?:ngày\s*)?(\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2})"
    )
    match = re.search(pattern, question, flags=re.IGNORECASE)
    if not match:
        return None
    dates = _extract_all_dates(match.group(0))
    return dates[0][0] if dates else None


_LAND_PHRASE = r"(?:\s+(?:(?:thửa|mảnh|khu)\s+)?đất(?:\s+này)?)?"
_STABLE_USE_CUE_RE = re.compile(
    r"\b(?:sử dụng" + _LAND_PHRASE + r"(?:\s+ổn định)?|sinh sống(?:\s+ổn định)?|"
    r"canh tác|trồng trọt|làm nhà(?:\s+ở)?|ở(?:\s+ổn định)?)\b",
    flags=re.IGNORECASE,
)
_NON_START_USE_EVENT_RE = re.compile(
    r"\b(?:lập\s+hồ\s+sơ|hồ\s+sơ\s+(?:đã\s+)?(?:được\s+)?lập|"
    r"nộp\s+(?:hồ\s+sơ|đơn)|(?:hồ\s+sơ|đơn)\s+(?:đã\s+)?(?:được\s+)?nộp|"
    r"làm\s+đơn|đơn\s+(?:đã\s+)?(?:được\s+)?làm|"
    r"ký\s+(?:hợp\s+đồng|giấy)|(?:hợp\s+đồng|giấy(?:\s+tờ)?)\s+(?:đã\s+)?(?:được\s+)?(?:lập|ký)|"
    r"được\s+(?:công\s+chứng|xác\s+nhận|ban\s+hành|ký)|"
    r"công\s+chứng|xác\s+nhận|ban\s+hành|hết\s+hiệu\s+lực|hiệu\s+lực|hẹn\s+trả|"
    r"ngày\s+làm\s+đơn)\b",
    flags=re.IGNORECASE,
)
_HYPOTHETICAL_USE_CLAUSE_RE = re.compile(
    r"\b(?:có\s+thuộc\s+nhóm|thuộc\s+nhóm)\b|^\s*(?:nếu|giả\s+sử)\b",
    flags=re.IGNORECASE,
)
_BEFORE_YEAR_RE = re.compile(r"(?:từ\s+)?trước\s+năm\s*(\d{4})", flags=re.IGNORECASE)
_DATE_TOKEN = r"(?:\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2})"
_STABLE_START_DATE_PATTERNS = (
    re.compile(
        r"(?:sử dụng" + _LAND_PHRASE + r"(?:\s+ổn định)?|sinh sống(?:\s+ổn định)?|canh tác|trồng trọt|"
        r"làm nhà(?:\s+ở)?|ở(?:\s+ổn định)?|bắt đầu(?:\s+sử dụng" + _LAND_PHRASE + r")?)"
        r"[^.;!?\n,]{0,80}?(?:từ|kể\s+từ|vào)\s+(?:ngày\s+)?(?P<date>" + _DATE_TOKEN + r")",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"(?:bắt đầu\s+)?(?:sử dụng" + _LAND_PHRASE + r"(?:\s+ổn định)?|sinh sống(?:\s+ổn định)?|"
        r"canh tác|trồng trọt|làm nhà(?:\s+ở)?|ở(?:\s+ổn định)?)\s+"
        r"(?:vào\s+)?ngày\s+(?P<date>" + _DATE_TOKEN + r")",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"(?:từ|kể\s+từ)\s+(?:ngày\s+)?(?P<date>" + _DATE_TOKEN + r")"
        r"[^.;!?\n,]{0,60}?(?:sử dụng" + _LAND_PHRASE + r"(?:\s+ổn định)?|sinh sống(?:\s+ổn định)?|"
        r"canh tác|làm nhà(?:\s+ở)?|ở\s+ổn định)",
        flags=re.IGNORECASE,
    ),
)


_BARE_BEFORE_YEAR_CLAUSE_RE = re.compile(
    r"^\s*(?:(?:và|nhưng|cụ thể|tức|từ)\s+)*trước\s+năm\s*\d{4}\s*$",
    flags=re.IGNORECASE,
)


def _extract_stable_use_constraints(text: str) -> Dict[str, Any]:
    """Extract only source-backed stable-use start constraints from situation/question text."""
    start_entries: List[Tuple[str, str]] = []
    before_entries: List[Tuple[int, str]] = []
    for sentence in re.split(r"[.;!?\n]+", text or ""):
        prev_has_use_cue = False
        for raw_clause in sentence.split(","):
            clause = raw_clause.strip()
            if not clause:
                continue
            # Skip non-start events (active/passive) and hypothetical/group-comparison clauses.
            if _NON_START_USE_EVENT_RE.search(clause) or _HYPOTHETICAL_USE_CLAUSE_RE.search(clause):
                prev_has_use_cue = False
                continue
            has_use_cue = bool(_STABLE_USE_CUE_RE.search(clause))
            for pattern in _STABLE_START_DATE_PATTERNS:
                for match in pattern.finditer(clause):
                    snippet = match.group(0).strip()
                    dates = _extract_all_dates(match.group("date"))
                    if dates:
                        start_entries.append((dates[0][0], snippet))
            if has_use_cue or (prev_has_use_cue and _BARE_BEFORE_YEAR_CLAUSE_RE.match(clause)):
                for match in _BEFORE_YEAR_RE.finditer(clause):
                    before_entries.append((int(match.group(1)), clause))
            prev_has_use_cue = has_use_cue
    start_dates = list(dict.fromkeys(iso for iso, _ in start_entries))
    before_years = list(dict.fromkeys(year for year, _ in before_entries))
    return {
        "start_on": start_dates[0] if len(start_dates) == 1 else None,
        "start_ambiguous": len(start_dates) > 1,
        "start_sources": [snippet for _, snippet in start_entries],
        "before_year": before_years[0] if len(before_years) == 1 else None,
        "before_ambiguous": len(before_years) > 1,
        "before_sources": [snippet for _, snippet in before_entries],
    }


def _normalize_certificate_use_facts(
    facts: Dict[str, Any],
    source_text: str,
) -> List[Dict[str, Any]]:
    """Align certificate stable-use facts with source text and keep an auditable note."""
    extracted = _extract_stable_use_constraints(source_text)
    src_start = extracted["start_on"]
    src_before = extracted["before_year"]
    notes: List[Dict[str, Any]] = []

    model_start = facts.get("stable_use_start_on")
    if src_start is not None:
        if model_start != src_start:
            facts["stable_use_start_on"] = src_start
            notes.append({
                "field": "stable_use_start_on",
                "action": "restored_from_source" if model_start is None else "corrected_to_source_date",
                "source": "situation/question text",
                "source_text": extracted["start_sources"][0],
                "reason": "Chỉ giữ ngày bắt đầu sử dụng ổn định được nêu rõ trong đề.",
            })
    elif model_start is not None:
        del facts["stable_use_start_on"]
        notes.append({
            "field": "stable_use_start_on",
            "action": "removed_unsourced_date",
            "source": "situation/question text",
            "source_text": extracted["start_sources"][0] if extracted["start_sources"] else "",
            "reason": (
                "Đề nêu nhiều mốc bắt đầu sử dụng khác nhau; không tự chọn một mốc."
                if extracted["start_ambiguous"]
                else "Đề không nêu ngày bắt đầu sử dụng ổn định cụ thể; không dùng ngày suy ra, ngày lập hồ sơ hay ngày so sánh."
            ),
        })

    model_before = facts.get("stable_use_started_before_year")
    if src_before is not None:
        if model_before != src_before:
            facts["stable_use_started_before_year"] = src_before
            notes.append({
                "field": "stable_use_started_before_year",
                "action": "restored_from_source" if model_before is None else "corrected_to_source_year",
                "source": "situation/question text",
                "source_text": extracted["before_sources"][0],
                "reason": "Đề chỉ nêu giới hạn trước năm N; giữ dạng giới hạn năm thay vì ngày cụ thể.",
            })
    elif model_before is not None:
        del facts["stable_use_started_before_year"]
        notes.append({
            "field": "stable_use_started_before_year",
            "action": "removed_unsourced_year_bound",
            "source": "situation/question text",
            "source_text": extracted["before_sources"][0] if extracted["before_sources"] else "",
            "reason": (
                "Đề nêu nhiều giới hạn năm khác nhau; không tự chọn một giới hạn."
                if extracted["before_ambiguous"]
                else "Đề không nêu giới hạn 'trước năm N' cho việc bắt đầu sử dụng ổn định."
            ),
        })
    return notes


def _resolve_sanction_scope(question: str) -> Tuple[Optional[str], Optional[str]]:
    """Resolve sanction purpose from the question itself (never from situation/case_id alone)."""
    q_low = question.lower()
    explicit_observation = bool(re.search(r"chỉ\s+xét", q_low)) and not bool(
        re.search(r"chỉ\s+xét\s+(?:về\s+)?quyết\s+định", q_low)
    )
    negates_decision = bool(
        re.search(
            r"(?:không|chưa)\s+(?:xét|hỏi|đối\s+chiếu|tính|lấy|áp\s+dụng)\s+(?:đến\s+)?"
            r"(?:quyết\s+định|ngày\s+ban\s+hành)"
            r"|bỏ\s+qua\s+quyết\s+định|loại\s+trừ\s+quyết\s+định",
            q_low,
        )
    )
    asks_decision = bool(
        re.search(
            r"quyết\s+định\s+(?:xử\s+phạt\s+)?(?:đã\s+được\s+|đã\s+|được\s+)?(?:ban\s+hành|áp\s+dụng)"
            r"|đối\s+chiếu\s+quyết\s+định|quyết\s+định\s+xử\s+phạt",
            q_low,
        )
    ) and not negates_decision
    observation_cue = bool(
        re.search(
            r"chỉ\s+xét|xét\s+tại|tại\s+ngày|tính\s+đến\s+ngày|mốc\s+quan\s+sát|"
            r"phân\s+loại|với\s+các\s+mốc\s+trên",
            q_low,
        )
    )
    if explicit_observation:
        scope = "classification"
    elif asks_decision:
        scope = "historical_enforcement"
    elif observation_cue:
        scope = "classification"
    else:
        scope = None
    as_of = _extract_as_of_from_question(question) if scope == "classification" else None
    return scope, as_of


COMPARE_FACT_KEYS = {
    "transaction", "has_certificate", "inheritance_procedure_on", "comparison_topic",
    "gift_sequence", "asset_type", "house_built", "request_type", "recorded_area_m2",
    "measured_area_m2", "boundaries_unchanged", "adjacent_boundary_dispute",
    "comparison_scope", "land_type", "recipient_type",
    "recipient_directly_produces_agriculture", "legal_stable_long_term_status_assumed",
    "lawful_transfer_assumed", "land_use_purpose_unchanged_assumed", "asset_ref",
    "role_for_parcel", "request_asset_registration", "planned_land_certificate_exchange",
    "actual_inheritance_division_completed_on", "inheritance_divided_on",
    "court_decision_effective_on", "court_level", "province", "region", "area_m2",
    "other_rice_area_m2", "no_other_rice_land_to_aggregate_assumed", "locality",
}


_EXPLICIT_INTAKE_DATE_RE = re.compile(
    r"(?:tiếp\s+)?nhận\s*(?:hồ\s*sơ\s*)?(?:vào\s*)?ngày\s*\d",
    flags=re.IGNORECASE,
)


def _should_clear_promised_as_accepted(
    facts: Dict[str, Any],
    source_text: str,
) -> bool:
    accepted_on = facts.get("accepted_by_competent_authority_on")
    promised_on = facts.get("promised_result_on")
    return (
        bool(accepted_on)
        and bool(promised_on)
        and accepted_on == promised_on
        and not _EXPLICIT_INTAKE_DATE_RE.search(source_text or "")
    )


# "gửi đơn" is not intake: the text must say an office took the file in
_INTAKE_EVIDENCE_RE = re.compile(
    r"tiếp nhận|thụ lý|biên nhận|phiếu hẹn|giấy hẹn|hẹn trả|được hẹn|hồ sơ đã nhận|"
    r"(?:quận|huyện|xã|phường|sở|cơ quan|văn phòng(?: đăng ký đất đai)?) (?:đã )?nhận(?! được)",
    re.IGNORECASE)


# The chat page sends a follow-up as "Hỏi: <what the system asked> Trả lời: <what the user typed>".
_FOLLOW_UP_RE = re.compile(r"Hỏi:\s*(?P<asked>[^\n]*?)\s*Trả lời:\s*(?P<reply>[^\n]*)")


def _user_statements(situation: str) -> str:
    """Stop the system's own question from being read as a fact the user stated."""
    def rewrite(match):
        asked, reply = match["asked"].lower(), match["reply"].strip()
        word = reply.lower().strip(" .!,")
        if re.search(r"bắt đầu sử dụng|sử dụng (?:đất )?ổn định", asked):
            date = re.fullmatch(rf"(?:(?:từ|vào)\s+)?(?:ngày\s+)?({_DATE_TOKEN})", word)
            return f"Bắt đầu sử dụng đất ổn định từ ngày {date[1]}" if date else reply
        if "đề nghị" in asked and "2024" in asked:
            lead = {"có": "Tôi có", "không": "Tôi không", "chưa": "Tôi không"}.get(word)
            return f"{lead} đề nghị giải quyết theo Luật Đất đai 2024" if lead else reply
        if "được cấp giấy chứng nhận chưa" in asked:
            lead = {"có": "Đã", "rồi": "Đã", "đã": "Đã", "không": "Chưa", "chưa": "Chưa"}.get(word)
            return f"{lead} được cấp Giấy chứng nhận" if lead else reply
        if "tiếp nhận" in asked and "chưa" in asked:
            date = re.fullmatch(rf"(?:(?:từ|vào)\s+)?(?:ngày\s+)?({_DATE_TOKEN})", word)
            if date:
                return f"Cơ quan tiếp nhận hồ sơ ngày {date[1]}"
            first = re.split(r"[ ,.;]+", word)[0]
            lead = {"có": "đã", "rồi": "đã", "đã": "đã", "không": "chưa", "chưa": "chưa"}.get(first)
            return f"Cơ quan có thẩm quyền {lead} tiếp nhận hồ sơ trước mốc chuyển tiếp. {reply}" if lead else reply
        return match[0]  # other replies, such as a bare sanction date, need the question to be read

    return _FOLLOW_UP_RE.sub(rewrite, situation)


def rule_based_route(
    situation: str,
    question: str,
    *,
    case_id: str = "AD-HOC",
) -> Dict[str, Any]:
    """Deterministic Vietnamese rule-based classifier & fact extractor aligned with S04."""
    situation = _user_statements(situation)
    full_text = f"{situation.strip()}\n{question.strip()}".strip()
    full_low = full_text.lower()
    q_low = question.lower()
    sit_low = situation.lower()

    payload: Dict[str, Any] = {
        "case_id": case_id,
        "question": question,
        "intent": "out_of_scope",
        "facts": {},
    }

    # 1. Transition (chuyển tiếp / hồ sơ tiếp nhận trước 01/08/2024 và chưa cấp GCN)
    if _looks_like_transition(situation, question):
        payload["intent"] = "transition"
        purposes: List[str] = []
        if "thủ tục" in q_low:
            purposes.append("procedure")
        if "thẩm quyền" in q_low:
            purposes.append("authority")
        if purposes:
            payload["requested_purposes"] = purposes

        accepted_on = _find_date_near(full_text, r"tiếp nhận\s*(?:hồ sơ\s*)?(?:ngày|vào ngày)?")
        promised_on = _find_date_near(full_text, r"hẹn(?:\s*ghi)?\s*(?:ngày\s*)?trả kết quả|phiếu hẹn")
        # Guard: if accepted_on matched promised_on because intake is near appointment date, clear accepted_on
        if accepted_on and promised_on and accepted_on == promised_on and not _EXPLICIT_INTAKE_DATE_RE.search(full_low):
            accepted_on = None

        issued: Optional[bool] = None
        if re.search(r"đã được cấp giấy chứng nhận|đã cấp giấy chứng nhận", sit_low):
            issued = True
        if re.search(r"chưa được cấp giấy|chưa cấp giấy|vẫn chưa được cấp", full_low):
            issued = False

        requests_2024: Optional[bool] = None
        if re.search(r"không đề nghị.*2024|không yêu cầu.*2024", full_low):
            requests_2024 = False
        elif re.search(r"có đề nghị.*2024|đề nghị (áp dụng|thực hiện|giải quyết).*2024", full_low):
            requests_2024 = True

        facts = {
            "accepted_by_competent_authority_on": accepted_on,
            "transition_date": "2024-08-01",
            "issued_at_transition": issued,
            "requests_law_2024": requests_2024,
        }
        if promised_on:
            facts["promised_result_on"] = promised_on
            # Per contracts/io_schema.md & PILOT-08: an appointment for result before 2024-08-01
            # on the same already-accepted application indicates intake before transition.
            if accepted_on is None and promised_on < "2024-08-01" and "đã được" in sit_low and "tiếp nhận" in sit_low:
                facts["accepted_before_transition"] = True
        stated = re.search(r"(đã|chưa) tiếp nhận hồ sơ trước mốc chuyển tiếp", full_low)
        if stated:  # the user's yes/no to "đã tiếp nhận chưa?"
            facts.update(accepted_by_competent_authority_on=None, accepted_before_transition=stated[1] == "đã")
        payload["facts"] = facts
        return payload

    # 2. Compare (explicitly asks about both 2013 and 2024 laws)
    if _question_requests_comparison(question, situation):
        payload["intent"] = "compare"
        tx = _detect_transaction(full_low)
        facts: Dict[str, Any] = {}
        if tx is not None:
            facts["transaction"] = tx
        has_cert = _detect_has_certificate(full_low)
        if has_cert is not None:
            facts["has_certificate"] = has_cert
        if tx == "inheritance":
            inh_date = _find_date_near(full_text, r"phân chia di sản|thừa kế")
            if inh_date:
                facts["inheritance_procedure_on"] = inh_date
        payload["facts"] = facts
        return payload

    # 3. Sanction (xử phạt vi phạm hành chính)
    if "xử phạt" in full_low or "vi phạm hành chính" in full_low:
        payload["intent"] = "sanction"
        facts = {}
        # Check if it's an unregistered land-change violation vs another violation (e.g., illegal conversion)
        if "đăng ký biến động" in full_low and not ("chuyển" in sit_low and "mục đích" in sit_low):
            tx = _detect_transaction(full_low)
            has_cert = _detect_has_certificate(full_low)
            if tx:
                facts["transaction"] = tx
            if has_cert is not None:
                facts["has_certificate"] = has_cert
            all_dates = _extract_all_dates(full_text)
            start_field = "gift_on" if tx == "gift" else "transfer_on"
            event_date = _find_date_near(full_text, r"tặng cho|chuyển nhượng")
            unreg_date = _find_date_near(full_text, r"đến (?:hết )?ngày|vẫn chưa thực hiện đăng ký|chưa đăng ký")
            decision_date = _find_date_near(full_text, r"quyết định xử phạt|xử lý vụ việc|ngày xử lý")
            if event_date:
                facts[start_field] = event_date
            elif all_dates:
                facts[start_field] = all_dates[0][0]
            if unreg_date:
                facts["unregistered_through_on"] = unreg_date
            elif len(all_dates) >= 2:
                facts["unregistered_through_on"] = all_dates[1][0]
            if decision_date:
                facts["sanction_decision_on"] = decision_date
            scope, as_of = _resolve_sanction_scope(question)
            if scope is not None:
                facts["sanction_scope"] = scope
            if as_of:
                payload["legal_as_of"] = as_of
            # Otherwise leave scope unset so S04 asks sanction_scope (or keeps legacy date behavior).
        else:
            # Other administrative violation (e.g., illegal land-use conversion in PILOT-12)
            facts["violation_type"] = "other_land_violation"
            facts["sanction_scope"] = "classification"
        payload["facts"] = facts
        return payload

    # 3b. Parcel split minimum area (diện tích tối thiểu phần còn lại sau tách thửa)
    if "tách thửa" in full_low or (
        "tách" in full_low and ("diện tích tối thiểu" in full_low or "diện tích còn lại" in full_low)
    ) or "phần còn lại có đạt diện tích tối thiểu" in full_low:
        payload["intent"] = "parcel_split_area"
        facts = {}
        if "cây lâu năm" in full_low:
            facts["land_type"] = "perennial_crop"
        elif "cây hằng năm" in full_low or "cây hàng năm" in full_low:
            facts["land_type"] = "annual_crops"
        elif "trồng lúa" in full_low:
            facts["land_type"] = "rice"
        as_of = _find_date_near(full_text, r"ngày|tại ngày|tính đến")
        if as_of:
            payload["legal_as_of"] = as_of
        payload["facts"] = facts
        return payload

    # 3c. Annual land use plan restriction on new construction
    if "kế hoạch sử dụng đất" in full_low or (
        "quy hoạch" in full_low and ("xây dựng nhà" in full_low or "xây nhà" in full_low)
    ):
        payload["intent"] = "annual_land_use_plan"
        as_of = _find_date_near(full_text, r"ngày|tại ngày|năm")
        if as_of:
            payload["legal_as_of"] = as_of
        payload["facts"] = {}
        return payload

    # 4. Limit (hạn mức giao đất nông nghiệp)
    if "hạn mức" in full_low:
        payload["intent"] = "limit"
        province, region = _detect_province_and_region(full_low)
        land_type: Optional[str] = None
        if "chuyên trồng lúa" in full_low:
            land_type = "specialized_rice"
        elif "trồng lúa" in full_low or "ruộng lúa" in full_low:
            land_type = "rice"
        elif "cây hằng năm" in full_low or "cây hàng năm" in full_low:
            land_type = "annual_crops"

        directly = bool(
            re.search(r"trực tiếp sản xuất nông nghiệp|trực tiếp canh tác", full_low)
        )
        facts = {
            "province": province,
            "region": region,
            "land_type": land_type,
            "directly_produces_agriculture": directly,
        }
        payload["facts"] = facts
        version_id = _detect_law_version_in_question(question)
        if version_id:
            payload["legal_version_id"] = version_id
        return payload

    # 5. Certificate (cấp Giấy chứng nhận lần đầu: giấy đổi đất / đất không giấy tờ)
    if (
        "cấp giấy chứng nhận" in q_low
        or "giấy đổi đất" in full_low
        or "không có giấy tờ" in full_low
    ):
        payload["intent"] = "certificate"
        facts = {}
        if "đổi đất" in full_low or "giấy tờ chuyển nhượng" in q_low:
            facts["certificate_topic"] = "exchange_document_conditions"
            year_match = re.search(r"năm\s*(\d{4})", sit_low)
            if year_match:
                facts["exchange_document_year"] = int(year_match.group(1))
        elif "không có giấy tờ" in full_low:
            facts["has_land_rights_documents"] = False
            use_constraints = _extract_stable_use_constraints(full_text)
            facts["stable_use_start_on"] = use_constraints["start_on"]
            if use_constraints["before_year"] is not None:
                facts["stable_use_started_before_year"] = use_constraints["before_year"]
        payload["facts"] = facts
        version_id = _detect_law_version_in_question(question)
        if version_id:
            payload["legal_version_id"] = version_id
        return payload

    # 6. Registration (loại đăng ký đất đai: lần đầu / biến động)
    if "đăng ký đất đai" in full_low or "đăng ký biến động" in full_low or "đăng ký lần đầu" in full_low:
        payload["intent"] = "registration"
        facts = {}
        has_cert = _detect_has_certificate(full_low)
        tx = _detect_transaction(full_low)
        if has_cert is not None:
            facts["has_certificate"] = has_cert
        if tx is not None:
            facts["transaction"] = tx
        if "đang sử dụng" in full_low:
            facts["land_in_use"] = True
        if "chưa đăng ký" in full_low:
            facts["land_registered"] = False
        elif "đã đăng ký" in full_low:
            facts["land_registered"] = True
        payload["facts"] = facts
        version_id = _detect_law_version_in_question(question)
        if version_id:
            payload["legal_version_id"] = version_id
        return payload

    return payload


def _intent_normalization_reason(
    original: Optional[str],
    final: Optional[str],
    question: str,
    situation: str,
) -> Optional[str]:
    if original == final:
        return None
    if final == "compare" and _question_requests_comparison(question, situation):
        return (
            f"Question explicitly asks to compare Law 2013 and Law 2024; "
            f"normalized intent {original!r} -> 'compare'."
        )
    if original == "compare" and not _question_requests_comparison(question, situation):
        return (
            f"Question does not ask for a two-law comparison; "
            f"normalized intent 'compare' -> {final!r}."
        )
    if final == "out_of_scope":
        return f"Invalid intent {original!r} normalized to 'out_of_scope'."
    return f"Normalized intent {original!r} -> {final!r}."


def _drop_contradictory_facts(
    payload: Dict[str, Any], notes: Optional[List[Dict[str, Any]]] = None
) -> None:
    """Bỏ dữ kiện router thêm vào làm S04 từ chối cả ca (mâu thuẫn hoặc lạc nhánh)."""
    facts = payload["facts"]
    drop: List[str] = []
    if facts.get("has_certificate") is True and facts.get("land_registered") is False:
        drop.append("land_registered")  # đã có GCN thì đất đã đăng ký
    if facts.get("transition_topic") == "signed_uncollected":
        drop += [key for key in (
            "accepted_by_competent_authority_on", "accepted_before_transition",
            "issued_at_transition", "requests_law_2024", "question_covers_both_branches",
        ) if facts.get(key) is not None]
        payload.pop("requested_purposes", None)
    for key in drop:
        if notes is not None:
            notes.append({"field": key, "action": "dropped_contradictory_fact", "source_text": facts.get(key)})
        del facts[key]


def _normalize_routed_payload(
    raw: Dict[str, Any],
    *,
    case_id: str,
    question: str,
    situation: str = "",
    normalization_notes: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Ensure the routed payload strictly satisfies S04 envelope requirements."""
    situation = _user_statements(situation)
    intent = raw.get("intent")
    if intent not in VALID_INTENTS:
        intent = "out_of_scope"
    raw_facts = raw.get("facts")
    if not isinstance(raw_facts, dict):
        raw_facts = {}
    # Keep only explicitly populated facts so absent fields don't trigger `"field" in facts` checks
    facts: Dict[str, Any] = {k: v for k, v in raw_facts.items() if v is not None}
    outer_version = raw.get("legal_version_id")
    outer_as_of = raw.get("legal_as_of")
    requested_purposes = raw.get("requested_purposes")

    wants_compare = _question_requests_comparison(question, situation)
    if wants_compare and intent != "compare":
        rule_payload = rule_based_route(situation, question, case_id=case_id)
        if rule_payload.get("intent") == "compare":
            merged = {k: v for k, v in facts.items() if k in COMPARE_FACT_KEYS}
            for key, value in (rule_payload.get("facts") or {}).items():
                if value is not None:
                    merged[key] = value
            intent = "compare"
            facts = merged
            outer_version = None
            outer_as_of = None
            requested_purposes = None
    elif intent == "compare" and not wants_compare:
        rule_payload = rule_based_route(situation, question, case_id=case_id)
        rule_intent = rule_payload.get("intent")
        if rule_intent in VALID_INTENTS and rule_intent not in ("compare", "out_of_scope"):
            intent = rule_intent
            facts = {k: v for k, v in (rule_payload.get("facts") or {}).items() if v is not None}
            outer_version = rule_payload.get("legal_version_id")
            outer_as_of = rule_payload.get("legal_as_of")
            requested_purposes = rule_payload.get("requested_purposes")

    if intent == "sanction" and facts.get("transaction") in ("gift", "transfer"):
        scope, as_of = _resolve_sanction_scope(question)
        if scope is not None:
            facts["sanction_scope"] = scope
        if scope == "classification" and as_of:
            outer_as_of = as_of

    if intent == "certificate" and (
        facts.get("has_land_rights_documents") is False
        or "stable_use_start_on" in raw_facts
        or "stable_use_started_before_year" in raw_facts
    ):
        source_text = f"{situation}\n{question}".strip()
        notes = _normalize_certificate_use_facts(facts, source_text)
        if normalization_notes is not None:
            normalization_notes.extend(notes)

    payload: Dict[str, Any] = {
        "case_id": case_id,
        "question": question,
        "intent": intent,
        "facts": facts,
    }
    if outer_version is not None:
        payload["legal_version_id"] = outer_version
    if outer_as_of is not None:
        payload["legal_as_of"] = outer_as_of
    if intent == "transition" and requested_purposes:
        purposes = [p for p in requested_purposes if p in ("procedure", "authority")]
        if purposes:
            payload["requested_purposes"] = list(dict.fromkeys(purposes))

    # For transition, keep required keys present. issued_at_transition stays None when the
    # text does not say whether a certificate was issued at the transition date; the pipeline
    # asks for it instead of inferring False.
    if intent == "transition":
        facts.setdefault("accepted_by_competent_authority_on", None)
        facts.setdefault("transition_date", "2024-08-01")
        facts.setdefault("issued_at_transition", None)
        facts.setdefault("requests_law_2024", None)
        combined_text = f"{situation}\n{question}"
        claimed = [k for k in ("accepted_before_transition", "accepted_by_competent_authority_on") if facts.get(k)]
        if claimed and not _INTAKE_EVIDENCE_RE.search(combined_text):
            for key in claimed:
                facts[key] = None
                if normalization_notes is not None:
                    normalization_notes.append({
                        "field": key,
                        "action": "cleared_unsourced_intake",
                        "source": "situation/question text",
                        "reason": "Đề không nói cơ quan đã tiếp nhận hồ sơ; gửi đơn chưa phải là được tiếp nhận.",
                    })
        if _should_clear_promised_as_accepted(facts, combined_text):
            promised_on = facts.get("promised_result_on")
            facts["accepted_by_competent_authority_on"] = None
            if normalization_notes is not None:
                normalization_notes.append({
                    "field": "accepted_by_competent_authority_on",
                    "action": "cleared_promised_date_as_accepted",
                    "source": "situation/question text",
                    "source_text": promised_on,
                    "reason": "Ngày hẹn trả kết quả không phải ngày tiếp nhận thực tế khi đề không nêu ngày tiếp nhận.",
                })
            sit_low = situation.lower()
            if (
                promised_on
                and promised_on < facts["transition_date"]
                and "đã được" in sit_low
                and "tiếp nhận" in sit_low
            ):
                facts.setdefault("accepted_before_transition", True)
    elif intent == "certificate" and facts.get("has_land_rights_documents") is False:
        facts.setdefault("stable_use_start_on", None)

    _drop_contradictory_facts(payload, normalization_notes)
    return payload


def classify_and_extract(
    situation: str,
    question: str,
    *,
    case_id: str = "AD-HOC",
    llm_client: Optional[BaseLLMClient] = None,
    use_llm: bool = True,
    fallback_to_rules: bool = True,
) -> Dict[str, Any]:
    """T02 entry point: classify intent and extract S04-ready structured facts."""
    user_prompt = (
        f"situation: {situation.strip()}\n"
        f"question: {question.strip()}\n"
        "Hãy phân loại intent và trích xuất facts theo đúng schema JSON."
    )

    if use_llm and llm_client is not None:
        try:
            raw = llm_client.generate_json(
                system_instruction=ROUTER_SYSTEM_INSTRUCTION,
                user_prompt=user_prompt,
                schema=ROUTER_JSON_SCHEMA,
                temperature=0.0,
            )
            raw_intent = raw.get("intent")
            fact_notes: List[Dict[str, Any]] = []
            payload = _normalize_routed_payload(
                raw,
                case_id=case_id,
                question=question,
                situation=situation,
                normalization_notes=fact_notes,
            )
            return {
                "payload": payload,
                "router_source": "llm",
                "model": getattr(llm_client, "model", None),
                "intent_original": raw_intent,
                "intent_final": payload.get("intent"),
                "intent_normalization_reason": _intent_normalization_reason(
                    raw_intent, payload.get("intent"), question, situation
                ),
                "fact_normalization": fact_notes,
                "missing_fact_hints": raw.get("missing_fact_hints", []),
                "reasoning": raw.get("reasoning", ""),
                "error": None,
            }
        except LLMServiceError as exc:
            if not fallback_to_rules:
                return {
                    "payload": None,
                    "router_source": "llm_error",
                    "model": getattr(llm_client, "model", None),
                    "intent_original": None,
                    "intent_final": None,
                    "intent_normalization_reason": None,
                    "fact_normalization": [],
                    "missing_fact_hints": [],
                    "reasoning": "",
                    "error": str(exc),
                }
            fallback_payload = rule_based_route(situation, question, case_id=case_id)
            return {
                "payload": fallback_payload,
                "router_source": "rule_fallback",
                "model": getattr(llm_client, "model", None),
                "intent_original": fallback_payload.get("intent"),
                "intent_final": fallback_payload.get("intent"),
                "intent_normalization_reason": None,
                "fact_normalization": [],
                "missing_fact_hints": [],
                "reasoning": f"LLM router fallback due to: {exc}",
                "error": str(exc),
            }

    payload = rule_based_route(situation, question, case_id=case_id)
    return {
        "payload": payload,
        "router_source": "rule_based",
        "model": None,
        "intent_original": payload.get("intent"),
        "intent_final": payload.get("intent"),
        "intent_normalization_reason": None,
        "fact_normalization": [],
        "missing_fact_hints": [],
        "reasoning": "Deterministic rule-based routing.",
        "error": None,
    }
