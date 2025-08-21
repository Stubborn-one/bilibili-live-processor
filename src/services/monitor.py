"""
直播监控服务
监控直播间状态，检测开播/关播事件
"""
import asyncio
import logging
import time
from datetime import datetime, timedelta
from typing import Optional, Callable, Dict, Any
import aiohttp
from enum import Enum
from pathlib import Path

from ..utils.config import config

logger = logging.getLogger(__name__)


class LiveStatus(Enum):
    """直播状态枚举"""
    OFFLINE = 0  # 未开播
    LIVE = 1     # 直播中
    REPLAY = 2   # 轮播中


class LiveMonitor:
    """直播监控器"""
    
    API_URL = "https://api.live.bilibili.com/room/v1/Room/get_info"
    
    def __init__(self, room_id: Optional[int] = None, task_manager=None):
        """
        初始化监控器
        
        Args:
            room_id: 直播间ID，默认从配置读取
            task_manager: TaskManager实例，用于自动处理
        """
        self.room_id = room_id or config.room_id
        self.last_status: Optional[LiveStatus] = None
        self.is_running = False
        self._session: Optional[aiohttp.ClientSession] = None
        
        # 保存TaskManager实例引用
        self._external_task_manager = task_manager
        
        # 配置
        self.poll_interval = config.get('monitor.poll_interval', 15)
        self.max_retries = config.get('monitor.max_retries', 3)
        self.connect_timeout = config.get('monitor.connect_timeout', 5)
        self.read_timeout = config.get('monitor.read_timeout', 90)
        
        # 事件回调
        self._on_live_start: Optional[Callable] = None
        self._on_live_end: Optional[Callable] = None
        
        # 自动处理相关 - 从配置文件读取初始状态
        self.auto_process_enabled = config.auto_process_enabled
        self.live_start_time: Optional[datetime] = None
        self.live_end_time: Optional[datetime] = None
        
        # 添加最后检查时间跟踪
        self.last_check_time: Optional[datetime] = None
        
    async def start(self):
        """启动监控"""
        if self.is_running:
            logger.warning("监控器已在运行")
            return
            
        self.is_running = True
        logger.info(f"🎬 开始监控直播间 {self.room_id}")
        logger.info(f"⚙️ 监控配置 - 轮询间隔: {self.poll_interval}秒, 自动处理: {'✅' if self.auto_process_enabled else '❌'}")
        logger.info(f"⏱️ 处理延时配置: {config.get('recording.cooldown_time', 300)}秒")
        
        # 创建会话
        self._session = aiohttp.ClientSession(
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": f"https://live.bilibili.com/{self.room_id}"
            }
        )
        
        # 开始监控循环
        await self._monitor_loop()
        
    async def stop(self):
        """停止监控"""
        self.is_running = False
        
        if self._session:
            await self._session.close()
            self._session = None
            
        logger.info("监控器已停止")
        
    async def _monitor_loop(self):
        """监控循环"""
        retry_count = 0
        logger.info(f"🔄 监控循环已启动，每 {self.poll_interval} 秒检查一次")
        
        while self.is_running:
            try:
                # 获取直播状态
                logger.debug(f"🔍 正在检查直播间 {self.room_id} 状态...")
                status = await self._get_live_status()
                
                if status is not None:
                    # 重置重试计数
                    if retry_count > 0:
                        logger.info(f"✅ 状态获取恢复正常（之前失败 {retry_count} 次）")
                        retry_count = 0
                    
                    # 更新最后检查时间
                    self.last_check_time = datetime.now()
                    
                    # 检测状态变化
                    await self._check_status_change(status)
                    
                    # 更新最后状态
                    self.last_status = status
                    logger.debug(f"📊 当前状态: {status.name}")
                else:
                    # 获取失败，增加重试计数
                    retry_count += 1
                    logger.warning(f"❌ 获取直播状态失败 (第 {retry_count}/{self.max_retries} 次)")
                    if retry_count >= self.max_retries:
                        logger.error(f"🚨 连续 {self.max_retries} 次获取状态失败")
                        
            except Exception as e:
                logger.error(f"监控循环异常: {e}")
                
            # 等待下次轮询
            await asyncio.sleep(self.poll_interval)
            
    async def _get_live_status(self) -> Optional[LiveStatus]:
        """获取直播状态"""
        if not self._session:
            return None
            
        try:
            timeout = aiohttp.ClientTimeout(
                connect=self.connect_timeout,
                total=self.read_timeout
            )
            
            async with self._session.get(
                self.API_URL,
                params={"room_id": self.room_id},
                timeout=timeout
            ) as response:
                response.raise_for_status()
                data = await response.json()
                
                if data.get("code") == 0:
                    live_status = data["data"]["live_status"]
                    return LiveStatus(live_status)
                else:
                    logger.error(f"API返回错误: {data}")
                    return None
                    
        except asyncio.TimeoutError:
            logger.error("获取直播状态超时")
            return None
        except Exception as e:
            logger.error(f"获取直播状态失败: {e}")
            return None
            
    async def _check_status_change(self, current_status: LiveStatus):
        """检查状态变化"""
        if self.last_status is None:
            # 首次检测，记录状态但不触发事件
            logger.info(f"📊 首次状态检查: {current_status.name}")
            return
            
        if current_status != self.last_status:
            # 状态发生变化
            logger.info(f"🔄 直播状态变化: {self.last_status.name} -> {current_status.name}")
            
            if current_status == LiveStatus.LIVE and self.last_status != LiveStatus.LIVE:
                # 开播
                logger.info(f"🎯 触发开播事件处理")
                await self._handle_live_start()
            elif current_status != LiveStatus.LIVE and self.last_status == LiveStatus.LIVE:
                # 关播
                logger.info(f"🎬 触发关播事件处理")
                await self._handle_live_end()
            
            # 重要：更新last_status以便下次检测
            self.last_status = current_status
        else:
            # 状态未变化，仅在debug模式下记录
            logger.debug(f"📊 状态保持: {current_status.name}")
                
    async def _handle_live_start(self):
        """处理开播事件"""
        self.live_start_time = datetime.now()
        logger.info(f"🎯 检测到开播事件")
        logger.info(f"📅 开播时间: {self.live_start_time.strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"🤖 自动处理状态: {'✅ 已启用' if self.auto_process_enabled else '❌ 禁用'}")
        
        if self._on_live_start:
            try:
                await self._on_live_start()
                logger.debug("✅ 开播回调函数执行完成")
            except Exception as e:
                logger.error(f"❌ 处理开播事件回调失败: {e}")
                
    async def _handle_live_end(self):
        """处理关播事件"""
        self.live_end_time = datetime.now()
        logger.info(f"🎬 检测到关播事件")
        logger.info(f"📅 关播时间: {self.live_end_time.strftime('%Y-%m-%d %H:%M:%S')}")
        
        if self.live_start_time:
            duration = self.live_end_time - self.live_start_time
            logger.info(f"⏱️ 直播时长: {duration}")
        
        # 调用用户注册的关播回调
        if self._on_live_end:
            try:
                await self._on_live_end()
                logger.debug("✅ 关播回调函数执行完成")
            except Exception as e:
                logger.error(f"❌ 处理关播事件回调失败: {e}")
        
        # 自动处理录播
        if self.auto_process_enabled and self.live_start_time:
            logger.info(f"🚀 触发自动处理录播功能")
            try:
                await self._auto_process_recordings()
            except Exception as e:
                logger.error(f"❌ 自动处理录播失败: {e}")
        elif not self.auto_process_enabled:
            logger.info(f"⏸️ 自动处理功能未启用，跳过录播处理")
        elif not self.live_start_time:
            logger.warning(f"⚠️ 缺少开播时间，跳过录播处理")
    
    async def _auto_process_recordings(self):
        """自动处理录播"""
        if not self.live_start_time or not self.live_end_time:
            logger.warning("⚠️ 缺少开播或关播时间，无法自动处理")
            return
        
        logger.info("🎬 开始自动处理录播流程")
        logger.info(f"📅 开播时间: {self.live_start_time.strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"📅 关播时间: {self.live_end_time.strftime('%Y-%m-%d %H:%M:%S')}")
        
        # 等待录制文件稳定
        stabilize_wait = config.get('recording.cooldown_time', 300)
        logger.info(f"⏳ 开始等待录制文件稳定，延时 {stabilize_wait} 秒 ({stabilize_wait//60}分{stabilize_wait%60}秒)")
        logger.info(f"🕐 等待开始时间: {datetime.now().strftime('%H:%M:%S')}")
        
        # 添加进度日志
        for i in range(stabilize_wait):
            await asyncio.sleep(1)
            if i > 0 and (i % 60 == 0 or i == stabilize_wait - 1):  # 每分钟或最后一秒输出进度
                remaining = stabilize_wait - i - 1
                logger.info(f"⌛ 等待进度: {i+1}/{stabilize_wait}秒，剩余 {remaining//60}分{remaining%60}秒")
        
        logger.info(f"✅ 等待完成，开始查找录播文件 (结束时间: {datetime.now().strftime('%H:%M:%S')})")
        
        # 查找时间段内的录播文件
        from .recording_manager import RecordingManager
        from .processing_service import ProcessingService
        
        recording_manager = RecordingManager(
            recording_dir=config.recording_source_dir,
            segment_gap=config.get('recording.segment_gap', 1800)
        )
        
        # 添加时间buffer，确保能囊括所有录播
        time_buffer_minutes = config.get('monitor.time_buffer_minutes', 10)  # 前后各留buffer
        start_time_with_buffer = self.live_start_time - timedelta(minutes=time_buffer_minutes)
        end_time_with_buffer = self.live_end_time + timedelta(minutes=time_buffer_minutes)
        
        logger.info(f"📂 查找录播文件...")
        logger.info(f"📅 搜索时间范围: {start_time_with_buffer.strftime('%Y-%m-%d %H:%M:%S')} ~ {end_time_with_buffer.strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"⏰ 时间缓冲区: 前后各 {time_buffer_minutes} 分钟")
        logger.info(f"📁 录播目录: {config.recording_source_dir}")
        
        # 查找匹配的录播片段
        matching_segments = self._find_segments_in_timerange(
            recording_manager, 
            start_time_with_buffer, 
            end_time_with_buffer
        )
        
        if not matching_segments:
            logger.warning("⚠️ 未找到匹配的录播片段")
            logger.info(f"🔍 建议检查:")
            logger.info(f"   - 录播目录是否正确: {config.recording_source_dir}")
            logger.info(f"   - 时间范围是否合适: {time_buffer_minutes}分钟缓冲区")
            logger.info(f"   - 录播文件命名格式是否正确")
            return
        
        logger.info(f"✅ 找到 {len(matching_segments)} 个匹配的录播片段")
        
        # 输出找到的片段详情
        for i, seg in enumerate(matching_segments, 1):
            logger.info(f"   📼 片段 {i}: {Path(seg.video_path).name}")
            logger.info(f"       📅 开始时间: {seg.start_time.strftime('%Y-%m-%d %H:%M:%S') if hasattr(seg, 'start_time') and seg.start_time else '未知'}")
            logger.info(f"       💾 文件大小: {Path(seg.video_path).stat().st_size / 1024 / 1024 / 1024:.2f}GB")
        
        # 生成任务名称
        start_str = self.live_start_time.strftime("%Y%m%d_%H%M%S")
        task_name = f"自动处理_{config.room_id}_{start_str}"
        
        logger.info(f"🚀 开始启动处理任务")
        logger.info(f"📝 任务名称: {task_name}")
        
        # 启动处理服务
        processing_service = ProcessingService()
        
        async def log_callback(message: str):
            logger.info(f"[自动处理] {message}")
        
        # 转换为字典格式
        segments_data = []
        total_size = 0
        for seg in matching_segments:
            file_size = Path(seg.video_path).stat().st_size
            total_size += file_size
            segments_data.append({
                'video_path': seg.video_path,
                'danmaku_path': seg.danmaku_path,
                'start_time': seg.start_time
            })
        
        logger.info(f"📊 处理统计:")
        logger.info(f"   - 片段数量: {len(segments_data)}")
        logger.info(f"   - 总文件大小: {total_size / 1024 / 1024 / 1024:.2f}GB")
        logger.info(f"   - 预计处理时间: 根据文件大小和AI分析配置而定")
        
        logger.info(f"⚡ 通过任务管理器创建处理任务...")
        
        # 通过TaskManager创建任务，而不是直接处理
        try:
            # 导入TaskManager和MediaProcessor
            from .task_manager import TaskManager
            from .media_processor import MediaProcessor
            
            # 使用外部传入的TaskManager实例，或创建新的
            if self._external_task_manager:
                task_manager = self._external_task_manager
                logger.info(f"🔗 使用外部TaskManager实例: {id(task_manager)}")
            else:
                task_manager = TaskManager()
                logger.info(f"⚠️ 创建新TaskManager实例: {id(task_manager)}")
            
            media_processor = MediaProcessor(output_dir=config.output_dir)
            
            # 生成任务ID
            import time
            task_id = f"auto_{int(time.time())}"
            
            # 创建任务
            task = await task_manager.create_task(
                task_id=task_id,
                task_name=task_name,
                segments_count=len(segments_data),
                total_size_gb=total_size / 1024 / 1024 / 1024
            )
            
            logger.info(f"📝 已创建任务: {task_id} - {task_name}")
            logger.info(f"💻 任务将在后台处理，可在任务中心查看进度")
            
            # 在后台处理任务
            async def process_in_background():
                try:
                    await task_manager.update_task_status(task_id, "processing", "🚀 开始自动处理录播")
                    
                    # 使用媒体处理器处理
                    result = await media_processor.process_segments(
                        segments=segments_data,
                        task_name=task_name,
                        merge_as_one=True,  # 自动处理默认合并
                        progress_callback=lambda progress, msg: task_manager.update_task_progress(task_id, progress, msg),
                        log_callback=lambda msg: task_manager.add_task_log(task_id, f"[自动] {msg}")
                    )
                    
                    await task_manager.complete_task(task_id, f"🎉 自动处理完成 - 输出目录: {result.get('output_directory', 'N/A')}")
                    logger.info(f"🎉 自动处理任务完成: {task_id}")
                    
                except Exception as e:
                    logger.error(f"💥 自动处理任务失败: {e}")
                    await task_manager.fail_task(task_id, str(e))
            
            # 启动后台任务
            asyncio.create_task(process_in_background())
            
        except Exception as e:
            logger.error(f"💥 创建自动处理任务失败: {e}")
            import traceback
            logger.error(f"📋 详细错误信息:\n{traceback.format_exc()}")
    
    def _find_segments_in_timerange(self, recording_manager, start_time: datetime, end_time: datetime):
        """在指定时间范围内查找录播片段"""
        try:
            # 获取所有片段
            all_segments = recording_manager._scan_segments()
            
            # 过滤时间范围内的片段
            matching_segments = []
            for segment in all_segments:
                # 检查片段开始时间是否在范围内
                if start_time <= segment.start_time <= end_time:
                    matching_segments.append(segment)
                    logger.info(f"匹配片段: {segment.title} ({segment.start_time})")
            
            # 按时间排序
            matching_segments.sort(key=lambda x: x.start_time)
            return matching_segments
            
        except Exception as e:
            logger.error(f"查找录播片段失败: {e}")
            return []
                
    def on_live_start(self, callback: Callable):
        """设置开播回调"""
        self._on_live_start = callback
        return callback
        
    def on_live_end(self, callback: Callable):
        """设置关播回调"""
        self._on_live_end = callback
        return callback
        
    async def get_room_info(self) -> Optional[Dict[str, Any]]:
        """获取直播间信息"""
        if not self._session:
            return None
            
        try:
            async with self._session.get(
                self.API_URL,
                params={"room_id": self.room_id}
            ) as response:
                response.raise_for_status()
                data = await response.json()
                
                if data.get("code") == 0:
                    return data["data"]
                return None
                
        except Exception as e:
            logger.error(f"获取直播间信息失败: {e}")
            return None 