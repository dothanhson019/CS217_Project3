import threading
import unittest
from types import SimpleNamespace

from rag.llm import GeminiLLMClient, LLMServiceError


class HardTimeoutTests(unittest.TestCase):
    def test_hung_call_becomes_service_error(self):
        client = GeminiLLMClient(api_key="x", timeout_seconds=0.05)
        client.hard_timeout_grace = 0
        client._client = SimpleNamespace(
            interactions=SimpleNamespace(create=lambda **kwargs: threading.Event().wait(5)))
        with self.assertRaises(LLMServiceError):
            client.generate_text(system_instruction="s", user_prompt="u")


if __name__ == "__main__":
    unittest.main()
