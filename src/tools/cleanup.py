"""MCP tools for inspection, continuity cleanup, and color accessibility."""

import json
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from mcp.types import TextContent, Tool

from ..cleanup import analyze_continuity, audit_accessibility
from ..cleanup.keynote_adapter import KeynoteAdapter


class CleanupTools:
    def __init__(self, adapter: Optional[KeynoteAdapter] = None):
        self.adapter = adapter or KeynoteAdapter()
        self._plans: Dict[str, Dict[str, Any]] = {}

    def get_tools(self) -> List[Tool]:
        common_doc = {
            "type": "string",
            "description": "Open Keynote document name; defaults to the front document",
        }
        return [
            Tool(
                name="inspect_deck",
                description="Inspect every scriptable object in the open Keynote deck. Returns geometry, text style, and stable object IDs in points.",
                inputSchema={"type": "object", "properties": {"doc_name": common_doc}},
            ),
            Tool(
                name="audit_continuity",
                description="Find isolated 1–8 point drift across consecutive, similarly constructed slides. Produces a dry-run cleanup plan; never edits the deck.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "doc_name": common_doc,
                        "start_slide": {"type": "integer", "minimum": 1},
                        "end_slide": {"type": "integer", "minimum": 1},
                        "tolerance": {
                            "type": "number",
                            "minimum": 0,
                            "default": 0.75,
                            "description": "Ignore differences at or below this many points",
                        },
                        "max_drift": {
                            "type": "number",
                            "minimum": 0.1,
                            "default": 8,
                            "description": "Largest isolated movement eligible for automatic repair",
                        },
                    },
                },
            ),
            Tool(
                name="audit_accessibility",
                description="Audit WCAG-oriented text contrast and simulate common color-vision deficiencies. Rendered slides improve checks for text over images and shapes.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "doc_name": common_doc,
                        "default_background": {
                            "type": "array",
                            "items": {"type": "integer", "minimum": 0, "maximum": 255},
                            "minItems": 3,
                            "maxItems": 3,
                            "description": "Fallback RGB background, e.g. [255,255,255]. Omit rather than guessing for mixed backgrounds.",
                        },
                        "rendered_slide_dir": {
                            "type": "string",
                            "description": "Optional directory containing slide_1.png, slide_2.png, etc.",
                        },
                    },
                },
            ),
            Tool(
                name="apply_continuity_cleanup",
                description="Apply a previously previewed continuity plan. Rechecks for stale objects, creates a timestamped backup, saves, and verifies the result.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "plan_id": {"type": "string"},
                        "minimum_confidence": {
                            "type": "number",
                            "minimum": 0,
                            "maximum": 1,
                            "default": 0.9,
                        },
                    },
                    "required": ["plan_id"],
                },
            ),
        ]

    @staticmethod
    def _content(data: Dict[str, Any]) -> List[TextContent]:
        return [
            TextContent(
                type="text", text=json.dumps(data, indent=2, ensure_ascii=False)
            )
        ]

    async def inspect_deck(self, doc_name: str = "") -> List[TextContent]:
        return self._content(self.adapter.inspect_deck(doc_name).to_dict())

    async def audit_continuity(
        self,
        doc_name: str = "",
        start_slide: Optional[int] = None,
        end_slide: Optional[int] = None,
        tolerance: float = 0.75,
        max_drift: float = 8.0,
    ) -> List[TextContent]:
        deck = self.adapter.inspect_deck(doc_name)
        report = analyze_continuity(deck, start_slide, end_slide, tolerance, max_drift)
        plan_id = str(uuid4())
        self._plans[plan_id] = {"doc_name": doc_name, "deck": deck, "report": report}
        report["plan_id"] = plan_id
        report["dry_run"] = True
        report["next_step"] = (
            "Review issues, then call apply_continuity_cleanup with this plan_id."
        )
        return self._content(report)

    async def audit_accessibility(
        self,
        doc_name: str = "",
        default_background: Optional[List[int]] = None,
        rendered_slide_dir: Optional[str] = None,
    ) -> List[TextContent]:
        background: Optional[Tuple[int, int, int]] = None
        if default_background is not None:
            if len(default_background) != 3 or any(
                value < 0 or value > 255 for value in default_background
            ):
                raise ValueError(
                    "default_background must contain three RGB values from 0 to 255"
                )
            background = tuple(default_background)  # type: ignore[assignment]
        deck = self.adapter.inspect_deck(doc_name)
        return self._content(audit_accessibility(deck, background, rendered_slide_dir))

    @staticmethod
    def _object_lookup(deck) -> Dict[Tuple[int, str, int], Any]:
        return {
            (obj.slide_number, obj.kind, obj.index): obj
            for slide in deck.slides
            for obj in slide.objects
        }

    async def apply_continuity_cleanup(
        self, plan_id: str, minimum_confidence: float = 0.9
    ) -> List[TextContent]:
        plan = self._plans.get(plan_id)
        if plan is None:
            raise ValueError("Unknown or expired plan_id; run audit_continuity again")
        issues = [
            issue
            for issue in plan["report"]["issues"]
            if issue["confidence"] >= minimum_confidence
        ]
        if not issues:
            return self._content(
                {
                    "plan_id": plan_id,
                    "applied": 0,
                    "message": "No fixes met the confidence threshold",
                }
            )

        current = self.adapter.inspect_deck(plan["doc_name"])
        current_objects = self._object_lookup(current)
        stale = []
        for issue in issues:
            fix = issue["fix"]
            obj = current_objects.get((fix["slide_number"], fix["kind"], fix["index"]))
            if (
                obj is None
                or abs(float(getattr(obj, fix["property"])) - float(issue["current"]))
                > 0.01
            ):
                stale.append(issue["object_id"])
        if stale:
            raise ValueError(
                f"Cleanup plan is stale for: {', '.join(stale)}. Run audit_continuity again"
            )

        backup_path = self.adapter.create_backup(current)
        applied = self.adapter.apply_fixes(
            [issue["fix"] for issue in issues], plan["doc_name"]
        )
        verified = self.adapter.inspect_deck(plan["doc_name"])
        verified_objects = self._object_lookup(verified)
        failures = []
        for issue in issues:
            fix = issue["fix"]
            obj = verified_objects.get((fix["slide_number"], fix["kind"], fix["index"]))
            if (
                obj is None
                or abs(float(getattr(obj, fix["property"])) - float(fix["value"]))
                > 0.01
            ):
                failures.append(issue["object_id"])
        if failures:
            raise RuntimeError(
                f"Keynote did not verify fixes for: {', '.join(failures)}. Backup: {backup_path}"
            )
        del self._plans[plan_id]
        return self._content(
            {
                "plan_id": plan_id,
                "applied": applied,
                "verified": True,
                "backup_path": backup_path,
                "objects_changed": [issue["object_id"] for issue in issues],
            }
        )
