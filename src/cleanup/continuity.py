"""Find isolated object drift across runs of similarly constructed slides."""

from collections import Counter
from difflib import SequenceMatcher
from math import hypot
from statistics import median
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .models import DeckSnapshot, SlideObject, SlideSnapshot

GEOMETRY_PROPERTIES = ("x", "y", "width", "height")


def _kind_counts(slide: SlideSnapshot) -> Counter:
    return Counter(obj.kind for obj in slide.objects)


def _normalized_text(value: str) -> str:
    return " ".join(value.lower().split())


def _content_persistence(left: SlideObject, right: SlideObject) -> float:
    """Score whether two objects represent the same on-screen content.

    Prefix containment is important for duplicate-slide builds: Keynote authors
    commonly duplicate a slide and append bullets to the same text box.
    """
    if left.kind != right.kind:
        return 0.0
    if left.file_name and right.file_name:
        return 1.0 if left.file_name == right.file_name else 0.0
    left_text, right_text = _normalized_text(left.text), _normalized_text(right.text)
    if left_text and right_text:
        if left_text == right_text:
            return 1.0
        shorter, longer = sorted((left_text, right_text), key=len)
        if longer.startswith(shorter):
            return max(0.72, len(shorter) / len(longer))
        return SequenceMatcher(None, left_text[:240], right_text[:240]).ratio()
    if not left_text and not right_text:
        size_delta = abs(left.width - right.width) + abs(left.height - right.height)
        return 0.55 if size_delta <= 2 else 0.0
    return 0.0


def _persistent_overlap(left: SlideSnapshot, right: SlideSnapshot) -> float:
    meaningful_left = [obj for obj in left.objects if obj.text.strip() or obj.file_name]
    meaningful_right = [obj for obj in right.objects if obj.text.strip() or obj.file_name]
    if not meaningful_left or not meaningful_right:
        return 0.0
    unused = list(meaningful_right)
    scores = []
    for source in meaningful_left:
        choices = sorted(
            ((_content_persistence(source, obj), obj) for obj in unused),
            key=lambda pair: pair[0],
            reverse=True,
        )
        if choices and choices[0][0] >= 0.72:
            score, chosen = choices[0]
            scores.append(score)
            unused.remove(chosen)
    return sum(scores) / max(len(meaningful_left), len(meaningful_right), 1)


def slide_similarity(left: SlideSnapshot, right: SlideSnapshot) -> float:
    """Position-independent similarity used to find consecutive slide families.

    Content persistence prevents unrelated slides with similar placeholder counts
    from being grouped together, while still recognizing progressive reveals.
    """
    left_counts, right_counts = _kind_counts(left), _kind_counts(right)
    all_kinds = set(left_counts) | set(right_counts)
    if not all_kinds:
        return 1.0
    overlap = sum(min(left_counts[k], right_counts[k]) for k in all_kinds)
    total = sum(max(left_counts[k], right_counts[k]) for k in all_kinds)
    type_score = overlap / total if total else 1.0

    left_text = sum(bool(obj.text.strip()) for obj in left.objects)
    right_text = sum(bool(obj.text.strip()) for obj in right.objects)
    text_score = 1.0 - abs(left_text - right_text) / max(left_text, right_text, 1)

    left_sizes = sorted(
        (obj.kind, round(obj.width / 10), round(obj.height / 10))
        for obj in left.objects
    )
    right_sizes = sorted(
        (obj.kind, round(obj.width / 10), round(obj.height / 10))
        for obj in right.objects
    )
    size_score = SequenceMatcher(None, left_sizes, right_sizes).ratio()
    persistence = _persistent_overlap(left, right)
    if persistence == 0:
        return 0.0
    return 0.35 * type_score + 0.1 * text_score + 0.1 * size_score + 0.45 * persistence


def find_slide_families(
    slides: Sequence[SlideSnapshot], threshold: float = 0.72, min_size: int = 2
) -> List[List[SlideSnapshot]]:
    if not slides:
        return []
    families: List[List[SlideSnapshot]] = []
    current = [slides[0]]
    for slide in slides[1:]:
        if slide_similarity(current[-1], slide) >= threshold:
            current.append(slide)
        else:
            if len(current) >= min_size:
                families.append(current)
            current = [slide]
    if len(current) >= min_size:
        families.append(current)
    return families


def _text_similarity(left: SlideObject, right: SlideObject) -> float:
    persistence = _content_persistence(left, right)
    if persistence >= 0.72:
        return persistence
    if not left.text and not right.text:
        return 1.0
    if not left.text or not right.text:
        return 0.0
    return SequenceMatcher(
        None, left.text.lower()[:120], right.text.lower()[:120]
    ).ratio()


def _is_progressive_reveal(objects: Sequence[SlideObject]) -> bool:
    texts = [_normalized_text(obj.text) for obj in objects]
    if len(texts) < 2 or not all(texts):
        return False
    grew = False
    for previous, current in zip(texts, texts[1:]):
        if not current.startswith(previous):
            return False
        grew = grew or len(current) > len(previous)
    return grew


def _match_cost(left: SlideObject, right: SlideObject, deck_diagonal: float) -> float:
    if left.kind != right.kind:
        return float("inf")
    size_delta = (
        abs(left.width - right.width) + abs(left.height - right.height)
    ) / max(left.width + left.height, right.width + right.height, 1)
    position_delta = hypot(left.x - right.x, left.y - right.y) / max(deck_diagonal, 1)
    text_delta = 1.0 - _text_similarity(left, right)
    file_penalty = 0.0
    if left.file_name and right.file_name and left.file_name != right.file_name:
        file_penalty = 0.35
    return 0.5 * size_delta + 0.15 * position_delta + 0.35 * text_delta + file_penalty


