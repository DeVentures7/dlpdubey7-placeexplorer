from app.llm.provider import get_chat_model


def test_openai_chat_completion():
    model = get_chat_model()
    response = model.invoke(
        "Reply with exactly: PlaceExplorer AI is ready"
    )

    assert response.content
    print("\n OpenAI Response", response.content)