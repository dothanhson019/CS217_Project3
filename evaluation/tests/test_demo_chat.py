import unittest
from types import SimpleNamespace

from demo.app import chat_answer


class ChatModeTests(unittest.TestCase):
    def test_modes_route_to_pipeline_or_basic_rag(self):
        hit = {"clause_id": "X", "score": 1.0, "article": 1, "clause": 1, "point": None,
               "citation": {"document_number": "n"}, "verbatim_text": "v"}
        retriever = SimpleNamespace(
            retrieve=lambda query, top_k: [hit],
            index=SimpleNamespace(manifest={}),
            corpus=SimpleNamespace(format_citation=lambda cid: {"clause_id": cid}),
        )
        pipeline = SimpleNamespace(
            run=lambda **case: {"from": "H"}, retriever=retriever,
            llm_client=SimpleNamespace(model="m", generate_text=lambda **kwargs: "trả lời [X]"),
        )
        case = {"case_id": "c", "situation": "s", "question": "q"}
        self.assertEqual(chat_answer(pipeline, case, "H"), {"from": "H"})
        basic = chat_answer(pipeline, case, "R")
        self.assertEqual((basic["answer_text"], basic["citations"]), ("trả lời [X]", [{"clause_id": "X"}]))


if __name__ == "__main__":
    unittest.main()
