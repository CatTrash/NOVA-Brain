"""NOVA Brain — Núcleo Cognitivo Simbólico (Fase 1).

100 % Python estándar, 100 % offline y 0 % IA generativa.
"""

from .api import BrainAPI
from .memory import (
    ALLOWED_RELATIONS,
    ALLOWED_SOURCE_TYPES,
    BrainMemory,
    normalize_text,
)
from .reasoner import BrainReasoner, HOP_DECAY, MAX_HOPS, MIN_CONFIDENCE, parse_question

__all__ = [
    "ALLOWED_RELATIONS",
    "ALLOWED_SOURCE_TYPES",
    "HOP_DECAY",
    "MAX_HOPS",
    "MIN_CONFIDENCE",
    "BrainAPI",
    "BrainMemory",
    "BrainReasoner",
    "normalize_text",
    "parse_question",
]
