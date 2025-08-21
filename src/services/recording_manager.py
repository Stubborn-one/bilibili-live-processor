"""
录播文件管理器
负责扫描、分组和管理bililive-recorder的录播文件
"""
import os
import re
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging

logger = logging.getLogger(__name__)


@dataclass
class RecordingSegment:
    """录播分段信息"""
    video_path: str
    danmaku_path: Optional[str]
    start_time: datetime
    file_size: int
    duration: Optional[float] = None
    title: str = ""
    segment_id: str = ""


@dataclass
class RecordingSession:
    """一场完整的录播（可能包含多个分段）"""
    session_id: str
    segments: List[RecordingSegment]
    start_time: datetime
    end_time: Optional[datetime]
    total_duration: float
    title: str
    
    @property
    def video_files(self) -> List[str]:
        """获取所有视频文件路径"""
        return [seg.video_path for seg in self.segments]
    
    @property
    def danmaku_files(self) -> List[str]:
        """获取所有弹幕文件路径"""
        return [seg.danmaku_path for seg in self.segments if seg.danmaku_path]


class RecordingManager:
    """录播文件管理器"""
    
    # 文件名模式：录制-房间号-日期-时间-编号-标题.扩展名
    FILE_PATTERN = re.compile(
        r'录制-(\d+)-(\d{8})-(\d{6})-(\d+)-(.*)\.(flv|xml)'
    )
    
    def __init__(self, recording_dir: str, segment_gap: int = 1800):
        """
        初始化录播管理器
        
        Args:
            recording_dir: 录播文件目录
            segment_gap: 分段间隔（秒），超过此间隔认为是新的直播
        """
        self.recording_dir = Path(recording_dir)
        self.segment_gap = timedelta(seconds=segment_gap)
        
    def scan_recordings(self, 
                       start_date: Optional[datetime] = None,
                       end_date: Optional[datetime] = None) -> List[RecordingSession]:
        """
        扫描录播文件并分组
        
        Args:
            start_date: 开始日期（可选）
            end_date: 结束日期（可选）
            
        Returns:
            录播会话列表
        """
        if not self.recording_dir.exists():
            logger.warning(f"录播目录不存在: {self.recording_dir}")
            return []
            
        # 扫描所有文件
        segments = self._scan_segments()
        
        # 按日期过滤
        if start_date or end_date:
            segments = self._filter_by_date(segments, start_date, end_date)
            
        # 分组为会话
        sessions = self._group_segments(segments)
        
        return sessions
        
    def _scan_segments(self) -> List[RecordingSegment]:
        """扫描所有录播分段"""
        segments = []
        video_files = {}
        danmaku_files = {}
        
        # 扫描所有文件
        for file_path in self.recording_dir.iterdir():
            if not file_path.is_file():
                continue
                
            match = self.FILE_PATTERN.match(file_path.name)
            if not match:
                continue
                
            room_id, date_str, time_str, segment_id, title, ext = match.groups()
            
            # 构建时间戳
            try:
                start_time = datetime.strptime(f"{date_str}{time_str}", "%Y%m%d%H%M%S")
            except ValueError:
                logger.warning(f"无法解析时间: {date_str} {time_str}")
                continue
                
            # 生成唯一键
            key = f"{room_id}_{date_str}_{time_str}_{segment_id}"
            
            if ext == 'flv':
                video_files[key] = (file_path, start_time, title, segment_id)
            elif ext == 'xml':
                danmaku_files[key] = file_path
                
        # 匹配视频和弹幕文件
        for key, (video_path, start_time, title, segment_id) in video_files.items():
            segment = RecordingSegment(
                video_path=str(video_path),
                danmaku_path=str(danmaku_files.get(key)) if key in danmaku_files else None,
                start_time=start_time,
                file_size=video_path.stat().st_size,
                title=title,
                segment_id=segment_id
            )
            segments.append(segment)
            
        # 按开始时间排序
        segments.sort(key=lambda x: x.start_time)
        
        return segments
        
    def _filter_by_date(self, 
                       segments: List[RecordingSegment],
                       start_date: Optional[datetime],
                       end_date: Optional[datetime]) -> List[RecordingSegment]:
        """按日期过滤分段"""
        filtered = []
        
        for segment in segments:
            if start_date and segment.start_time < start_date:
                continue
            if end_date and segment.start_time > end_date:
                continue
            filtered.append(segment)
            
        return filtered
        
    def _group_segments(self, segments: List[RecordingSegment]) -> List[RecordingSession]:
        """将分段分组为会话"""
        if not segments:
            return []
            
        sessions = []
        current_session_segments = []
        
        for i, segment in enumerate(segments):
            if not current_session_segments:
                # 第一个分段
                current_session_segments.append(segment)
            else:
                # 检查是否属于同一场直播
                last_segment = current_session_segments[-1]
                time_gap = segment.start_time - last_segment.start_time
                
                if time_gap <= self.segment_gap:
                    # 属于同一场直播
                    current_session_segments.append(segment)
                else:
                    # 新的直播，保存当前会话
                    session = self._create_session(current_session_segments)
                    sessions.append(session)
                    current_session_segments = [segment]
                    
        # 保存最后一个会话
        if current_session_segments:
            session = self._create_session(current_session_segments)
            sessions.append(session)
            
        return sessions
        
    def _create_session(self, segments: List[RecordingSegment]) -> RecordingSession:
        """创建录播会话"""
        # 生成会话ID（使用第一个分段的时间）
        session_id = segments[0].start_time.strftime("%Y%m%d_%H%M%S")
        
        # 计算总时长（暂时使用文件大小估算）
        total_size = sum(seg.file_size for seg in segments)
        # 假设码率为 5Mbps
        estimated_duration = total_size * 8 / (5 * 1024 * 1024)
        
        # 使用第一个分段的标题
        title = segments[0].title or f"直播录像 {session_id}"
        
        return RecordingSession(
            session_id=session_id,
            segments=segments,
            start_time=segments[0].start_time,
            end_time=None,  # 需要解析视频文件才能确定
            total_duration=estimated_duration,
            title=title
        )
        
    def get_latest_session(self) -> Optional[RecordingSession]:
        """获取最新的录播会话"""
        sessions = self.scan_recordings()
        return sessions[-1] if sessions else None
        
    def get_session_by_id(self, session_id: str) -> Optional[RecordingSession]:
        """根据ID获取录播会话"""
        sessions = self.scan_recordings()
        for session in sessions:
            if session.session_id == session_id:
                return session
        return None
        
    def is_recording_active(self, cooldown_time: int = 300) -> bool:
        """
        检查是否有正在进行的录制
        
        Args:
            cooldown_time: 冷却时间（秒），文件最后修改时间在此时间内认为录制仍在进行
            
        Returns:
            是否有活跃的录制
        """
        if not self.recording_dir.exists():
            return False
            
        current_time = datetime.now()
        cooldown_delta = timedelta(seconds=cooldown_time)
        
        for file_path in self.recording_dir.glob("*.flv"):
            # 检查文件最后修改时间
            mtime = datetime.fromtimestamp(file_path.stat().st_mtime)
            if current_time - mtime < cooldown_delta:
                return True
                
        return False 