"""Semantic matching package exports."""

from riskweave.semantic.embedder import Embedder, TfidfEmbedder
from riskweave.semantic.lexicon import expand_lexicon, load_lexicon
from riskweave.semantic.text import normalize_text
from riskweave.semantic.tfidf_matcher import SemanticMatcher

__all__ = [
    "Embedder",
    "SemanticMatcher",
    "TfidfEmbedder",
    "expand_lexicon",
    "load_lexicon",
    "normalize_text",
]
