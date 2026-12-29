from fastapi import APIRouter, HTTPException

from app.llm.provider import get_chat_model
from app.schemas.chat import ChatRequest

router = APIRouter(prefix="/api", tags=["Chat"])


@router.post("/chat")
async def chat(request: ChatRequest):
    if not request.message.strip():
        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty",
        )

    try:
        model = get_chat_model()
        response = await model.ainvoke(request.message)

        return {
            "query": request.message,
            "response": response.content,
        }

    except Exception as error:
        print(f"LLM error: {error}")
        raise HTTPException(
            status_code=502,
            detail="Unable to get a response from the configured LLM",
        )
