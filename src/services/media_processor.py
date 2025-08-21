"""
媒体处理器 - 调用完整的音频和弹幕处理流程
专门负责音频提取、弹幕清理等媒体文件处理工作
"""
import asyncio
import shutil
import os
from pathlib import Path
from typing import List, Dict, Any, Optional, Callable
import logging
from datetime import datetime

from .audio_processor import AudioProcessor
from .danmaku_processor import DanmakuProcessor
from .ai_analyzer import AIAnalyzer

logger = logging.getLogger(__name__)

class MediaProcessor:
    """媒体处理器 - 调用完整音频和弹幕处理流程"""
    
    def __init__(self, output_dir: str = "/data/output"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)
        
        # 初始化处理器
        self.audio_processor = AudioProcessor(output_dir)
        self.danmaku_processor = DanmakuProcessor(output_dir)
        
        # 初始化AI分析器（可选）
        try:
            self.ai_analyzer = AIAnalyzer()
        except Exception as e:
            logger.warning(f"AI分析器初始化失败: {e}")
            self.ai_analyzer = None
        
        logger.info("✅ 媒体处理器初始化完成")
    
    async def process_segments(
        self,
        segments: List[Dict[str, Any]],
        task_name: str,
        merge_as_one: bool = True,
        progress_callback: Optional[Callable[[int, str], Any]] = None,
        log_callback: Optional[Callable[[str], Any]] = None
    ) -> Dict[str, Any]:
        """
        完整处理录播片段 - 音频提取、弹幕处理、AI分析和结果聚合
        
        Args:
            segments: 片段列表，每个包含 video_path, danmaku_path 等
            task_name: 任务名称
            merge_as_one: 是否合并为一个文件
            progress_callback: 进度回调函数
            log_callback: 日志回调函数
        
        Returns:
            处理结果
        """
        try:
            await self._log(log_callback, f"🚀 开始完整处理 {len(segments)} 个片段")
            
            # 使用ProcessingService进行完整处理
            from .processing_service import ProcessingService
            processing_service = ProcessingService()
            
            # 调用完整处理流程
            result = await processing_service.process_segments(
                segments=segments,
                task_name=task_name,
                progress_callback=progress_callback,
                log_callback=log_callback
            )
            
            return result
            
        except Exception as e:
            error_msg = f"处理失败: {str(e)}"
            await self._log(log_callback, f"❌ {error_msg}")
            return {
                'success': False,
                'message': error_msg,
                'error': str(e)
            }
    
    async def _progress(self, callback: Optional[Callable], progress: int, message: str):
        """更新进度"""
        if callback:
            await callback(progress, message)
    
    async def _log(self, callback: Optional[Callable], message: str):
        """记录日志"""
        if callback:
            await callback(message)
        logger.info(message) 