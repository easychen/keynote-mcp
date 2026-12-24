"""读取和修改幻灯片上的独立文本框。"""

import json
import math
import re
from typing import List

from mcp.types import TextContent, Tool

from ..utils import AppleScriptRunner, ParameterError, validate_slide_number
from ..utils.keynote_script import document_property, literal, target_document


class TextBoxTools:
    """使用从 1 开始的文本框索引和原文校验。"""

    def __init__(self):
        self.runner = AppleScriptRunner()

    def get_tools(self) -> List[Tool]:
        """声明文本框操作的参数。"""
        index = {"type": "integer", "minimum": 1}
        base = {
            "slide_number": index,
            "text_index": index,
            "doc_name": document_property(),
        }
        guarded = {**base, "expected_text": {"type": "string"}}
        changes = {
            "text": {"type": "string"},
            "font_name": {"type": "string", "minLength": 1},
            "font_size": {"type": "number", "exclusiveMinimum": 0},
            "color": {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"},
            "position": {
                "type": "array",
                "minItems": 2,
                "maxItems": 2,
                "items": {"type": "integer"},
            },
            "width": index,
            "height": index,
        }

        def schema(properties, required):
            return {
                "type": "object",
                "properties": properties,
                "required": list(required),
                "additionalProperties": False,
            }

        return [
            Tool(
                name="get_text_box",
                description="读取独立文本框及数量，索引从 1 开始",
                inputSchema=schema(base, ["slide_number", "text_index"]),
            ),
            Tool(
                name="update_text_box",
                description="核对原文后修改文本、字体、颜色、位置或尺寸",
                inputSchema=schema({**guarded, **changes}, guarded),
            ),
            Tool(
                name="delete_text_box",
                description="核对原文后删除指定的独立文本框",
                inputSchema=schema(guarded, guarded),
            ),
        ]

    @staticmethod
    def _changes(options: dict) -> str:
        """仅生成白名单内的属性更新命令。"""
        lines = []
        for key, value in options.items():
            if key == "text":
                lines.append(f'set object text of targetBox to "{literal(value)}"')
            elif key == "font_name" and value:
                lines.append(
                    f'set font of object text of targetBox to "{literal(value)}"'
                )
            elif (
                key == "font_size"
                and type(value) in (float, int)
                and math.isfinite(value)
                and value > 0
            ):
                lines.append(f"set size of object text of targetBox to {value}")
            elif key in ("width", "height") and type(value) is int and value > 0:
                lines.append(f"set {key} of targetBox to {value}")
            elif (
                key == "position"
                and isinstance(value, list)
                and len(value) == 2
                and all(type(x) is int for x in value)
            ):
                lines.append(f"set position of targetBox to {{{value[0]}, {value[1]}}}")
            elif key == "color" and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                rgb = [int(value[i : i + 2], 16) * 257 for i in (1, 3, 5)]
                lines.append(
                    "set color of object text of targetBox to {%d, %d, %d}" % tuple(rgb)
                )
            else:
                raise ParameterError(f"Invalid text box property: {key}")
        if not lines:
            raise ParameterError("Supply at least one change")
        return "\n".join(lines)

    async def execute(
        self,
        name: str,
        slide_number: int,
        text_index: int,
        doc_name: str = "",
        expected_text: str = None,
        **changes,
    ) -> List[TextContent]:
        """在同一脚本内校验原文和执行修改，拒绝已锁定的对象。"""
        validate_slide_number(slide_number)
        validate_slide_number(text_index)
        if type(slide_number) is not int or type(text_index) is not int:
            raise ParameterError("Expected integer indices")
        if name == "get_text_box":
            # 末尾哨兵保留脚本运行器会去掉的尾部空格。
            action = '''set {leftPos, topPos} to position of targetBox
            return (boxCount as text) & tab & leftPos & tab & topPos & tab & (width of targetBox) & tab & (height of targetBox) & tab & oldValue & "#"'''
        else:
            if not doc_name or expected_text is None:
                raise ParameterError("doc_name and expected_text are required")
            if name == "delete_text_box":
                edit = "delete targetBox"
            elif name == "update_text_box":
                # 先替换文字再设置样式，避免输入字段的顺序影响结果。
                edit = self._changes(
                    dict(sorted(changes.items(), key=lambda x: x[0] != "text"))
                )
            else:
                raise ParameterError("Unknown text box action")
            action = f'''if locked of targetBox then error "Text box is locked"
            considering case, diacriticals, hyphens, punctuation and white space
                if oldValue is not "{literal(expected_text)}" then error "Text changed; read it again"
            end considering
            {edit}
            return "ok"'''

        result = self.runner.run_inline_script(
            f"""
            tell application "Keynote"
                {target_document(doc_name)}
                set targetSlide to slide {slide_number} of targetDoc
                set boxCount to count of text items of targetSlide
                if {text_index} > boxCount then error "Text box index out of range"
                set targetBox to text item {text_index} of targetSlide
                set oldValue to (object text of targetBox) as text
                {action}
            end tell
        """
        )
        if name == "get_text_box":
            count, x, y, width, height, value = result.split("\t", 5)
            if not value.endswith("#"):
                raise ParameterError("Incomplete text box response")
            result = json.dumps(
                {
                    "count": int(count),
                    "text_index": text_index,
                    "position": [int(x), int(y)],
                    "width": int(width),
                    "height": int(height),
                    "text": value[:-1],
                },
                ensure_ascii=False,
            )
        return [TextContent(type="text", text=result)]
