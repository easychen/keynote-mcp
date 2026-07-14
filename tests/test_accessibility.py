from pathlib import Path

from PIL import Image

from src.cleanup.accessibility import audit_accessibility, contrast_ratio
from src.cleanup.models import DeckSnapshot, SlideObject, SlideSnapshot


def test_wcag_contrast_reference_values():
    assert contrast_ratio((0, 0, 0), (255, 255, 255)) == 21
    assert round(contrast_ratio((119, 119, 119), (255, 255, 255)), 2) == 4.48


def test_flags_low_contrast_normal_text():
    text = SlideObject(
        1, "text_item", 1, 100, 100, 800, 100,
        text="Low contrast", font_size=16, text_color=(150, 150, 150),
    )
    deck = DeckSnapshot("Demo", 1920, 1080, [SlideSnapshot(1, [text])])
    report = audit_accessibility(deck, default_background=(255, 255, 255))

    failures = [issue for issue in report["issues"] if issue["type"] == "text_contrast"]
    assert len(failures) == 1
    assert failures[0]["required"] == 4.5


def test_uses_rendered_slide_background(tmp_path: Path):
    Image.new("RGB", (1920, 1080), (20, 20, 20)).save(tmp_path / "slide_1.png")
    text = SlideObject(
        1, "text_item", 1, 100, 100, 800, 100,
        text="Readable", font_size=16, text_color=(255, 255, 255),
    )
    deck = DeckSnapshot("Demo", 1920, 1080, [SlideSnapshot(1, [text])])
    report = audit_accessibility(deck, rendered_slide_dir=str(tmp_path))
    assert report["rendered_slides_used"] == 1
    assert not [issue for issue in report["issues"] if issue["type"] == "text_contrast"]


def test_does_not_guess_unknown_background():
    text = SlideObject(
        1, "text_item", 1, 100, 100, 800, 100,
        text="Unknown", font_size=16, text_color=(0, 0, 0),
    )
    deck = DeckSnapshot("Demo", 1920, 1080, [SlideSnapshot(1, [text])])
    report = audit_accessibility(deck)
    assert report["issues"][0]["type"] == "contrast_unverified"
