from fastapi import APIRouter, HTTPException

from app.agent.langchain_agent import run_langchain_agent
from app.schemas.chat import ChatRequest

router = APIRouter(prefix="/api/agent", tags=["Agent"])


@router.post("/chat")
@router.post("/langchain/chat")
async def agent_chat(request: ChatRequest):
    if not request.message.strip():
        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty",
        )

    try:
        answer = await run_langchain_agent(request.message)

        return {
            "query": request.message,
            "response": answer,
        }

    except Exception as error:
        print(f"LangChain agent error: {error}")
        raise HTTPException(
            status_code=502,
            detail="Unable to process the agent request",
        )
