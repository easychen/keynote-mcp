from pathlib import Path

from src.cleanup.keynote_adapter import (
    FIELD_SEPARATOR,
    RECORD_SEPARATOR,
    KeynoteAdapter,
)


class FakeRunner:
    def __init__(self, output=""):
        self.output = output
        self.scripts = []

    def run_inline_script(self, script):
        self.scripts.append(script)
        return self.output


def test_parses_keynote_transport():
    fs, rs = FIELD_SEPARATOR, RECORD_SEPARATOR
    output = (
        fs.join(["META", "Pitch.key", "1920", "1080", "/tmp/Pitch.key"])
        + rs
        + fs.join(["SLIDE", "1", "false"])
        + rs
        + fs.join(
            [
                "1",
                "text_item",
                "1",
                "100",
                "80",
                "600",
                "80",
                "Title",
                "Inter Bold",
                "32",
                "65535",
                "0",
                "0",
                "0",
                "100",
                "",
                "false",
            ]
        )
        + rs
    )
    deck = KeynoteAdapter(FakeRunner(output)).inspect_deck()
    obj = deck.slides[0].objects[0]
    assert deck.width == 1920
    assert obj.object_id == "slide-1:text_item-1"
    assert obj.text_color == (255, 0, 0)


def test_apply_fixes_only_emits_whitelisted_geometry():
    runner = FakeRunner("true")
    adapter = KeynoteAdapter(runner)
    count = adapter.apply_fixes(
        [
            {
                "slide_number": 2,
                "kind": "image",
                "index": 1,
                "property": "x",
                "value": 500,
            }
        ]
    )
    assert count == 1
    assert "set targetItem to image 1 of slide 2" in runner.scripts[0]
    assert (
        "set position of targetItem to {500, item 2 of currentPosition}"
        in runner.scripts[0]
    )
    assert "save targetDoc" in runner.scripts[0]


def test_backup_copies_saved_deck(tmp_path: Path):
    source = tmp_path / "Pitch.key"
    source.write_text("deck")
    from src.cleanup.models import DeckSnapshot

    backup = Path(
        KeynoteAdapter.create_backup(
            DeckSnapshot("Pitch", 1920, 1080, file_path=str(source))
        )
    )
    assert backup.exists()
    assert backup.read_text() == "deck"
