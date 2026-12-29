"""Persistent ChromaDB vector store for PlaceExplorer RAG."""

from functools import lru_cache
from pathlib import Path

import chromadb


VECTOR_DB_DIR = Path(__file__).resolve().parents[2] / "vector_db"


@lru_cache(maxsize=1)
def get_chroma_client():
    """Create a persistent ChromaDB client."""
    VECTOR_DB_DIR.mkdir(parents=True, exist_ok=True)

    return chromadb.PersistentClient(
        path=str(VECTOR_DB_DIR)
    )


def create_vector_store(collection_name: str = "place_explorer"):
    """Get or create a persistent vector collection."""
    client = get_chroma_client()

    return client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"}
    )


def store_chunks(collection, embedded_chunks: list[dict]):
    """Insert or update document chunks using stable IDs."""
    if not embedded_chunks:
        return

    documents = [chunk["content"] for chunk in embedded_chunks]
    embeddings = [chunk["embedding"] for chunk in embedded_chunks]

    metadatas = [
        {
            "source": chunk["source"],
            "chunk_index": chunk["chunk_index"]
        }
        for chunk in embedded_chunks
    ]

    ids = [
        f"{chunk['source']}_{chunk['chunk_index']}"
        for chunk in embedded_chunks
    ]

    collection.upsert(
        ids=ids,
        documents=documents,
        embeddings=embeddings,
        metadatas=metadatas
    )


def search_similar_chunks(
    collection,
    query_embedding: list[float],
    top_k: int = 3
):
    """Retrieve the most semantically similar document chunks."""
    if collection.count() == 0:
        return {
            "documents": [[]],
            "metadatas": [[]],
            "distances": [[]],
            "ids": [[]]
        }

    return collection.query(
        query_embeddings=[query_embedding],
        n_results=min(top_k, collection.count())
    )
