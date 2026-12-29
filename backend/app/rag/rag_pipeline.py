"""OpenAI-powered Retrieval-Augmented Generation pipeline."""

from langchain_core.messages import HumanMessage, SystemMessage

from app.llm.provider import get_chat_model
from app.rag.document_loader import load_documents
from app.rag.text_splitter import split_documents
from app.rag.embedding_service import embed_documents, embed_query
from app.rag.vector_store import (
    create_vector_store,
    store_chunks,
    search_similar_chunks,
)


def index_knowledge_base() -> int:
    """Load, split, embed and store knowledge-base documents."""

    documents = load_documents()

    if not documents:
        return 0

    chunks = split_documents(
        documents,
        chunk_size=800,
        chunk_overlap=120,
    )

    embedded_chunks = embed_documents(chunks)

    collection = create_vector_store()
    store_chunks(collection, embedded_chunks)

    return collection.count()


def retrieve_context(question: str, top_k: int = 3) -> str:
    """Retrieve relevant knowledge for a user question."""

    query_embedding = embed_query(question)

    collection = create_vector_store()

    results = search_similar_chunks(
        collection,
        query_embedding,
        top_k,
    )

    retrieved_documents = results["documents"][0]

    return "\n\n".join(retrieved_documents)


def generate_rag_response(question: str) -> str:
    """Generate an answer grounded in retrieved knowledge."""

    context = retrieve_context(question)

    if not context:
        return "I couldn't find relevant information in my knowledge base."

    messages = [
        SystemMessage(
            content=(
                "You are PlaceExplorer, an AI travel assistant. "
                "Answer using the supplied knowledge context. "
                "Do not invent facts. If the context does not contain "
                "the answer, clearly say so."
            )
        ),
        HumanMessage(
            content=(
                f"Knowledge Context:\n{context}\n\n"
                f"User Question:\n{question}"
            )
        ),
    ]

    response = get_chat_model().invoke(messages)

    return str(response.content)