"""Small, testable bridge between Keynote's AppleScript model and cleanup logic."""

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from ..utils import AppleScriptRunner
from .models import DeckSnapshot, SlideObject, SlideSnapshot

FIELD_SEPARATOR = "\x1f"
RECORD_SEPARATOR = "\x1e"


def _quoted(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


class KeynoteAdapter:
    def __init__(self, runner: Optional[AppleScriptRunner] = None):
        self.runner = runner or AppleScriptRunner()

    def inspect_deck(self, doc_name: str = "") -> DeckSnapshot:
        output = self.runner.run_inline_script(self._inspection_script(doc_name))
        return self._parse_snapshot(output)

    def _inspection_script(self, doc_name: str) -> str:
        # AppleScript has no native JSON encoder. Unit and record separators keep
        # arbitrary commas in slide text from corrupting the transport.
        return f"""
        set fieldSep to ASCII character 31
        set recordSep to ASCII character 30
        set outputText to ""

        on cleanValue(rawValue)
            set valueText to rawValue as text
            set AppleScript's text item delimiters to {{ASCII character 31, ASCII character 30, return, linefeed, tab}}
            set chunks to text items of valueText
            set AppleScript's text item delimiters to " "
            set valueText to chunks as text
            set AppleScript's text item delimiters to ""
            return valueText
        end cleanValue

        on posixPath(theFile)
            return POSIX path of theFile
        end posixPath

        on appendItem(slideNo, kindName, itemIndex, theItem, outputText, fieldSep, recordSep)
            tell application "Keynote"
                set itemPosition to position of theItem
                set itemX to item 1 of itemPosition
                set itemY to item 2 of itemPosition
                set itemWidth to width of theItem
                set itemHeight to height of theItem
                try
                    set itemLocked to locked of theItem
                on error
                    set itemLocked to false
                end try
                try
                    set itemRotation to rotation of theItem
                on error
                    set itemRotation to ""
                end try
                try
                    set itemOpacity to opacity of theItem
                on error
                    set itemOpacity to ""
                end try
                set itemText to ""
                set fontName to ""
                set fontSize to ""
                set redValue to ""
                set greenValue to ""
                set blueValue to ""
                try
                    set itemText to object text of theItem as text
                    if length of itemText > 0 then
                        set fontName to font of character 1 of object text of theItem
                        set fontSize to size of character 1 of object text of theItem
                        set textColor to color of character 1 of object text of theItem
                        set redValue to item 1 of textColor
                        set greenValue to item 2 of textColor
                        set blueValue to item 3 of textColor
                    end if
                end try
                set itemFileName to ""
                try
                    set itemFileName to file name of theItem as text
                end try
            end tell
            set fields to {{slideNo, kindName, itemIndex, itemX, itemY, itemWidth, itemHeight, my cleanValue(itemText), my cleanValue(fontName), fontSize, redValue, greenValue, blueValue, itemRotation, itemOpacity, my cleanValue(itemFileName), itemLocked}}
            set AppleScript's text item delimiters to fieldSep
            set recordText to fields as text
            set AppleScript's text item delimiters to ""
            return outputText & recordText & recordSep
        end appendItem

        tell application "Keynote"
            if { _quoted(doc_name) } is "" then
                set targetDoc to front document
            else
                set targetDoc to document { _quoted(doc_name) }
            end if
            set deckName to name of targetDoc
            set deckWidth to width of targetDoc
            set deckHeight to height of targetDoc
            try
                set deckFile to file of targetDoc
                set deckPath to my posixPath(deckFile)
            on error
                set deckPath to ""
            end try
            set outputText to "META" & fieldSep & deckName & fieldSep & deckWidth & fieldSep & deckHeight & fieldSep & deckPath & recordSep
            repeat with slideIndex from 1 to count of slides of targetDoc
                set targetSlide to slide slideIndex of targetDoc
                set outputText to outputText & "SLIDE" & fieldSep & slideIndex & fieldSep & (skipped of targetSlide) & recordSep
                tell targetSlide
                    repeat with itemIndex from 1 to count of text items
                        set outputText to my appendItem(slideIndex, "text_item", itemIndex, text item itemIndex, outputText, fieldSep, recordSep)
                    end repeat
                    repeat with itemIndex from 1 to count of shapes
                        set outputText to my appendItem(slideIndex, "shape", itemIndex, shape itemIndex, outputText, fieldSep, recordSep)
                    end repeat
                    repeat with itemIndex from 1 to count of images
                        set outputText to my appendItem(slideIndex, "image", itemIndex, image itemIndex, outputText, fieldSep, recordSep)
                    end repeat
                    repeat with itemIndex from 1 to count of groups
                        set outputText to my appendItem(slideIndex, "group", itemIndex, group itemIndex, outputText, fieldSep, recordSep)
                    end repeat
                    repeat with itemIndex from 1 to count of lines
                        set outputText to my appendItem(slideIndex, "line", itemIndex, line itemIndex, outputText, fieldSep, recordSep)
                    end repeat
                    repeat with itemIndex from 1 to count of tables
                        set outputText to my appendItem(slideIndex, "table", itemIndex, table itemIndex, outputText, fieldSep, recordSep)
                    end repeat
                    repeat with itemIndex from 1 to count of charts
                        set outputText to my appendItem(slideIndex, "chart", itemIndex, chart itemIndex, outputText, fieldSep, recordSep)
                    end repeat
                    repeat with itemIndex from 1 to count of movies
                        set outputText to my appendItem(slideIndex, "movie", itemIndex, movie itemIndex, outputText, fieldSep, recordSep)
                    end repeat
                end tell
            end repeat
        end tell
        return outputText
        """

    @staticmethod
    def _optional_float(value: str) -> Optional[float]:
        return float(value) if value.strip() else None

    @staticmethod
    def _parse_color(values: List[str]):
        if not all(value.strip() for value in values):
            return None
        return tuple(round(float(value) * 255 / 65535) for value in values)

    def _parse_snapshot(self, output: str) -> DeckSnapshot:
        records = [
            record.split(FIELD_SEPARATOR)
            for record in output.split(RECORD_SEPARATOR)
            if record
        ]
        if not records or records[0][0] != "META":
            raise ValueError("Keynote returned an invalid deck snapshot")
        meta = records[0]
        deck = DeckSnapshot(
            meta[1], float(meta[2]), float(meta[3]), file_path=meta[4] or None
        )
        slides: Dict[int, SlideSnapshot] = {}
        for fields in records[1:]:
            if fields[0] == "SLIDE":
                number = int(fields[1])
                slides[number] = SlideSnapshot(
                    number=number, skipped=fields[2].lower() == "true"
                )
                continue
            if len(fields) != 17:
                continue
            slide_number = int(fields[0])
            obj = SlideObject(
                slide_number=slide_number,
                kind=fields[1],
                index=int(fields[2]),
                x=float(fields[3]),
                y=float(fields[4]),
                width=float(fields[5]),
                height=float(fields[6]),
                text=fields[7],
                font_name=fields[8] or None,
                font_size=self._optional_float(fields[9]),
                text_color=self._parse_color(fields[10:13]),
                rotation=self._optional_float(fields[13]),
                opacity=self._optional_float(fields[14]),
                file_name=fields[15] or None,
                locked=fields[16].lower() == "true",
            )
            slides.setdefault(slide_number, SlideSnapshot(slide_number)).objects.append(
                obj
            )
        deck.slides = [slides[number] for number in sorted(slides)]
        return deck

    @staticmethod
    def create_backup(deck: DeckSnapshot) -> str:
        if not deck.file_path:
            raise ValueError(
                "Save the Keynote document before applying fixes so a backup can be created"
            )
        source = Path(deck.file_path).expanduser().resolve()
        if not source.exists():
            raise ValueError(f"Keynote source file does not exist: {source}")
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = source.with_name(
            f"{source.stem}.before-cleanup-{timestamp}{source.suffix}"
        )
        if source.is_dir():
            shutil.copytree(source, backup)
        else:
            shutil.copy2(source, backup)
        return str(backup)

    def apply_fixes(self, fixes: Iterable[Dict[str, Any]], doc_name: str = "") -> int:
        commands = []
        kind_map = {
            "text_item": "text item",
            "shape": "shape",
            "image": "image",
            "group": "group",
            "line": "line",
            "table": "table",
            "chart": "chart",
            "movie": "movie",
        }
        for fix in fixes:
            prop = fix["property"]
            if prop not in {"x", "y", "width", "height"}:
                raise ValueError(f"Unsupported automatic fix property: {prop}")
            kind = kind_map.get(fix["kind"])
            if not kind:
                raise ValueError(f"Unsupported Keynote object kind: {fix['kind']}")
            target = f'{kind} {int(fix["index"])} of slide {int(fix["slide_number"])} of targetDoc'
            value = float(fix["value"])
            if value.is_integer():
                rendered_value = str(int(value))
            else:
                rendered_value = str(value)
            if prop == "x":
                command = (
                    f"set targetItem to {target}\n"
                    "set currentPosition to position of targetItem\n"
                    f"set position of targetItem to {{{rendered_value}, item 2 of currentPosition}}"
                )
            elif prop == "y":
                command = (
                    f"set targetItem to {target}\n"
                    "set currentPosition to position of targetItem\n"
                    f"set position of targetItem to {{item 1 of currentPosition, {rendered_value}}}"
                )
            else:
                command = f"set {prop} of {target} to {rendered_value}"
            commands.append(command)
        if not commands:
            return 0
        script = f"""
        tell application "Keynote"
            if {_quoted(doc_name)} is "" then
                set targetDoc to front document
            else
                set targetDoc to document {_quoted(doc_name)}
            end if
            {chr(10).join(commands)}
            save targetDoc
        end tell
        return true
        """
        self.runner.run_inline_script(script)
        return len(commands)
