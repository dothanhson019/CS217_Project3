import unittest

from rag.router import _normalize_routed_payload, rule_based_route

LAND = "Gia đình khai hoang thửa đất, làm nhà ở từ trước năm 1982, không có giấy tờ, xin cấp Giấy chứng nhận."
ASKED_USE = ("Gia đình bắt đầu sử dụng ổn định thửa đất trước ngày 18/12/1980 "
             "hay trong khoảng từ ngày 18/12/1980 đến trước năm 1982?")
USE_QUESTION = "Gia đình thuộc nhóm thời điểm sử dụng đất nào?"
FILE = "Hồ sơ cấp Giấy chứng nhận đã được tiếp nhận tại quận, phiếu hẹn ghi ngày trả kết quả 03/07/2024."
FILE_QUESTION = "Hồ sơ được giải quyết thủ tục theo luật nào và thẩm quyền theo luật nào?"


def follow_up(base, asked, reply):
    return f"{base}\\nHỏi: {asked} Trả lời: {reply}"


class FollowUpReplyTests(unittest.TestCase):
    def test_use_start_date_comes_from_the_reply_not_the_question(self):
        for reply in ("Gia đình tôi bắt đầu sử dụng đất ổn định từ ngày 01/01/1979.",
                      "01/01/1979", "Từ ngày 01/01/1979."):
            situation = follow_up(LAND, ASKED_USE, reply)
            routed = rule_based_route(situation, USE_QUESTION)
            self.assertEqual(routed["facts"]["stable_use_start_on"], "1979-01-01", reply)
            llm = _normalize_routed_payload(
                {"intent": "certificate",
                 "facts": {"has_land_rights_documents": False, "stable_use_start_on": "1979-01-01"}},
                case_id="c", question=USE_QUESTION, situation=situation)
            self.assertEqual(llm["facts"]["stable_use_start_on"], "1979-01-01", reply)

    def test_yes_no_reply_is_not_read_from_the_question(self):
        asked_2024 = "Người sử dụng đất có đề nghị giải quyết hồ sơ theo Luật Đất đai 2024 hay không?"
        asked_issued = "Tại ngày 01/08/2024, hồ sơ này đã được cấp Giấy chứng nhận chưa?"
        for asked, reply, key, expected in (
                (asked_2024, "Không", "requests_law_2024", False),
                (asked_2024, "Có.", "requests_law_2024", True),
                (asked_issued, "Chưa", "issued_at_transition", False),
                (asked_issued, "Rồi", "issued_at_transition", True)):
            facts = rule_based_route(follow_up(FILE, asked, reply), FILE_QUESTION)["facts"]
            self.assertIs(facts[key], expected, reply)

    def test_sending_an_application_is_not_intake(self):
        claimed = {"intent": "transition", "facts": {
            "accepted_before_transition": True, "issued_at_transition": False,
            "application_type": "certificate_issuance"}}
        sent = "Tôi đã nộp đơn xin cấp Giấy chứng nhận hồi tháng 6/2024 và đến nay chưa có kết quả."
        question = "Hồ sơ của tôi có được làm theo thủ tục cũ không?"
        asked = ("Cơ quan có thẩm quyền đã tiếp nhận chính hồ sơ xin cấp Giấy chứng nhận này "
                 "trước ngày 01/08/2024 chưa?")

        def intake(situation):
            facts = _normalize_routed_payload(
                claimed, case_id="c", question=question, situation=situation)["facts"]
            return facts.get("accepted_before_transition")

        self.assertIsNone(intake(sent))
        for text in (FILE, "Quận nhận hồ sơ và xin ý kiến Sở từ năm 2018.",
                     "Tôi nộp hồ sơ tháng 5/2023 và được hẹn tháng 7/2023.",
                     follow_up(sent, asked, "Rồi")):
            self.assertIs(intake(text), True, text)
        for reply, expected in (("Rồi", True), ("Có, ngày 10/07/2024.", True), ("Chưa", False)):
            facts = rule_based_route(follow_up(sent, asked, reply), FILE_QUESTION)["facts"]
            self.assertIs(facts.get("accepted_before_transition"), expected, reply)


if __name__ == "__main__":
    unittest.main()
