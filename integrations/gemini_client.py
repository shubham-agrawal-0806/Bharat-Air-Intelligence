"""
integrations/gemini_client.py
Google Gemini generative AI client for Bharat Air Intelligence.
Uses google-generativeai SDK (the available version on this environment).
"""

import logging
import time
import warnings
from typing import Any, Dict, Optional

# Suppress deprecation warning from google-generativeai
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    try:
        import google.generativeai as genai
        _GENAI_AVAILABLE = True
    except ImportError:
        _GENAI_AVAILABLE = False

from config.settings import GEMINI_API_KEY, GEMINI_MODEL, GEMINI_TIMEOUT, GEMINI_MAX_OUTPUT_TOKENS, masked_key
from utils.date_utils import utcnow_naive, format_dt

logger = logging.getLogger("api.gemini")


class GeminiStatus:
    """Holds the result of a Gemini health check."""
    def __init__(self):
        self.connected: bool = False
        self.authenticated: bool = False
        self.model_name: str = GEMINI_MODEL
        self.checked_at = None
        self.error_message: str = ""
        self.response_time_ms: float = 0.0
        self.api_key_masked: str = masked_key(GEMINI_API_KEY)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "connected": self.connected,
            "authenticated": self.authenticated,
            "model_name": self.model_name,
            "checked_at": format_dt(self.checked_at),
            "error_message": self.error_message,
            "response_time_ms": round(self.response_time_ms, 1),
            "api_key_masked": self.api_key_masked,
        }


class GeminiClient:
    """
    Wrapper around google-generativeai for Bharat Air Intelligence.
    Provides context-aware prompting, timeout handling, and safe fallbacks.
    """

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or GEMINI_API_KEY
        self.model_name = model or GEMINI_MODEL
        self._client = None   # holds the genai.GenerativeModel instance

        if not _GENAI_AVAILABLE:
            logger.error("google-generativeai package not installed. Run: pip install google-generativeai")
            return

        if self.api_key:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    genai.configure(api_key=self.api_key)
                    self._client = genai.GenerativeModel(
                        self.model_name,
                        generation_config=genai.types.GenerationConfig(
                            max_output_tokens=GEMINI_MAX_OUTPUT_TOKENS,
                            temperature=0.3,
                        ),
                        system_instruction=None,
                    )
                logger.info(
                    "Gemini client initialised (model=%s, key=%s)",
                    self.model_name,
                    masked_key(self.api_key),
                )
            except Exception as exc:
                logger.error("Gemini client initialisation failed: %s", exc)
                self._client = None
        else:
            logger.warning("GEMINI_API_KEY not configured — Gemini features disabled.")

    # ── Health Check ──────────────────────────────────────────────────────────

    def health_check(self) -> GeminiStatus:
        status = GeminiStatus()
        status.checked_at = utcnow_naive()

        if not self._client:
            status.error_message = (
                "Gemini API key not configured. Set GEMINI_API_KEY in .env."
            )
            return status

        t0 = time.time()
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                response = self._client.generate_content("Reply with exactly one word: operational")
            elapsed = (time.time() - t0) * 1000
            status.connected = True
            status.authenticated = True
            status.response_time_ms = elapsed
        except Exception as exc:
            status.error_message = self._classify_error(exc)
            status.connected = True  # We reached Google; auth/quota issue

        return status

    # ── Core Generation ───────────────────────────────────────────────────────

    def generate(
        self,
        prompt: str,
        context: str = "",
        system_instruction: str = "",
    ) -> str:
        """
        Generate a Gemini response.  Returns the text string or an error message.
        Never raises — always returns a safe string.
        """
        if not self._client:
            return (
                "⚠️ Gemini AI is not configured. "
                "Please set GEMINI_API_KEY in your .env file to enable the AI assistant."
            )

        if not prompt.strip():
            return "Please enter a question."

        # Compose the full prompt with context
        full_prompt = self._build_prompt(prompt, context, system_instruction)

        t0 = time.time()
        for attempt in range(3):
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    response = self._client.generate_content(full_prompt)
                elapsed = (time.time() - t0) * 1000
                logger.info(
                    "Gemini response generated in %.0fms (attempt %s)",
                    elapsed, attempt + 1,
                )
                # Extract text
                if response.text:
                    return response.text.strip()
                return "Gemini returned an empty response. Please try again."

            except Exception as exc:
                err_msg = self._classify_error(exc)
                if "quota" in str(exc).lower() or "429" in str(exc):
                    wait = 10 * (2 ** attempt)
                    logger.warning("Gemini rate limit — waiting %ss", wait)
                    time.sleep(wait)
                    continue
                if attempt == 2:
                    logger.error("Gemini generation failed after 3 attempts: %s", exc)
                    return f"⚠️ AI assistant temporarily unavailable: {err_msg}"
                time.sleep(2 ** attempt)

        return "⚠️ AI assistant did not respond after multiple attempts. Please try again later."

    # ── Prompt Builder ────────────────────────────────────────────────────────

    @staticmethod
    def _build_prompt(prompt: str, context: str, system_instruction: str) -> str:
        parts = []
        if system_instruction:
            parts.append(f"[System Instructions]\n{system_instruction}\n")
        if context:
            parts.append(f"[Air Quality Data Context]\n{context}\n")
        parts.append(f"[User Question]\n{prompt}")
        return "\n\n".join(parts)

    # ── Error Classifier ──────────────────────────────────────────────────────

    @staticmethod
    def _classify_error(exc: Exception) -> str:
        msg = str(exc).lower()
        if "api_key" in msg or "invalid" in msg or "403" in msg:
            return "Invalid Gemini API key. Please verify GEMINI_API_KEY in .env."
        if "quota" in msg or "429" in msg or "rate" in msg:
            return "Gemini quota exceeded. Please wait and try again."
        if "timeout" in msg:
            return "Gemini request timed out. Check your internet connection."
        if "not found" in msg or "404" in msg:
            return "Gemini model not found. Check GEMINI_MODEL in .env."
        return f"Gemini error: {exc}"
