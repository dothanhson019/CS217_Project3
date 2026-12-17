"""CS217 Project 3 — Grounded Legal RAG package (T01–T05)."""

from .answer import NO_EVIDENCE_CONCLUSION, synthesize_answer, verify_citations
from .corpus import LegalCorpus, load_config, load_corpus
from .index import ClauseIndex, build_index, load_index
from .llm import BaseLLMClient, GeminiLLMClient, LLMServiceError
from .pipeline import LegalRAGPipeline, answer_question
from .retriever import ClauseRetriever, retrieve_clauses
from .router import classify_and_extract, rule_based_route

__all__ = [
    "BaseLLMClient",
    "ClauseIndex",
    "ClauseRetriever",
    "GeminiLLMClient",
    "LLMServiceError",
    "LegalCorpus",
    "LegalRAGPipeline",
    "NO_EVIDENCE_CONCLUSION",
    "answer_question",
    "build_index",
    "classify_and_extract",
    "load_config",
    "load_corpus",
    "load_index",
    "retrieve_clauses",
    "rule_based_route",
    "synthesize_answer",
    "verify_citations",
]
