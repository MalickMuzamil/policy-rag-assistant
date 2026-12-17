"""LLM adapter — Portkey AI Gateway.

All LLM calls are routed through the Portkey gateway. No direct OpenAI or
Anthropic SDK is used. The gateway URL and model are configured via .env.

Required env vars (set in .env):
  PORTKEY_API_KEY   — your Portkey API key
  PORTKEY_BASE_URL  — gateway base URL
  PORTKEY_MODEL     — virtual model identifier on the gateway

Optional env vars (defaults shown):
  LLM_TEMPERATURE   — 0.0  (non-negotiable for factual policy Q&A)
  LLM_MAX_TOKENS    — 1024
"""
import logging
import os

logger = logging.getLogger(__name__)

PORTKEY_BASE_URL = os.getenv("PORTKEY_BASE_URL", "")
PORTKEY_MODEL    = os.getenv("PORTKEY_MODEL",    "@dsvertex/anthropic.claude-haiku-5-5")
LLM_TEMPERATURE  = float(os.getenv("LLM_TEMPERATURE", "0.0"))
LLM_MAX_TOKENS   = int(os.getenv("LLM_MAX_TOKENS", "1024"))

_client = None   # singleton — constructed at most once per process


def _get_client():
    global _client
    if _client is None:
        try:
            from portkey_ai import Portkey
        except ImportError as exc:
            raise ImportError("Run: pip install portkey-ai") from exc

        api_key = os.getenv("PORTKEY_API_KEY", "")
        if not api_key:
            raise EnvironmentError(
                "PORTKEY_API_KEY is not set. "
                "Add it to your .env file and try again."
            )

        _client = Portkey(
            base_url=PORTKEY_BASE_URL,
            api_key=api_key,
        )
        logger.debug(
            "Portkey client ready (base_url=%s  model=%s)",
            PORTKEY_BASE_URL, PORTKEY_MODEL,
        )
    return _client


def call_llm(system: str, user: str) -> str:
    """Call the LLM via Portkey gateway. Returns assistant response text."""
    client = _get_client()

    response = client.chat.completions.create(
        model=PORTKEY_MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user",   "content": user},
        ],
        max_tokens=LLM_MAX_TOKENS,
    )

    return response.choices[0].message.content.strip()
