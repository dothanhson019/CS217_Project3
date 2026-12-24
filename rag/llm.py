"""Gemini Interactions API client wrapper with clean error separation."""

from __future__ import annotations

import json
import os
import re
import threading
import time
from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


class LLMServiceError(Exception):
    """Raised when an LLM API call fails (maps to state='error', error_type='service_call')."""


class BaseLLMClient(ABC):
    """Abstract LLM client interface (enables deterministic mocking in tests)."""

    model: str

    @abstractmethod
    def generate_text(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        temperature: float = 0.0,
    ) -> str:
        raise NotImplementedError

    @abstractmethod
    def generate_json(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        schema: Dict[str, Any],
        temperature: float = 0.0,
    ) -> Dict[str, Any]:
        raise NotImplementedError


class GeminiLLMClient(BaseLLMClient):
    """Google Gemini client using the current google-genai Interactions API."""

    hard_timeout_grace = 30.0
    transient_retry_delay = 3.0

    def __init__(
        self,
        *,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        temperature: float = 0.0,
        max_output_tokens: int = 2048,
        timeout_seconds: float = 120.0,
    ) -> None:
        self.model = model or os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
        self.api_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        self.default_temperature = float(temperature)
        self.max_output_tokens = int(max_output_tokens)
        self.timeout_seconds = float(timeout_seconds)
        self._client = None

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _get_client(self):
        if self._client is not None:
            return self._client
        if not self.api_key:
            raise LLMServiceError(
                "Missing GEMINI_API_KEY (or GOOGLE_API_KEY) environment variable."
            )
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise LLMServiceError(
                "google-genai SDK is not installed. Run: pip install -U google-genai"
            ) from exc
        # One attempt only: the SDK otherwise sleeps for a 429 retry-after (hours on a spent daily quota).
        retry = types.HttpRetryOptions(attempts=1)
        force_ipv4 = os.getenv("GEMINI_FORCE_IPV4", "1").strip().lower() not in ("0", "false", "no")
        if force_ipv4:
            try:
                import httpx2

                http_options = types.HttpOptions(
                    retry_options=retry,
                    httpx_client=httpx2.Client(
                        transport=httpx2.HTTPTransport(local_address="0.0.0.0"),
                        timeout=self.timeout_seconds,
                    )
                )
                self._client = genai.Client(api_key=self.api_key, http_options=http_options)
                return self._client
            except ImportError:
                pass
            try:
                import httpx

                http_options = types.HttpOptions(
                    retry_options=retry,
                    httpx_client=httpx.Client(
                        transport=httpx.HTTPTransport(local_address="0.0.0.0"),
                        timeout=self.timeout_seconds,
                    )
                )
                self._client = genai.Client(api_key=self.api_key, http_options=http_options)
                return self._client
            except ImportError:
                pass
        self._client = genai.Client(api_key=self.api_key, http_options=types.HttpOptions(retry_options=retry))
        return self._client

    def _create(self, client, **kwargs):
        try:
            return self._create_once(client, **kwargs)
        except LLMServiceError:
            raise
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            # The per-minute limit says "retry in 7s"; a spent daily quota says hours and must fail fast.
            wait = re.search(r"retry in (\d+(?:\.\d+)?)s\b", str(exc)) if status == 429 else None
            if wait and float(wait[1]) <= 60:
                time.sleep(float(wait[1]) + 1)
            elif status in (500, 502, 503, 504):
                time.sleep(self.transient_retry_delay)  # "high demand" errors usually clear at once
            else:
                raise
            return self._create_once(client, **kwargs)

    def _create_once(self, client, **kwargs):
        # The SDK has hung on a CLOSE_WAIT socket despite `timeout`, so enforce a deadline from outside.
        box = []

        def work():
            try:
                box.append((client.interactions.create(**kwargs), None))
            except Exception as exc:
                box.append((None, exc))

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        deadline = self.timeout_seconds + self.hard_timeout_grace
        thread.join(deadline)
        if not box:
            self._client = None  # do not reuse the stuck connection pool
            raise LLMServiceError(f"Gemini did not respond within {deadline:.0f}s.")
        result, error = box[0]
        if error is not None:
            raise error
        return result

    def generate_text(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        temperature: Optional[float] = None,
    ) -> str:
        client = self._get_client()
        temp = self.default_temperature if temperature is None else float(temperature)
        try:
            interaction = self._create(
                client,
                model=self.model,
                system_instruction=system_instruction,
                input=user_prompt,
                generation_config={
                    "temperature": temp,
                    "max_output_tokens": self.max_output_tokens,
                },
                store=False,
                timeout=self.timeout_seconds,
            )
            text = interaction.output_text
            if not text:
                raise LLMServiceError("Gemini returned an empty response.")
            return text.strip()
        except LLMServiceError:
            raise
        except Exception as exc:
            raise LLMServiceError(f"Gemini API call failed: {exc}") from exc

    def generate_json(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        schema: Dict[str, Any],
        temperature: Optional[float] = None,
    ) -> Dict[str, Any]:
        client = self._get_client()
        temp = self.default_temperature if temperature is None else float(temperature)
        try:
            interaction = self._create(
                client,
                model=self.model,
                system_instruction=system_instruction,
                input=user_prompt,
                generation_config={
                    "temperature": temp,
                    "max_output_tokens": self.max_output_tokens,
                },
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": schema,
                },
                store=False,
                timeout=self.timeout_seconds,
            )
            text = interaction.output_text
            if not text:
                raise LLMServiceError("Gemini returned an empty JSON response.")
            parsed = json.loads(text)
            if not isinstance(parsed, dict):
                raise LLMServiceError("Expected a JSON object from Gemini structured output.")
            return parsed
        except LLMServiceError:
            raise
        except Exception as exc:
            raise LLMServiceError(f"Gemini structured JSON call failed: {exc}") from exc


def build_llm_client(config: Dict[str, Any]) -> GeminiLLMClient:
    llm_cfg = config.get("llm", {})
    return GeminiLLMClient(
        model=os.getenv("GEMINI_MODEL") or llm_cfg.get("model", "gemini-3.5-flash-lite"),
        temperature=float(llm_cfg.get("temperature", 0.0)),
        max_output_tokens=int(llm_cfg.get("max_output_tokens", 2048)),
        timeout_seconds=float(llm_cfg.get("timeout_seconds", 120.0)),
    )
