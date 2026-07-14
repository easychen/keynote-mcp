from copy import deepcopy

from src.cleanup.continuity import analyze_continuity, slide_similarity
from src.cleanup.models import DeckSnapshot, SlideObject, SlideSnapshot


def make_slide(number, title_x=100, image_x=500):
    return SlideSnapshot(
        number=number,
        objects=[
            SlideObject(number, "text_item", 1, title_x, 80, 600, 80, text=f"Chapter {number}"),
            SlideObject(number, "image", 1, image_x, 240, 500, 400, file_name="product.png"),
        ],
    )


def test_finds_isolated_drift_and_builds_fix():
    slides = [make_slide(i, title_x=103 if i == 3 else 100) for i in range(1, 6)]
    report = analyze_continuity(DeckSnapshot("Demo", 1920, 1080, slides))

    assert len(report["families"]) == 1
    assert report["issue_count"] == 1
    issue = report["issues"][0]
    assert issue["slide_number"] == 3
    assert issue["property"] == "x"
    assert issue["current"] == 103
    assert issue["suggested"] == 100
    assert issue["fix"]["value"] == 100


def test_progressive_motion_is_not_reported_as_drift():
    slides = [make_slide(i, image_x=500 + i * 3) for i in range(1, 6)]
    report = analyze_continuity(DeckSnapshot("Build", 1920, 1080, slides))
    assert report["issue_count"] == 0


def test_different_slide_constructions_do_not_form_family():
    first = make_slide(1)
    second = SlideSnapshot(2, [SlideObject(2, "chart", 1, 100, 100, 1000, 600)])
    assert slide_similarity(first, second) < 0.72


def test_progressive_reveal_is_one_build_and_anchors_to_completed_frame():
    slides = []
    bodies = ["First bullet", "First bullet Second bullet", "First bullet Second bullet Third bullet"]
    for number, (body, x) in enumerate(zip(bodies, [103, 100, 100]), 1):
        slides.append(
            SlideSnapshot(
                number,
                [
                    SlideObject(number, "text_item", 1, 100, 50, 800, 80, text="Stable title"),
                    SlideObject(number, "text_item", 2, x, 240, 900, 500, text=body),
                ],
            )
        )

    report = analyze_continuity(DeckSnapshot("Build", 1920, 1080, slides))

    assert report["families"][0]["slides"] == [1, 2, 3]
    assert report["families"][0]["progressive_reveal_tracks"] == 1
    issue = next(item for item in report["issues"] if item["object_id"] == "slide-1:text_item-2")
    assert issue["suggested"] == 100
    assert issue["build_sequence"] is True


def test_similar_placeholders_without_persistent_content_are_not_a_family():
    left = SlideSnapshot(1, [SlideObject(1, "text_item", 1, 90, 0, 1740, 162, text="One topic")])
    right = SlideSnapshot(2, [SlideObject(2, "text_item", 1, 90, 0, 1740, 162, text="Unrelated subject")])
    assert slide_similarity(left, right) < 0.72
