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

    def test_only_server_errors_are_retried_once(self):
        def calls_made(status):
            calls = []

            def create(**kwargs):
                calls.append(1)
                error = RuntimeError(str(status))
                error.status_code = status
                raise error

            client = GeminiLLMClient(api_key="x")
            client.transient_retry_delay = 0
            client._client = SimpleNamespace(interactions=SimpleNamespace(create=create))
            with self.assertRaises(LLMServiceError):
                client.generate_text(system_instruction="s", user_prompt="u")
            return len(calls)

        self.assertEqual((calls_made(503), calls_made(429)), (2, 1))


if __name__ == "__main__":
    unittest.main()
