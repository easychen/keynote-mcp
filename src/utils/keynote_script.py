"""生成 Keynote 脚本中使用的字符串和文档选择语句。"""


def literal(value: str) -> str:
    """保留引号、反斜杠和换行符等字符。"""
    if not isinstance(value, str) or "\0" in value:
        raise ValueError("Invalid AppleScript string")
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "\\r")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )


def target_document(doc_name: str) -> str:
    """指定名称时必须唯一匹配，避免误改当前文档。"""
    if doc_name == "":
        return "set targetDoc to front document"
    return f"""set matchingDocs to (every document whose name is "{literal(doc_name)}")
        if (count of matchingDocs) is not 1 then error "Expected one matching document"
        set targetDoc to item 1 of matchingDocs"""


def document_property() -> dict:
    """可选的文档名称参数。"""
    return {"type": "string", "description": "打开的演示文稿名称，默认使用当前文档"}
