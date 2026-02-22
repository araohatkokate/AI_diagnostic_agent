"""
RAG Knowledge Base — ChromaDB-backed triage guideline retriever.
Bootstraps once; subsequent calls reuse persisted collection.
"""
from __future__ import annotations
import os
import glob
import chromadb
from chromadb.utils import embedding_functions
from config import settings

_COLLECTION_NAME = "triage_guidelines"
_GUIDELINES_DIR  = os.path.join(os.path.dirname(__file__), "guidelines")
_client: chromadb.Client | None = None
_collection = None


def _chunk_text(text: str, chunk_size: int = 400, overlap: int = 80) -> list[str]:
    """Split text into overlapping chunks by character count."""
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunks.append(text[start:end].strip())
        start += chunk_size - overlap
    return [c for c in chunks if len(c) > 40]


def _get_collection():
    global _client, _collection
    if _collection is not None:
        return _collection

    ef = embedding_functions.DefaultEmbeddingFunction()  # all-MiniLM-L6-v2

    _client = chromadb.PersistentClient(path=settings.chroma_persist_path)

    existing = [c.name for c in _client.list_collections()]
    if _COLLECTION_NAME in existing:
        _collection = _client.get_collection(_COLLECTION_NAME, embedding_function=ef)
        # Re-populate if collection exists but is empty (e.g. interrupted init)
        if _collection.count() > 0:
            return _collection
        # Fall through to re-populate below

    # Bootstrap — load all guideline files (create or reuse empty collection)
    if _COLLECTION_NAME not in existing:
        _collection = _client.create_collection(_COLLECTION_NAME, embedding_function=ef)
    # else: _collection already set above (count == 0 case)

    docs, ids, metas = [], [], []
    for filepath in glob.glob(os.path.join(_GUIDELINES_DIR, "*.txt")):
        fname = os.path.basename(filepath)
        with open(filepath, "r") as f:
            text = f.read()
        chunks = _chunk_text(text)
        for i, chunk in enumerate(chunks):
            docs.append(chunk)
            ids.append(f"{fname}-{i}")
            metas.append({"source": fname})

    if docs:
        _collection.add(documents=docs, ids=ids, metadatas=metas)

    return _collection


def retrieve_guidelines(query: str, n_results: int = 3) -> str:
    """
    Semantic search over triage guidelines.
    Returns the most relevant chunks concatenated as a single string.
    """
    col = _get_collection()
    results = col.query(query_texts=[query], n_results=n_results)
    chunks = results["documents"][0] if results["documents"] else []
    if not chunks:
        return ""
    return "\n\n---\n\n".join(chunks)


def reset_collection() -> None:
    """Drop and rebuild the collection (useful during dev)."""
    global _client, _collection
    if _client:
        try:
            _client.delete_collection(_COLLECTION_NAME)
        except Exception:
            pass
    _collection = None
    _get_collection()
