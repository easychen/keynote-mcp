# Claude Code Instructions

Use the `keynote` MCP server for Keynote work.

## Cleanup workflow

1. Open the requested deck and run `inspect_deck`.
2. Record the slide count, skipped slides, text, assets, and styles before editing.
3. Run `audit_continuity` and `audit_accessibility`.
4. Explain the proposed changes before applying them.
5. Apply only approved, high-confidence fixes.
6. Render and inspect every affected slide after editing.
7. Verify slide count, skipped state, content, assets, builds, and saved file.

## Build slides

- Adjacent similar slides may be progressive presentation builds.
- New content appearing on each click is intentional.
- Match objects that persist across frames and align those objects only.
- Use the completed build frame as the geometry anchor for progressive text reveals.
- Never delete, merge, reorder, duplicate, or rewrite slides because they look similar.

## Editing rules

- Preserve wording, assets, fonts, colors, layouts, and slide order unless explicitly asked to change them.
- Prefer geometry-only fixes for drift.
- Do not overwrite the source deck without explicit approval; work on a copy.
- Create a backup before any saved mutation.
- Treat text over images, logos, and shape fills as visual-review items when AppleScript cannot measure them reliably.
- If confidence is low, report the issue instead of changing it.
