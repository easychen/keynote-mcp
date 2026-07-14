"""Deterministic presentation cleanup and accessibility analysis."""

from .accessibility import audit_accessibility, contrast_ratio
from .continuity import analyze_continuity
from .models import DeckSnapshot, SlideObject, SlideSnapshot

__all__ = [
    "DeckSnapshot",
    "SlideObject",
    "SlideSnapshot",
    "analyze_continuity",
    "audit_accessibility",
    "contrast_ratio",
]
