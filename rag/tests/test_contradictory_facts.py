import unittest

from legal.service import prepare_case
from rag.router import _normalize_routed_payload


def route(intent, facts, **extra):
    return _normalize_routed_payload(
        {"intent": intent, "facts": facts, **extra}, case_id="T", question="Hỏi?", situation="Tình huống."
    )


class ContradictoryFactsTests(unittest.TestCase):
    def test_certificate_implies_registered(self):
        payload = route("registration", {"has_certificate": True, "land_registered": False})
        self.assertNotIn("land_registered", payload["facts"])
        prepare_case(payload)

    def test_signed_uncollected_drops_pending_application_facts(self):
        payload = route("transition", {
            "transition_topic": "signed_uncollected", "certificate_signed_before_transition": True,
            "issued_at_transition": False, "requests_law_2024": True,
        }, requested_purposes=["procedure"])
        self.assertIsNone(payload["facts"].get("requests_law_2024"))
        self.assertNotIn("requested_purposes", payload)
        self.assertEqual(prepare_case(payload)[1], "transition.signed_uncollected")

    def test_consistent_facts_untouched(self):
        payload = route("registration", {"has_certificate": False, "land_registered": False})
        self.assertIs(payload["facts"]["land_registered"], False)


if __name__ == "__main__":
    unittest.main()
