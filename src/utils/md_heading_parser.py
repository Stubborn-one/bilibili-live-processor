import re
from typing import List

import lark_oapi as lark
from lark_oapi.api.docx.v1 import Block, Text, TextElement, TextRun


def _text_element(content: str) -> TextElement:  # type: ignore
    return TextElement.builder().text_run(TextRun.builder().content(content).build()).build()


def _heading_block(level: int, content: str) -> Block:  # type: ignore
    """
    根据标题级别 level（1~9）生成对应的 Feishu 标题块。
    """
    block_type_code = 2 + level
    text = Text.builder().elements([_text_element(content)]).build()
    builder = Block.builder().block_type(block_type_code)
    getattr(builder, f"heading{level}")(text)
    return builder.build()


def _text_block(content: str) -> Block:  # type: ignore
    """生成文本块"""
    return Block.builder().block_type(2).text(
        Text.builder().elements([_text_element(content)]).build()
    ).build()


def markdown_headings_to_blocks(md_text: str) -> List[Block]:  # type: ignore
    """提取 Markdown 文本中的标题行和正文段落，转换成 Feishu Block 列表"""
    blocks: List[Block] = []
    for line in md_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        m = re.match(r'^(#{1,9})\s+(.+)', stripped)
        if m:
            level = len(m.group(1))
            if level > 9:
                level = 9
            content = m.group(2).strip()
            blocks.append(_heading_block(level, content))
        else:
            blocks.append(_text_block(stripped))
    return blocks 