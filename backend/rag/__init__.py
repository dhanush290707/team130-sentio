"""FAISS-based RAG recommendation package for Sentio."""

from backend.rag.retriever import generate_recommendation, retrieve_support_resources

__all__ = ["generate_recommendation", "retrieve_support_resources"]
