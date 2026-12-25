import unittest

from rag.judge import gather_hits, judge, unsupported_articles
from rag.llm import LLMServiceError
from rag.retriever import ClauseRetriever


class Fake:
    model = "fake"

    def __init__(self, *replies):
        self.replies = list(replies)

    def generate_json(self, **kwargs):
        return self.replies.pop(0)


def reply(state, text):
    return {"analysis": "", "state": state, "answer_text": text}


class JudgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tempfile import TemporaryDirectory
        cls.retriever = ClauseRetriever(index_dir=TemporaryDirectory().name, auto_build_lexical=True,
                                        retrieval_backend="lexical")
        cls.corpus = cls.retriever.corpus

    def run_judge(self, *replies):
        return judge(situation="s", question="q", legal_result={"state": "no_evidence"},
                     ids=["L24-D131-K1"], corpus=self.corpus, llm_client=Fake(*replies))

    def test_named_article_is_fetched(self):
        ids = gather_hits(self.retriever, "", "Điều 138 quy định gì?", {})
        self.assertLessEqual({"L24-D138-K1", "L24-D138-K2"}, set(ids))

    def test_invented_citation_is_repaired_then_rejected(self):
        good = reply("answer", "Bắt buộc, theo Điều 131 [L24-D131-K1].")
        bad = reply("answer", "Theo [L24-D999-K1].")
        self.assertEqual(self.run_judge(bad, good)["synthesis_source"], "llm_judge_repaired")
        with self.assertRaises(LLMServiceError):
            self.run_judge(bad, bad)

    def test_invented_article_number_is_caught(self):
        self.assertEqual(unsupported_articles("Theo Điều 999.", ["L24-D131-K1"], self.corpus, ""), ["999"])

    def test_no_evidence_drops_citations(self):
        out = self.run_judge(reply("no_evidence", "Chưa đủ căn cứ [L24-D131-K1]."))
        self.assertEqual(out["citations"], [])

    def test_unaccented_answer_is_rewritten_once(self):
        bare = reply("answer", "Gia dinh phai dang ky bien dong dat dai [L24-D131-K1].")
        full = reply("answer", "Gia đình phải đăng ký biến động đất đai [L24-D131-K1].")
        self.assertEqual(self.run_judge(bare, full)["answer_text"], full["answer_text"])
        # a second unaccented answer is kept rather than dropping to the rule template
        self.assertEqual(self.run_judge(bare, bare)["answer_text"], bare["answer_text"])

    def test_agreeing_judge_keeps_rule_sources(self):
        from rag.pipeline import LegalRAGPipeline

        pipeline = LegalRAGPipeline(retriever=self.retriever, use_llm=False)
        pipeline.llm_client = Fake(reply("answer", "Theo [L24-D256-K2]."))
        rules = {"state": "answer", "evidence_ids": ["L43_2024-D1-K2", "L24-D256-K2"]}
        synthesis, _, merged, _ = pipeline._run_judge("s", "q", rules, {})
        self.assertEqual(merged["evidence_ids"], ["L43_2024-D1-K2", "L24-D256-K2"])
        self.assertEqual(len(synthesis["citations"]), 2)


if __name__ == "__main__":
    unittest.main()
