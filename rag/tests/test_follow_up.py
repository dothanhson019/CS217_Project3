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


if __name__ == "__main__":
    unittest.main()