def match_objects(
    reference: SlideSnapshot, candidate: SlideSnapshot, deck_diagonal: float
) -> Dict[str, SlideObject]:
    """Greedily match objects while preserving stable Keynote indices when possible."""
    matches: Dict[str, SlideObject] = {}
    unused = list(candidate.objects)
    for source in reference.objects:
        same_index = next(
            (
                obj
                for obj in unused
                if obj.kind == source.kind and obj.index == source.index
            ),
            None,
        )
        if (
            same_index is not None
            and _match_cost(source, same_index, deck_diagonal) < 0.55
        ):
            chosen = same_index
        else:
            choices = sorted(
                unused, key=lambda obj: _match_cost(source, obj, deck_diagonal)
            )
            chosen = (
                choices[0]
                if choices and _match_cost(source, choices[0], deck_diagonal) < 0.55
                else None
            )
        if chosen is not None:
            matches[source.object_id] = chosen
            unused.remove(chosen)
    return matches


def _is_progressive(values: Sequence[float], tolerance: float) -> bool:
    if len(values) < 3:
        return False
    deltas = [values[i + 1] - values[i] for i in range(len(values) - 1)]
    meaningful = [delta for delta in deltas if abs(delta) > tolerance]
    return len(meaningful) >= 2 and (
        all(d > 0 for d in meaningful) or all(d < 0 for d in meaningful)
    )


def _property_issue(
    objects: Sequence[SlideObject], prop: str, tolerance: float, max_drift: float
) -> List[Dict[str, Any]]:
    values = [float(getattr(obj, prop)) for obj in objects]
    progressive_reveal = _is_progressive_reveal(objects)
    # A duplicate-slide reveal is authored toward its completed frame. Keeping
    # persistent content anchored to that final frame removes click-through jump.
    canonical = values[-1] if progressive_reveal else float(median(values))
    outliers = [
        (obj, value)
        for obj, value in zip(objects, values)
        if abs(value - canonical) > tolerance
    ]
    if not outliers:
        return []
    if not progressive_reveal and len(outliers) > max(1, len(objects) // 3):
        return []
    if _is_progressive(values, tolerance):
        return []
    issues = []
    for obj, value in outliers:
        delta = canonical - value
        if abs(delta) > max_drift:
            continue
        confidence = min(0.99, 0.78 + 0.05 * (len(objects) - len(outliers)))
        issues.append(
            {
                "type": "continuity_drift",
                "severity": "warning",
                "confidence": round(confidence, 2),
                "slide_number": obj.slide_number,
                "object_id": obj.object_id,
                "object_kind": obj.kind,
                "property": prop,
                "current": value,
                "suggested": canonical,
                "delta": round(delta, 3),
                "message": f"{obj.object_id} has isolated {prop} drift of {abs(delta):g} pt",
                "build_sequence": progressive_reveal,
                "fix": {
                    "slide_number": obj.slide_number,
                    "kind": obj.kind,
                    "index": obj.index,
                    "property": prop,
                    "value": canonical,
                },
            }
        )
    return issues


def analyze_continuity(
    deck: DeckSnapshot,
    start_slide: Optional[int] = None,
    end_slide: Optional[int] = None,
    tolerance: float = 0.75,
    max_drift: float = 8.0,
    family_threshold: float = 0.72,
) -> Dict[str, Any]:
    slides = [
        slide
        for slide in deck.slides
        if (start_slide is None or slide.number >= start_slide)
        and (end_slide is None or slide.number <= end_slide)
        and not slide.skipped
    ]
    families = find_slide_families(slides, threshold=family_threshold)
    issues: List[Dict[str, Any]] = []
    family_summaries = []
    diagonal = hypot(deck.width, deck.height)

    for family_number, family in enumerate(families, 1):
        reference = family[-1]
        tracks: Dict[str, List[SlideObject]] = {
            obj.object_id: [obj] for obj in reference.objects
        }
        for slide in family[:-1]:
            matches = match_objects(reference, slide, diagonal)
            for reference_id, obj in matches.items():
                tracks.setdefault(reference_id, []).append(obj)
        for objects in tracks.values():
            if len(objects) != len(family):
                continue
            objects.sort(key=lambda obj: obj.slide_number)
            for prop in GEOMETRY_PROPERTIES:
                issues.extend(_property_issue(objects, prop, tolerance, max_drift))
        family_summaries.append(
            {
                "family": family_number,
                "slides": [slide.number for slide in family],
                "matched_tracks": sum(
                    len(track) == len(family) for track in tracks.values()
                ),
                "progressive_reveal_tracks": sum(
                    len(track) == len(family) and _is_progressive_reveal(
                        sorted(track, key=lambda obj: obj.slide_number)
                    )
                    for track in tracks.values()
                ),
            }
        )

    return {
        "deck": deck.name,
        "slides_analyzed": [slide.number for slide in slides],
        "families": family_summaries,
        "issue_count": len(issues),
        "safe_fix_count": sum(issue["confidence"] >= 0.9 for issue in issues),
        "issues": sorted(
            issues,
            key=lambda item: (
                item["slide_number"],
                item["object_id"],
                item["property"],
            ),
        ),
    }
