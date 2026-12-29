"""OpenAI embedding generation for RAG."""

import os
from functools import lru_cache

from langchain_openai import OpenAIEmbeddings


@lru_cache(maxsize=1)
def get_embedding_model() -> OpenAIEmbeddings:
    """Return the cached OpenAI embedding model."""

    api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        raise ValueError("OPENAI_API_KEY is not configured.")

    model = os.getenv(
        "OPENAI_EMBEDDING_MODEL",
        "text-embedding-3-small",
    )

    return OpenAIEmbeddings(
        model=model,
        api_key=api_key,
        max_retries=2,
        request_timeout=30,
    )


def embed_documents(chunks: list[dict]) -> list[dict]:
    """Generate embeddings for knowledge-base document chunks."""

    if not chunks:
        return []

    texts = [chunk["content"] for chunk in chunks]

    embeddings = get_embedding_model().embed_documents(texts)

    if len(embeddings) != len(chunks):
        raise ValueError("Embedding count does not match chunk count.")

    return [
        {
            **chunk,
            "embedding": embedding,
        }
        for chunk, embedding in zip(chunks, embeddings)
    ]


def embed_query(query: str) -> list[float]:
    """Generate an embedding for a user's search query."""

    if not query.strip():
        raise ValueError("Query cannot be empty.")

    return get_embedding_model().embed_query(query)