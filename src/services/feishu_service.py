"""
飞书文档上传服务（基于 lark_oapi SDK）
"""
import logging
import os
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional, Callable

import lark_oapi as lark
from lark_oapi.api.wiki.v2 import CreateSpaceNodeRequest, CreateSpaceNodeResponse, Node
from lark_oapi.api.docx.v1 import (
    CreateDocumentBlockChildrenRequest,
    CreateDocumentBlockChildrenRequestBody,
)

from ..utils.md_heading_parser import markdown_headings_to_blocks
from ..utils.config import config

logger = logging.getLogger(__name__)


@contextmanager
def no_proxy():
    """临时禁用代理的上下文管理器"""
    proxy_vars = ['http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY']
    original_proxies = {}
    
    # 保存并删除代理环境变量
    for var in proxy_vars:
        if var in os.environ:
            original_proxies[var] = os.environ[var]
            del os.environ[var]
    
    try:
        yield
    finally:
        # 恢复代理环境变量
        for var, value in original_proxies.items():
            os.environ[var] = value


class FeishuService:
    """飞书文档服务"""

    def __init__(self):
        # 检查必要的配置
        if not all([
            config.feishu_app_id,
            config.feishu_app_secret,
            config.feishu_space_id
        ]):
            raise ValueError("飞书配置不完整，请检查 FEISHU_APP_ID, FEISHU_APP_SECRET, FEISHU_SPACE_ID")
        
        self.client = (
            lark.Client.builder()
            .app_id(config.feishu_app_id)
            .app_secret(config.feishu_app_secret)
            .log_level(lark.LogLevel.INFO)
            .build()
        )

    async def create_doc(self, title: str, parent_node_token: Optional[str] = None, log_callback: Optional[Callable] = None) -> Optional[str]:
        """创建飞书文档"""
        try:
            request = (
                CreateSpaceNodeRequest.builder()
                .space_id(config.feishu_space_id)
                .request_body(
                    Node.builder()
                    .obj_type("docx")
                    .node_type("origin")
                    .title(title)
                    .parent_node_token(parent_node_token or config.feishu_parent_node)
                    .build()
                )
                .build()
            )
            
            # 飞书是国内服务，不使用代理
            with no_proxy():
                response = self.client.wiki.v2.space_node.create(request)
            
            if not response.success():
                error_msg = f"创建文档失败 code={response.code} msg={response.msg}"
                await self._log(log_callback, f"❌ {error_msg}")
                return None
                
            doc_token = response.data.node.obj_token
            await self._log(log_callback, f"✅ 创建飞书文档成功: {title}")
            return doc_token
            
        except Exception as e:
            error_msg = f"创建飞书文档异常: {str(e)}"
            await self._log(log_callback, f"❌ {error_msg}")
            logger.error(error_msg, exc_info=True)
            return None

    async def write_markdown(self, document_id: str, md_text: str, log_callback: Optional[Callable] = None) -> bool:
        """将 Markdown 写入飞书文档"""
        try:
            blocks = markdown_headings_to_blocks(md_text)
            await self._log(log_callback, f"📝 解析Markdown生成 {len(blocks)} 个内容块")
            
            # 飞书接口单次最多 50 blocks
            CHUNK_SIZE = 50
            success = True
            
            for i in range(0, len(blocks), CHUNK_SIZE):
                chunk = blocks[i : i + CHUNK_SIZE]
                await self._log(log_callback, f"📤 上传第 {i//CHUNK_SIZE + 1} 批内容块 ({len(chunk)} 个)")
                
                req = (
                    CreateDocumentBlockChildrenRequest.builder()
                    .document_id(document_id)
                    .block_id(document_id)
                    .request_body(CreateDocumentBlockChildrenRequestBody.builder().children(chunk).build())
                    .build()
                )
                
                # 飞书是国内服务，不使用代理
                with no_proxy():
                    resp = self.client.docx.v1.document_block_children.create(req)
                
                if not resp.success():
                    error_msg = f"写入文档失败 code={resp.code} msg={resp.msg}"
                    await self._log(log_callback, f"❌ {error_msg}")
                    success = False
                    break
                    
            if success:
                await self._log(log_callback, f"✅ Markdown内容写入完成")
            
            return success
            
        except Exception as e:
            error_msg = f"写入Markdown异常: {str(e)}"
            await self._log(log_callback, f"❌ {error_msg}")
            logger.error(error_msg, exc_info=True)
            return False

    async def create_and_write(self, title: str, md_text: str, parent_node_token: Optional[str] = None, log_callback: Optional[Callable] = None) -> Optional[str]:
        """创建文档并写入内容"""
        doc_id = await self.create_doc(title, parent_node_token, log_callback)
        if doc_id:
            success = await self.write_markdown(doc_id, md_text, log_callback)
            if success:
                return doc_id
        return None

    async def upload_markdown_report(self, md_path: str, start_time: datetime, log_callback: Optional[Callable] = None) -> Optional[str]:
        """读取 Markdown 文件并上传到飞书，返回文档 token"""
        try:
            md_file = Path(md_path)
            if not md_file.exists():
                await self._log(log_callback, f"❌ Markdown文件不存在: {md_path}")
                return None
                
            await self._log(log_callback, f"📖 读取Markdown文件: {md_file.name}")
            md_text = md_file.read_text(encoding='utf-8')
            
            title = f"直播报告 {start_time.strftime('%Y-%m-%d %H:%M')}"
            
            doc_token = await self.create_and_write(title, md_text, None, log_callback)
            
            if doc_token:
                # 生成文档链接
                doc_url = f"https://lzhuutl7pzi.feishu.cn/docx/{doc_token}"
                await self._log(log_callback, f"🎉 飞书文档创建成功: {doc_url}")
                return doc_token
            else:
                await self._log(log_callback, f"❌ 飞书文档创建失败")
                return None
                
        except Exception as e:
            error_msg = f"上传飞书文档异常: {str(e)}"
            await self._log(log_callback, f"❌ {error_msg}")
            logger.error(error_msg, exc_info=True)
            return None

    async def _log(self, callback: Optional[Callable], message: str):
        """记录日志"""
        if callback:
            await callback(message)
        logger.info(message) 