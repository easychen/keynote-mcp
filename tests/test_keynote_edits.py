"""无需打开 Keynote 即可验证 MCP 路由、编辑保护和导出结果。"""

import asyncio
import json
import re
from pathlib import Path
from unittest.mock import Mock

import pytest
from mcp.types import CallToolRequest, ListToolsRequest

from src.server import KeynoteMCPServer
from src.tools.text_boxes import TextBoxTools
from src.utils import ParameterError
from src.utils.keynote_script import literal, target_document


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def server(monkeypatch):
    monkeypatch.delenv("UNSPLASH_KEY", raising=False)
    instance = KeynoteMCPServer()
    for tools in [instance.content_tools, instance.export_tools, instance.text_boxes]:
        tools.runner = Mock()
        tools.runner.run_inline_script.return_value = "ok"
    return instance


def call(server, name, **args):
    handler = server.server.request_handlers[CallToolRequest]
    request = CallToolRequest(
        method="tools/call", params={"name": name, "arguments": args}
    )
    return run(handler(request)).root.content[0].text


def test_catalog(server):
    handler = server.server.request_handlers[ListToolsRequest]
    catalog = run(handler(ListToolsRequest(method="tools/list"))).root.tools
    schemas = {t.name: t.inputSchema for t in catalog}
    for t in server.content_tools.get_tools() + server.export_tools.get_tools():
        assert "doc_name" in schemas[t.name]["properties"]
    for name in ("delete_text_box", "update_text_box"):
        assert {"doc_name", "expected_text"} <= set(schemas[name]["required"])


@pytest.mark.parametrize(
    "name,extra",
    [
        ("add_text_box", {"text": "test"}),
        ("add_title", {"title": "A"}),
        ("add_subtitle", {"subtitle": "B"}),
        ("add_image", {"image_path": '/tmp/A "B".jpg'}),
        ("add_quote", {"quote": "C"}),
        ("add_code_block", {"code": "a\nb"}),
        ("add_bullet_list", {"items": ["one", "two"]}),
        ("add_numbered_list", {"items": ["one", "two"]}),
        ("export_pdf", {"output_path": "/tmp/demo.pdf"}),
    ],
)
def test_named_target(server, name, extra):
    if name != "export_pdf":
        extra["slide_number"] = 1
    doc = 'A "B" \\ C.key'
    assert "✅" in call(server, name, doc_name=doc, **extra)
    tools = server.export_tools if name == "export_pdf" else server.content_tools
    script = tools.runner.run_inline_script.call_args[0][0]
    assert target_document(doc) in script
    assert "front document" not in script


def test_fallback_and_escaping(server):
    call(server, "add_title", slide_number=1, title='A\\B\n"C"')
    script = server.content_tools.runner.run_inline_script.call_args[0][0]
    assert "front document" in script
    assert r"A\\B\n\"C\"" in script
    with pytest.raises(ValueError):
        literal("\x00")


def test_text_read(server):
    server.text_boxes.runner.run_inline_script.return_value = (
        "3\t10\t20\t30\t40\t a\tb\nعربي  #"
    )
    data = json.loads(call(server, "get_text_box", slide_number=1, text_index=2))
    assert data["text"] == " a\tb\nعربي  "
    assert data["position"] == [10, 20] and data["count"] == 3


@pytest.mark.parametrize("name", ["update_text_box", "delete_text_box"])
def test_edit_guards(server, name):
    options = (
        {"color": "#ff8000", "text": "new", "position": [4, 5], "width": 160}
        if name.startswith("update")
        else {}
    )
    assert (
        call(
            server,
            name,
            doc_name="Demo.key",
            slide_number=2,
            text_index=3,
            expected_text="old",
            **options,
        )
        == "ok"
    )
    script = server.text_boxes.runner.run_inline_script.call_args[0][0]
    assert "text item 3 of targetSlide" in script
    assert "locked of targetBox" in script
    guard = script.index('if oldValue is not "old"')
    if options:
        assert (
            guard
            < script.index('set object text of targetBox to "new"')
            < script.index("{65535, 32896, 0}")
        )
        assert "set position of targetBox to {4, 5}" in script
    else:
        assert guard < script.index("delete targetBox")


@pytest.mark.parametrize(
    "opts",
    [
        {},
        {"width": 0},
        {"text_index": 0},
        {"color": "red"},
        {"position": [1]},
        {"font_size": float("inf")},
        {"font_size": -1},
        {"doc_name": ""},
        {"expected_text": None},
    ],
)
def test_reject_invalid_change(opts):
    tools = TextBoxTools()
    tools.runner = Mock()
    args = dict(slide_number=1, text_index=1, doc_name="A.key", expected_text="old")
    args.update(opts)
    with pytest.raises(ParameterError):
        run(tools.execute("update_text_box", **args))
    tools.runner.run_inline_script.assert_not_called()


@pytest.mark.parametrize(
    "mode",
    ["png", "jpeg", "jpg", "failure", "missing", "duplicate", "unnumbered", "single"],
)
def test_export(tmp_path, server, mode):
    output = tmp_path / "result"
    output.write_bytes(b"existing")
    keep = tmp_path / "temp_keynote_export"
    keep.mkdir()

    def export(script, timeout):
        assert 'name is "A.key"' in script
        assert "skipped slides:true" in script and "set skipped" not in script
        assert "Finder" not in script and "all stages:false" in script
        folder = Path(re.search(r'POSIX file "([^"]+)"', script).group(1))
        folder.mkdir()
        if mode == "failure":
            raise RuntimeError("Export failed")
        if mode == "single":
            (folder / "Only.png").write_text("1")
            return "1"
        ext = "JPEG" if mode in ("jpg", "jpeg") else "PNG"
        assert f"image format:{ext}" in script
        for n in range(12, 0, -1):
            if mode == "missing" and n == 2:
                continue
            stem = f"Deck.{n}"
            if mode == "duplicate" and n == 3:
                stem = "Other.2"
            if mode == "unnumbered" and n == 4:
                stem = "Other"
            (folder / f"{stem}.{ext}").write_text(str(n))
        return "12"

    server.export_tools.runner.run_inline_script.side_effect = export
    fmt = mode if mode in ("jpg", "jpeg") else "png"
    result = call(
        server,
        "screenshot_slide",
        doc_name="A.key",
        slide_number=1 if mode == "single" else 10,
        output_path=str(output),
        format=fmt,
    )
    if mode in ("failure", "missing", "duplicate", "unnumbered"):
        assert "❌" in result and output.read_bytes() == b"existing"
    else:
        assert "✅" in result and output.read_text() == (
            "1" if mode == "single" else "10"
        )
    assert set(tmp_path.iterdir()) == {output, keep}
