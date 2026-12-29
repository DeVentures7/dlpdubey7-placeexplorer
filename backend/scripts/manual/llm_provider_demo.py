from langchain_openai import ChatOpenAI

from app.llm.provider import get_chat_model

def test_llm_provider_initialization():
    model = get_chat_model()
    assert model is not None
    assert model.__class__.__name__ == "ChatOpenAI"