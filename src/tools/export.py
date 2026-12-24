"""
导出和截图工具
"""

import re
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import List

from ..utils.keynote_script import document_property, literal, target_document
from mcp.types import Tool, TextContent
from ..utils import AppleScriptRunner, validate_slide_number, validate_file_path


class ExportTools:
    """导出和截图工具类"""
    
    def __init__(self):
        self.runner = AppleScriptRunner()
    
    def get_tools(self) -> List[Tool]:
        """获取所有导出和截图工具"""
        return [
            Tool(
                name="screenshot_slide",
                description="截图单个幻灯片",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "doc_name": document_property(),
                        "slide_number": {
                            "type": "integer",
                            "description": "幻灯片编号"
                        },
                        "output_path": {
                            "type": "string",
                            "description": "输出文件路径"
                        },
                        "format": {
                            "type": "string",
                            "description": "图片格式（png/jpg，默认png）"
                        }
                    },
                    "required": ["slide_number", "output_path"]
                }
            ),
            Tool(
                name="export_pdf",
                description="导出演示文稿为PDF",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "doc_name": document_property(),
                        "output_path": {
                            "type": "string",
                            "description": "输出文件路径"
                        }
                    },
                    "required": ["output_path"]
                }
            )
        ]
    
    async def screenshot_slide(
        self, slide_number: int, output_path: str, format: str = "png", doc_name: str = ""
    ) -> List[TextContent]:
        """导出包含跳过页的完整图片序列，不改变原文稿的跳过状态。"""
        try:
            validate_slide_number(slide_number)
            output = Path(validate_file_path(output_path)).expanduser().absolute()
            kind = format.lower()
            if kind not in ("png", "jpg", "jpeg"):
                raise ValueError("Expected png, jpg or jpeg")
            image_format = "PNG" if kind == "png" else "JPEG"
            extensions = {".png"} if kind == "png" else {".jpg", ".jpeg"}
            with TemporaryDirectory(dir=str(output.parent)) as tmp:
                folder = Path(tmp) / "slides"
                count = int(self.runner.run_inline_script(f'''
                    tell application "Keynote"
                        {target_document(doc_name)}
                        set slideCount to count of slides of targetDoc
                        if {slide_number} > slideCount then error "Slide out of range"
                        set outputFolder to POSIX file "{literal(str(folder))}"
                        with timeout of 105 seconds
                            export targetDoc to outputFolder as slide images with properties {{image format:{image_format}, skipped slides:true, all stages:false}}
                        end timeout
                        return slideCount
                    end tell
                ''', timeout=110))
                images = [
                    file for file in folder.iterdir()
                    if file.suffix.lower() in extensions and file.is_file()
                    and not file.name.startswith(".") and not file.is_symlink()
                ]
                # 只有页数和编号都能核实时才覆盖目标文件。
                if len(images) != count or slide_number > count:
                    raise ValueError("Unexpected number of slide images")
                if count > 1:
                    numbered = {}
                    for image in images:
                        match = re.search(r"(\d+)$", image.stem)
                        if not match:
                            raise ValueError("Missing slide number in export")
                        numbered[int(match.group(1))] = image
                    if set(numbered) != set(range(1, count + 1)):
                        raise ValueError("Ambiguous slide numbering")
                    selected = numbered[slide_number]
                else:
                    selected = images[0]
                selected.replace(output)
            return [TextContent(type="text", text=f"✅ 成功截图幻灯片 {slide_number} 到: {output}")]
        except Exception as e:
            return [TextContent(type="text", text=f"❌ 截图幻灯片失败: {e}")]

    async def export_pdf(self, output_path: str, doc_name: str = "") -> List[TextContent]:
        """导出演示文稿为PDF"""
        try:
            validate_file_path(output_path)
            
            result = self.runner.run_inline_script(f'''
                tell application "Keynote"
                    {target_document(doc_name)}
                    set outputFile to POSIX file "{literal(output_path)}"
                    
                    -- 导出为PDF
                    export targetDoc to outputFile as PDF
                    
                    return "success"
                end tell
            ''')
            
            return [TextContent(
                type="text",
                text=f"✅ 成功导出PDF到: {output_path}"
            )]
            
        except Exception as e:
            return [TextContent(
                type="text",
                text=f"❌ 导出PDF失败: {str(e)}"
            )] 