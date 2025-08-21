"""
完整的录播处理服务
集成音频处理、弹幕处理、AI分析和结果聚合的完整流程
"""
import asyncio
import logging
from pathlib import Path
from typing import Dict, Any, Optional, Callable, List
from datetime import datetime

from .recording_manager import RecordingManager
from .audio_processor import AudioProcessor
from .danmaku_processor import DanmakuProcessor
from .ai_analyzer import AIAnalyzer
from .result_refiner import ResultRefiner
from .feishu_service import FeishuService
from ..utils.config import config

logger = logging.getLogger(__name__)

class ProcessingService:
    """完整的录播处理服务"""
    
    def __init__(self):
        # 初始化各个处理器
        self.recording_manager = RecordingManager(
            recording_dir=config.recording_source_dir,
            segment_gap=config.get('recording.segment_gap', 1800)
        )
        
        self.audio_processor = AudioProcessor(output_dir=config.output_dir)
        self.danmaku_processor = DanmakuProcessor(output_dir=config.output_dir)
        self.ai_analyzer = AIAnalyzer()
        
        # 结果聚合器（可选，如果配置了OpenAI）
        self.result_refiner = None
        if config.openai_api_key:
            self.result_refiner = ResultRefiner(
                output_dir=config.output_dir,
                openai_api_key=config.openai_api_key,
                openai_model=config.openai_model,
                openai_base_url=config.openai_base_url,
                proxy_config=config.proxy_config
            )
        
        # 飞书服务（可选，如果启用了飞书上传）
        self.feishu_service = None
        if config.enable_feishu_upload:
            try:
                self.feishu_service = FeishuService()
            except Exception as e:
                logger.warning(f"飞书服务初始化失败: {e}")
                self.feishu_service = None
    
    async def process_latest_recording(
        self,
        progress_callback: Optional[Callable[[int, str], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None
    ) -> Dict[str, Any]:
        """
        处理最新的录播
        
        Args:
            progress_callback: 进度回调
            log_callback: 日志回调
            
        Returns:
            处理结果
        """
        try:
            await self._log(log_callback, "🚀 开始录播自动处理流程")
            await self._progress(progress_callback, 0, "查找最新录播")
            
            # 查找最新录播
            latest_session = self.recording_manager.get_latest_session()
            if not latest_session:
                await self._log(log_callback, "📭 没有找到可处理的录播")
                return {
                    'success': False,
                    'message': '没有找到可处理的录播',
                    'session': None
                }
            
            await self._log(log_callback, f"📹 找到最新录播: {latest_session.session_id}")
            await self._log(log_callback, f"🎞️ 包含 {len(latest_session.segments)} 个片段")
            await self._log(log_callback, f"📅 开始时间: {latest_session.start_time}")
            
            # 检查是否还在录制中
            if self.recording_manager.is_recording_active():
                await self._log(log_callback, "⏳ 检测到录制可能仍在进行中，等待稳定...")
                return {
                    'success': False,
                    'message': '录制可能仍在进行中，请稍后再试',
                    'session': latest_session.session_id
                }
            
            # 执行完整处理流程
            result = await self.process_recording_session(
                latest_session, 
                progress_callback=progress_callback,
                log_callback=log_callback
            )
            
            return result
            
        except Exception as e:
            error_msg = f"录播自动处理失败: {str(e)}"
            await self._log(log_callback, f"❌ {error_msg}")
            return {
                'success': False,
                'message': error_msg,
                'error': str(e)
            }
    
    async def process_recording_session(
        self,
        session,  # RecordingSession
        task_name: Optional[str] = None,
        progress_callback: Optional[Callable[[int, str], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None
    ) -> Dict[str, Any]:
        """
        处理指定的录播会话
        
        Args:
            session: 录播会话
            task_name: 任务名称（可选）
            progress_callback: 进度回调
            log_callback: 日志回调
            
        Returns:
            处理结果
        """
        try:
            # 生成任务名称 - 确保包含完整日期时间避免缓存冲突
            if not task_name:
                # 使用完整的日期时间格式，避免同月文件使用相同缓存
                start_str = session.start_time.strftime("%Y%m%d_%H%M%S")
                task_name = f"录播处理_{config.room_id}_{start_str}"
            
            await self._log(log_callback, f"🎯 开始处理录播会话: {session.session_id}")
            await self._progress(progress_callback, 5, "准备处理环境")
            
            # 准备文件列表
            video_files = session.video_files
            danmaku_files = session.danmaku_files
            
            await self._log(log_callback, f"📂 视频文件: {len(video_files)} 个")
            await self._log(log_callback, f"💬 弹幕文件: {len(danmaku_files)} 个")
            
            # 第一步：音频处理
            await self._progress(progress_callback, 10, "处理音频文件")
            audio_file = await self.audio_processor.process_video_batch(
                video_files=video_files,
                output_name=f"audio_{task_name}",
                progress_callback=self._create_sub_progress_callback(progress_callback, 10, 30),
                log_callback=log_callback
            )
            
            # 第二步：弹幕处理
            danmaku_file = None
            if danmaku_files:
                await self._progress(progress_callback, 30, "处理弹幕文件")
                danmaku_file = await self.danmaku_processor.process_danmaku_files(
                    danmaku_files=danmaku_files,
                    output_name=f"danmaku_{task_name}",
                    progress_callback=self._create_sub_progress_callback(progress_callback, 30, 40),
                    log_callback=log_callback
                )
            else:
                await self._log(log_callback, "⚠️ 没有找到弹幕文件，跳过弹幕处理")
            
            # 第三步：AI分析
            analysis_results = None
            if audio_file and danmaku_file:
                await self._progress(progress_callback, 40, "开始AI分析")
                analysis_results = await self.ai_analyzer.analyze_audio_and_danmaku(
                    audio_file=audio_file,
                    danmaku_file=danmaku_file,
                    progress_callback=self._create_sub_progress_callback(progress_callback, 40, 80),
                    log_callback=log_callback
                )
            else:
                await self._log(log_callback, "⚠️ 缺少音频或弹幕文件，跳过AI分析")
            
            # 第四步：结果聚合（可选）
            report_file = None
            if analysis_results and self.result_refiner:
                await self._progress(progress_callback, 80, "聚合分析结果")
                await self._log(log_callback, f"🔗 检查分析结果结构: {list(analysis_results.keys())}")
                
                # 详细调试分析结果结构
                if 'analysis_result' in analysis_results:
                    await self._log(log_callback, f"🔍 analysis_result的键: {list(analysis_results['analysis_result'].keys())}")
                
                # 提取分析结果文件路径 - 修复嵌套结构访问
                analysis_files = []
                if 'analysis_result' in analysis_results and 'batch_results' in analysis_results['analysis_result']:
                    batch_results = analysis_results['analysis_result']['batch_results']
                    await self._log(log_callback, f"📋 找到 {len(batch_results)} 个批量分析结果")
                    
                    for i, batch_result in enumerate(batch_results):
                        await self._log(log_callback, f"🔍 batch_result {i+1} 的键: {list(batch_result.keys())}")
                        if 'output_file' in batch_result:
                            file_path = batch_result['output_file']
                            analysis_files.append(file_path)
                            await self._log(log_callback, f"📄 添加分析文件 {i+1}: {Path(file_path).name}")
                elif 'batch_results' in analysis_results:
                    # 备用路径：直接在顶层
                    batch_results = analysis_results['batch_results']
                    await self._log(log_callback, f"📋 找到 {len(batch_results)} 个批量分析结果（顶层）")
                    
                    for i, batch_result in enumerate(batch_results):
                        await self._log(log_callback, f"🔍 batch_result {i+1} 的键: {list(batch_result.keys())}")
                        if 'output_file' in batch_result:
                            file_path = batch_result['output_file']
                            analysis_files.append(file_path)
                            await self._log(log_callback, f"📄 添加分析文件 {i+1}: {Path(file_path).name}")
                else:
                    await self._log(log_callback, "❌ 没有找到batch_results键，检查完整结构")
                    await self._log(log_callback, f"🔍 完整analysis_results结构: {analysis_results}")
                
                if analysis_files:
                    await self._log(log_callback, f"🎯 准备聚合 {len(analysis_files)} 个分析文件")
                    report_file = await self.result_refiner.refine_analysis_results(
                        analysis_files=analysis_files,
                        task_name=task_name,
                        start_time=session.start_time,
                        progress_callback=self._create_sub_progress_callback(progress_callback, 80, 90),
                        log_callback=log_callback
                    )
                    
                    # 第五步：上传飞书文档（可选）
                    feishu_doc_token = None
                    if report_file and self.feishu_service:
                        await self._progress(progress_callback, 90, "上传飞书文档")
                        await self._log(log_callback, f"📤 开始上传飞书文档")
                        
                        feishu_doc_token = await self.feishu_service.upload_markdown_report(
                            md_path=report_file,
                            start_time=session.start_time,
                            log_callback=log_callback
                        )
                        
                        if feishu_doc_token:
                            await self._log(log_callback, f"🎉 飞书文档上传成功: {feishu_doc_token}")
                        else:
                            await self._log(log_callback, f"⚠️ 飞书文档上传失败")
                else:
                    await self._log(log_callback, "⚠️ 没有找到可聚合的分析文件，检查分析结果结构")
            
            await self._progress(progress_callback, 100, "处理完成")
            await self._log(log_callback, "✅ 录播处理完成")
            
            # 构建结果
            result = {
                'success': True,
                'session_id': session.session_id,
                'task_name': task_name,
                'start_time': session.start_time.isoformat(),
                'output_directory': str(config.output_dir),
                'files': {
                    'audio': audio_file,
                    'danmaku': danmaku_file,
                    'report': report_file
                },
                'feishu_doc_token': feishu_doc_token if 'feishu_doc_token' in locals() else None,
                'analysis': analysis_results,
                'summary': {
                    'video_count': len(video_files),
                    'danmaku_count': len(danmaku_files),
                    'has_analysis': analysis_results is not None,
                    'has_report': report_file is not None
                }
            }
            
            return result
            
        except Exception as e:
            error_msg = f"录播处理失败: {str(e)}"
            await self._log(log_callback, f"❌ {error_msg}")
            return {
                'success': False,
                'session_id': session.session_id if session else None,
                'message': error_msg,
                'error': str(e)
            }
    
    async def process_segments(
        self,
        segments: List[Dict[str, Any]],
        task_name: str,
        progress_callback: Optional[Callable[[int, str], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None
    ) -> Dict[str, Any]:
        """
        处理指定的录播片段
        
        Args:
            segments: 片段列表
            task_name: 任务名称
            progress_callback: 进度回调
            log_callback: 日志回调
            
        Returns:
            处理结果
        """
        try:
            await self._log(log_callback, f"🎬 开始处理 {len(segments)} 个录播片段")
            await self._progress(progress_callback, 5, "准备处理环境")
            
            # 提取开播时间（从所有选中文件中找最早的时间）
            segment_start_times = []
            import re
            
            await self._log(log_callback, f"🔍 从 {len(segments)} 个选中文件中提取开播时间")
            
            # 遍历所有segments，收集时间信息
            for i, segment in enumerate(segments, 1):
                video_path = segment.get('video_path') if isinstance(segment, dict) else getattr(segment, 'video_path', None)
                
                if not video_path:
                    continue
                    
                await self._log(log_callback, f"📂 处理文件 {i}: {Path(video_path).name}")
                
                # 优先从segments属性获取时间
                segment_time = None
                if hasattr(segment, 'start_time'):
                    segment_time = segment.start_time
                elif isinstance(segment, dict) and 'start_time' in segment:
                    segment_time = segment['start_time']
                
                if segment_time:
                    segment_start_times.append(segment_time)
                    await self._log(log_callback, f"📅 使用segment时间: {segment_time}")
                    continue
                
                # 使用与recording_manager相同的正确文件名解析模式
                # 文件名格式：录制-房间号-日期-时间-编号-标题.扩展名
                filename_match = re.search(r'录制-(\d+)-(\d{8})-(\d{6})-(\d+)-(.*)\.(flv|xml)', Path(video_path).name)
                if filename_match:
                    try:
                        room_id, date_str, time_str, segment_id, title, ext = filename_match.groups()
                        parsed_time = datetime.strptime(f"{date_str}{time_str}", "%Y%m%d%H%M%S")
                        segment_start_times.append(parsed_time)
                        await self._log(log_callback, f"📅 从文件名解析时间: {parsed_time} (标题: {title})")
                        continue
                    except ValueError as e:
                        await self._log(log_callback, f"⚠️ 时间解析失败: {date_str}{time_str} - {e}")
                else:
                    await self._log(log_callback, f"⚠️ 文件名格式不匹配录播格式: {Path(video_path).name}")
                
                # 如果文件名解析失败，跳过该文件（不使用修改时间）
                await self._log(log_callback, f"⚠️ 跳过无效文件: {Path(video_path).name}")
            
            # 使用最早的时间作为开播时间
            if segment_start_times:
                recording_start_time = min(segment_start_times)
                latest_time = max(segment_start_times)
                await self._log(log_callback, f"🕒 收集到 {len(segment_start_times)} 个时间点")
                await self._log(log_callback, f"🕒 最早时间: {recording_start_time}")
                await self._log(log_callback, f"🕒 最晚时间: {latest_time}")
                await self._log(log_callback, f"✅ 确定开播时间为: {recording_start_time}")
            else:
                recording_start_time = datetime.now()
                await self._log(log_callback, f"⚠️ 无法从任何文件中提取时间，使用当前时间: {recording_start_time}")
            
            # 提取文件路径
            video_files = []
            danmaku_files = []
            
            for segment in segments:
                video_path = segment.get('video_path') if isinstance(segment, dict) else getattr(segment, 'video_path', None)
                danmaku_path = segment.get('danmaku_path') if isinstance(segment, dict) else getattr(segment, 'danmaku_path', None)
                
                if video_path and Path(video_path).exists():
                    video_files.append(video_path)
                    
                if danmaku_path and Path(danmaku_path).exists():
                    danmaku_files.append(danmaku_path)
            
            await self._log(log_callback, f"📂 有效视频文件: {len(video_files)} 个")
            await self._log(log_callback, f"💬 有效弹幕文件: {len(danmaku_files)} 个")
            
            # 第一步：音频处理
            await self._progress(progress_callback, 10, "处理音频文件")
            audio_file = await self.audio_processor.process_video_batch(
                video_files=video_files,
                output_name=f"audio_{task_name}",
                progress_callback=self._create_sub_progress_callback(progress_callback, 10, 30),
                log_callback=log_callback
            )
            
            # 第二步：弹幕处理
            danmaku_file = None
            if danmaku_files:
                await self._progress(progress_callback, 30, "处理弹幕文件")
                danmaku_file = await self.danmaku_processor.process_danmaku_files(
                    danmaku_files=danmaku_files,
                    output_name=f"danmaku_{task_name}",
                    progress_callback=self._create_sub_progress_callback(progress_callback, 30, 40),
                    log_callback=log_callback
                )
            
            # 第三步：AI分析
            analysis_results = None
            if audio_file and danmaku_file:
                await self._progress(progress_callback, 40, "开始AI分析")
                analysis_results = await self.ai_analyzer.analyze_audio_and_danmaku(
                    audio_file=audio_file,
                    danmaku_file=danmaku_file,
                    progress_callback=self._create_sub_progress_callback(progress_callback, 40, 80),
                    log_callback=log_callback
                )
            
            # 第四步：结果聚合（可选）
            report_file = None
            if analysis_results and self.result_refiner:
                await self._progress(progress_callback, 80, "聚合分析结果")
                await self._log(log_callback, f"🔗 检查分析结果结构: {list(analysis_results.keys())}")
                
                # 详细调试分析结果结构
                if 'analysis_result' in analysis_results:
                    await self._log(log_callback, f"🔍 analysis_result的键: {list(analysis_results['analysis_result'].keys())}")
                
                # 提取分析结果文件路径 - 修复嵌套结构访问
                analysis_files = []
                if 'analysis_result' in analysis_results and 'batch_results' in analysis_results['analysis_result']:
                    batch_results = analysis_results['analysis_result']['batch_results']
                    await self._log(log_callback, f"📋 找到 {len(batch_results)} 个批量分析结果")
                    
                    for i, batch_result in enumerate(batch_results):
                        await self._log(log_callback, f"🔍 batch_result {i+1} 的键: {list(batch_result.keys())}")
                        if 'output_file' in batch_result:
                            file_path = batch_result['output_file']
                            analysis_files.append(file_path)
                            await self._log(log_callback, f"📄 添加分析文件 {i+1}: {Path(file_path).name}")
                elif 'batch_results' in analysis_results:
                    # 备用路径：直接在顶层
                    batch_results = analysis_results['batch_results']
                    await self._log(log_callback, f"📋 找到 {len(batch_results)} 个批量分析结果（顶层）")
                    
                    for i, batch_result in enumerate(batch_results):
                        await self._log(log_callback, f"🔍 batch_result {i+1} 的键: {list(batch_result.keys())}")
                        if 'output_file' in batch_result:
                            file_path = batch_result['output_file']
                            analysis_files.append(file_path)
                            await self._log(log_callback, f"📄 添加分析文件 {i+1}: {Path(file_path).name}")
                else:
                    await self._log(log_callback, "❌ 没有找到batch_results键，检查完整结构")
                    await self._log(log_callback, f"🔍 完整analysis_results结构: {analysis_results}")
                
                if analysis_files:
                    await self._log(log_callback, f"🎯 准备聚合 {len(analysis_files)} 个分析文件")
                    report_file = await self.result_refiner.refine_analysis_results(
                        analysis_files=analysis_files,
                        task_name=task_name,
                        start_time=datetime.now(),
                        progress_callback=self._create_sub_progress_callback(progress_callback, 80, 90),
                        log_callback=log_callback
                    )
                    
                    # 第五步：上传飞书文档（可选）
                    feishu_doc_token = None
                    if report_file and self.feishu_service:
                        await self._progress(progress_callback, 90, "上传飞书文档")
                        await self._log(log_callback, f"📤 开始上传飞书文档")
                        
                        feishu_doc_token = await self.feishu_service.upload_markdown_report(
                            md_path=report_file,
                            start_time=recording_start_time,
                            log_callback=log_callback
                        )
                        
                        if feishu_doc_token:
                            await self._log(log_callback, f"🎉 飞书文档上传成功: {feishu_doc_token}")
                        else:
                            await self._log(log_callback, f"⚠️ 飞书文档上传失败")
            
            await self._progress(progress_callback, 100, "处理完成")
            await self._log(log_callback, "✅ 片段处理完成")
            
            return {
                'success': True,
                'task_name': task_name,
                'output_directory': str(config.output_dir),
                'files': {
                    'audio': audio_file,
                    'danmaku': danmaku_file,
                    'report': report_file
                },
                'feishu_doc_token': feishu_doc_token if 'feishu_doc_token' in locals() else None,
                'analysis': analysis_results,
                'summary': {
                    'segment_count': len(segments),
                    'video_count': len(video_files),
                    'danmaku_count': len(danmaku_files),
                    'has_analysis': analysis_results is not None,
                    'has_report': report_file is not None
                }
            }
            
        except Exception as e:
            error_msg = f"片段处理失败: {str(e)}"
            await self._log(log_callback, f"❌ {error_msg}")
            return {
                'success': False,
                'task_name': task_name,
                'message': error_msg,
                'error': str(e)
            }
    
    def _create_sub_progress_callback(self, 
                                    main_callback: Optional[Callable], 
                                    start_progress: int, 
                                    end_progress: int) -> Optional[Callable]:
        """创建子进度回调"""
        if not main_callback:
            return None
            
        async def sub_progress_callback(progress: int, message: str):
            # 将子进度映射到主进度范围
            mapped_progress = start_progress + (progress * (end_progress - start_progress)) // 100
            await main_callback(mapped_progress, message)
            
        return sub_progress_callback
    
    async def _progress(self, callback: Optional[Callable], progress: int, message: str):
        """更新进度"""
        if callback:
            await callback(progress, message)
    
    async def _log(self, callback: Optional[Callable], message: str):
        """记录日志"""
        if callback:
            await callback(message)
        logger.info(message) 