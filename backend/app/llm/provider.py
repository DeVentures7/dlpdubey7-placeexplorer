"""Centralized LangChain chat model initialization."""

from functools import lru_cache

from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from app.llm.config import get_llm_config


@lru_cache(maxsize=1)
def get_chat_model() -> BaseChatModel:
    """Return the cached OpenAI chat model."""

    config = get_llm_config()

    return ChatOpenAI(
        model=config.model,
        api_key=config.api_key,
        temperature=0,
        timeout=30,
        max_retries=2,
    )