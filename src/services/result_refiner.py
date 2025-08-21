"""
结果聚合器 - 使用OpenAI对多个Gemini分析结果进行聚合，生成Markdown报告
"""
import asyncio
import json
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional, Callable
from datetime import datetime
import glob
import os

logger = logging.getLogger(__name__)

class ResultRefiner:
    """结果聚合器"""
    
    def __init__(self, 
                 output_dir: str = "/data/output",
                 openai_api_key: Optional[str] = None,
                 openai_model: str = "gpt-4",
                 openai_base_url: Optional[str] = None,
                 proxy_config: Optional[str] = None):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)
        
        self.openai_api_key = openai_api_key
        self.openai_model = openai_model
        self.openai_base_url = openai_base_url
        self.proxy_config = proxy_config
        
        # 聚合配置
        self.skip_existing_refine = True
        self.request_timeout = 300  # 5分钟
        
    async def refine_analysis_results(
        self,
        analysis_files: List[str],
        task_name: str,
        start_time: Optional[datetime] = None,
        progress_callback: Optional[Callable[[int, str], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None
    ) -> Optional[str]:
        """
        聚合多个Gemini分析结果，生成Markdown报告
        
        Args:
            analysis_files: 分析结果文件路径列表
            task_name: 任务名称
            start_time: 开始时间
            progress_callback: 进度回调
            log_callback: 日志回调
            
        Returns:
            生成的Markdown报告文件路径，如果聚合失败则返回None
        """
        if not self.openai_api_key:
            await self._log(log_callback, "⚠️ 未配置OpenAI API密钥，跳过结果聚合")
            return None
            
        try:
            await self._log(log_callback, f"🔄 开始聚合 {len(analysis_files)} 个分析结果")
            await self._progress(progress_callback, 0, "开始结果聚合")
            
            # 生成输出文件名
            if start_time:
                start_ts_str = start_time.strftime("%Y%m%d_%H%M")
            else:
                start_ts_str = datetime.now().strftime("%Y%m%d_%H%M")
            
            run_ts = datetime.now().strftime("%H%M%S")
            output_file = self.output_dir / f"{task_name}_openai_report_{start_ts_str}_{run_ts}.md"
            
            # 检查是否跳过已存在的报告
            if self.skip_existing_refine:
                await self._log(log_callback, f"🔍 检查已存在报告: {task_name}_openai_report_{start_ts_str}_*.md")
                existing_report = self._find_existing_report(task_name, start_ts_str)
                if existing_report:
                    await self._log(log_callback, f"⏭️ 跳过已存在的聚合报告: {existing_report}")
                    return existing_report
                else:
                    await self._log(log_callback, f"📝 未找到已存在报告，将生成新报告")
            
            # 读取分析结果
            await self._progress(progress_callback, 20, "读取分析结果")
            merged_sections = await self._read_analysis_files(analysis_files, log_callback)
            
            if not merged_sections:
                await self._log(log_callback, "❌ 没有有效的分析结果可以聚合")
                return None
            
            # 调用OpenAI进行聚合
            await self._progress(progress_callback, 50, "调用OpenAI聚合")
            report_content = await self._call_openai_for_aggregation(merged_sections, log_callback)
            
            if not report_content:
                await self._log(log_callback, "❌ OpenAI聚合失败")
                return None
            
            # 保存报告
            await self._progress(progress_callback, 90, "保存聚合报告")
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write(report_content)
            
            await self._progress(progress_callback, 100, "结果聚合完成")
            await self._log(log_callback, f"✅ 聚合报告生成完成: {output_file}")
            
            return str(output_file)
            
        except Exception as e:
            error_msg = f"结果聚合失败: {str(e)}"
            await self._log(log_callback, f"❌ {error_msg}")
            return None
    
    async def _read_analysis_files(self, analysis_files: List[str], log_callback: Optional[Callable]) -> List[str]:
        """读取分析文件内容"""
        merged_sections = []
        
        for idx, file_path in enumerate(analysis_files, start=1):
            try:
                await self._log(log_callback, f"📖 读取分析文件 {idx}: {Path(file_path).name}")
                
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                # 提取分析内容 - AI分析器生成的格式
                analysis_content = ""
                if isinstance(data, dict):
                    # 直接从JSON中获取analysis字段
                    analysis_content = data.get('analysis', '')
                    
                    # 获取配置描述
                    config = data.get('config', {})
                    config_desc = config.get('description', f'配置{idx}')
                
                if analysis_content:
                    # 使用方案X格式，与原始脚本保持一致
                    section_title = f"# 方案{idx}"
                    
                    # 调整内容中的标题层级（如果有的话）
                    adjusted_content = self._adjust_header_levels(analysis_content)
                    
                    merged_sections.append(f"{section_title}\n\n{adjusted_content}")
                    await self._log(log_callback, f"✅ 成功读取方案{idx}内容: {len(analysis_content)} 字符")
                else:
                    await self._log(log_callback, f"⚠️ 文件 {file_path} 中没有找到analysis字段")
                    
            except Exception as e:
                await self._log(log_callback, f"❌ 读取分析文件失败 {file_path}: {e}")
                continue
        
        await self._log(log_callback, f"📋 总共读取到 {len(merged_sections)} 个有效分析结果")
        return merged_sections
    
    def _adjust_header_levels(self, content: str) -> str:
        """调整内容中的标题层级，将#标题转为##标题"""
        lines = content.split('\n')
        adjusted_lines = []
        
        for line in lines:
            # 如果行以#开头，增加一个#
            if line.startswith('#'):
                adjusted_lines.append('#' + line)
            else:
                adjusted_lines.append(line)
        
        return '\n'.join(adjusted_lines)
    
    async def _call_openai_for_aggregation(self, sections: List[str], log_callback: Optional[Callable]) -> Optional[str]:
        """调用OpenAI进行聚合"""
        try:
            # 构建系统提示
            system_prompt = self._get_system_prompt()
            
            # 合并所有分析内容
            joined_text = "\n\n".join(sections)
            
            await self._log(log_callback, f"📤 调用 {self.openai_model} 进行聚合，内容长度: {len(joined_text)} 字符")
            
            # 导入openai库
            try:
                import openai
                from openai import AsyncOpenAI
                import httpx
            except ImportError:
                await self._log(log_callback, "❌ 未安装openai库，无法进行聚合")
                return None
            
            # 配置代理
            http_client = None
            if self.proxy_config:
                proxy_url = self.proxy_config
                if isinstance(self.proxy_config, dict):
                    proxy_url = self.proxy_config.get('http') or self.proxy_config.get('https', '')
                
                if proxy_url:
                    http_client = httpx.AsyncClient(
                        proxies=proxy_url,
                        timeout=self.request_timeout
                    )
            
            # 创建客户端
            client_kwargs = {
                "api_key": self.openai_api_key,
                "timeout": self.request_timeout
            }
            
            if self.openai_base_url:
                client_kwargs["base_url"] = self.openai_base_url
                
            if http_client:
                client_kwargs["http_client"] = http_client
                
            client = AsyncOpenAI(**client_kwargs)
            
            # 调用API
            response = await client.chat.completions.create(
                model=self.openai_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": joined_text}
                ],
                temperature=0.7,
                max_tokens=16384  # 增加到16K tokens，支持更长的聚合报告
            )
            
            # 提取回复内容
            if response.choices and response.choices[0].message:
                content = response.choices[0].message.content
                await self._log(log_callback, f"✅ OpenAI聚合完成，生成内容长度: {len(content)} 字符")
                return content
            else:
                await self._log(log_callback, "❌ OpenAI返回空响应")
                return None
                
        except Exception as e:
            await self._log(log_callback, f"❌ OpenAI聚合调用失败: {e}")
            return None
        finally:
            if http_client:
                await http_client.aclose()
    
    def _get_system_prompt(self) -> str:
        """获取系统提示词 - 与原始脚本保持一致"""
        return """# 系统提示（聚合报告专用）
你是一名资深直播内容分析师。现在给你来自同一段直播的多轮 *原始分析文本*，请仅做格式整理：

1. **不要修改任何原文内容**（包括错别字、标点、措辞等），仅在 Markdown 层面排版。
2. 将每一份分析结果视为一个一级标题（`# 方案1`、`# 方案2` …）。
3. 如果分析结果内部已包含 `#` 等标题，则将其标题层级整体 +1（例如 `#` ➜ `##`、`##` ➜ `###`）。
4. 输出必须是 **纯 Markdown**，不得包含代码块或额外说明。
5. 保持中文。

开始整理："""
    
    def _find_existing_report(self, task_name: str, start_ts_str: str) -> Optional[str]:
        """查找已存在的报告"""
        pattern = str(self.output_dir / f"{task_name}_openai_report_{start_ts_str}_*.md")
        files = sorted(glob.glob(pattern))
        return files[-1] if files else None
    
    async def _progress(self, callback: Optional[Callable], progress: int, message: str):
        """更新进度"""
        if callback:
            await callback(progress, message)
    
    async def _log(self, callback: Optional[Callable], message: str):
        """记录日志"""
        if callback:
            await callback(message)
        logger.info(message) 