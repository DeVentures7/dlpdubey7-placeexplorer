"""Centralized OpenAI configuration."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class LLMConfig:
    model: str
    api_key: str


def get_llm_config() -> LLMConfig:
    """Load and validate OpenAI configuration."""

    api_key = os.getenv("OPENAI_API_KEY")
    model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")

    if not api_key:
        raise ValueError("OPENAI_API_KEY is not configured.")

    return LLMConfig(
        model=model,
        api_key=api_key,
    )