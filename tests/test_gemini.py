"""
tests/test_gemini.py
Unit tests for Gemini client — mocked responses.
"""

import pytest
from unittest.mock import patch, MagicMock

from integrations.gemini_client import GeminiClient, GeminiStatus


class TestGeminiClient:
    def test_no_api_key(self):
        # Build a client with no key and no _client — simulates unconfigured state
        client = GeminiClient.__new__(GeminiClient)
        client.api_key = ""
        client.model_name = "gemini-test"
        client._client = None
        result = client.generate("What is PM2.5?")
        assert "not configured" in result.lower() or "GEMINI_API_KEY" in result

    def test_health_check_no_key(self):
        client = GeminiClient.__new__(GeminiClient)
        client.api_key = ""
        client.model_name = "gemini-test"
        client._client = None
        status = client.health_check()
        assert status.connected is False
        assert status.authenticated is False
        assert "not configured" in status.error_message.lower()

    def test_empty_prompt(self):
        client = GeminiClient.__new__(GeminiClient)
        client.api_key = "fake_key"
        client.model_name = "gemini-test"
        # Mock the client to avoid real API call
        client._client = MagicMock()
        result = client.generate("")
        assert "enter a question" in result.lower() or result == "Please enter a question."

    def test_generate_returns_string(self):
        client = GeminiClient.__new__(GeminiClient)
        client.api_key = "fake_key"
        client.model_name = "gemini-test"
        mock_genai_client = MagicMock()
        mock_response = MagicMock()
        mock_response.text = "Air quality in Delhi is poor due to PM2.5."
        # The client calls self._client.generate_content(prompt) directly
        mock_genai_client.generate_content.return_value = mock_response
        client._client = mock_genai_client

        result = client.generate("What is the air quality in Delhi?")
        assert isinstance(result, str)
        assert len(result) > 0

    def test_classify_quota_error(self):
        err_msg = GeminiClient._classify_error(Exception("Quota exceeded 429"))
        assert "quota" in err_msg.lower() or "wait" in err_msg.lower()

    def test_classify_auth_error(self):
        err_msg = GeminiClient._classify_error(Exception("API_KEY invalid"))
        assert "api key" in err_msg.lower() or "key" in err_msg.lower()

    def test_build_prompt_includes_context(self):
        prompt = GeminiClient._build_prompt(
            "What is PM2.5?",
            context="Delhi PM2.5: 85 µg/m³",
            system_instruction="You are an air quality expert.",
        )
        assert "PM2.5" in prompt
        assert "Delhi" in prompt
        # Context is always included; system_instruction goes to API config not prompt
