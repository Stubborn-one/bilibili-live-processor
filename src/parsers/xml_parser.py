"""
XML弹幕解析器
解析bililive-recorder生成的XML格式弹幕文件
"""
import xml.etree.ElementTree as ET
from typing import List, Dict, Any, Optional
from datetime import datetime
from dataclasses import dataclass
import logging
import json

logger = logging.getLogger(__name__)


@dataclass
class Danmaku:
    """弹幕数据类"""
    time: float  # 相对时间（秒）
    text: str
    user: str
    color: int
    raw: Optional[Dict[str, Any]] = None


@dataclass
class Gift:
    """礼物数据类"""
    time: float  # 时间戳
    user: str
    gift_name: str
    gift_count: int
    uid: Optional[int] = None


@dataclass
class SuperChat:
    """SuperChat数据类"""
    time: float
    user: str
    content: str
    price: float
    duration: int  # 显示时长（秒）
    uid: Optional[int] = None


@dataclass
class Guard:
    """舰长购买数据类"""
    time: float
    user: str
    level: int  # 1:总督 2:提督 3:舰长
    count: int
    uid: Optional[int] = None


@dataclass
class RecordingInfo:
    """录制信息"""
    room_id: int
    room_name: str
    title: str
    start_time: datetime
    recorder_version: str


class XMLDanmakuParser:
    """XML弹幕解析器"""
    
    def __init__(self):
        self.danmakus: List[Danmaku] = []
        self.gifts: List[Gift] = []
        self.super_chats: List[SuperChat] = []
        self.guards: List[Guard] = []
        self.recording_info: Optional[RecordingInfo] = None
        
    def parse_file(self, file_path: str) -> Dict[str, Any]:
        """解析XML文件"""
        try:
            tree = ET.parse(file_path)
            root = tree.getroot()
            
            # 解析录制信息
            self._parse_recording_info(root)
            
            # 解析弹幕
            self._parse_danmakus(root)
            
            # 解析礼物
            self._parse_gifts(root)
            
            # 解析SuperChat
            self._parse_super_chats(root)
            
            # 解析舰长
            self._parse_guards(root)
            
            return self.to_dict()
            
        except Exception as e:
            logger.error(f"解析XML文件失败: {file_path}, 错误: {e}")
            raise
            
    def _parse_recording_info(self, root: ET.Element):
        """解析录制信息"""
        # 获取录播软件版本
        recorder_elem = root.find('BililiveRecorder')
        recorder_version = recorder_elem.get('version', 'unknown') if recorder_elem is not None else 'unknown'
        
        # 获取录制信息
        info_elem = root.find('BililiveRecorderRecordInfo')
        if info_elem is not None:
            # 解析开始时间
            start_time_str = info_elem.get('start_time', '')
            try:
                # 处理带时区的时间格式
                start_time = datetime.fromisoformat(start_time_str.replace('Z', '+00:00'))
            except:
                start_time = datetime.now()
                
            self.recording_info = RecordingInfo(
                room_id=int(info_elem.get('roomid', '0')),
                room_name=info_elem.get('name', ''),
                title=info_elem.get('title', ''),
                start_time=start_time,
                recorder_version=recorder_version
            )
            
    def _parse_danmakus(self, root: ET.Element):
        """解析弹幕"""
        for d_elem in root.findall('d'):
            try:
                # p属性格式: "时间,弹幕模式,字号,颜色,时间戳,..."
                p_attr = d_elem.get('p', '')
                params = p_attr.split(',')
                
                if len(params) >= 4:
                    danmaku = Danmaku(
                        time=float(params[0]),  # 相对时间（秒）
                        text=d_elem.text or '',
                        user=d_elem.get('user', 'unknown'),
                        color=int(params[3]) if params[3].isdigit() else 16777215
                    )
                    
                    # 尝试解析raw属性获取更多信息
                    raw_attr = d_elem.get('raw', '')
                    if raw_attr:
                        try:
                            danmaku.raw = json.loads(raw_attr)
                        except:
                            pass
                            
                    self.danmakus.append(danmaku)
                    
            except Exception as e:
                logger.warning(f"解析弹幕失败: {e}")
                
    def _parse_gifts(self, root: ET.Element):
        """解析礼物"""
        for gift_elem in root.findall('gift'):
            try:
                # 解析时间戳
                ts_str = gift_elem.get('ts', '')
                timestamp = self._parse_timestamp(ts_str)
                
                gift = Gift(
                    time=timestamp,
                    user=gift_elem.get('user', 'unknown'),
                    gift_name=gift_elem.get('giftname', ''),
                    gift_count=int(gift_elem.get('giftcount', '1')),
                    uid=self._safe_int(gift_elem.get('uid'))
                )
                self.gifts.append(gift)
                
            except Exception as e:
                logger.warning(f"解析礼物失败: {e}")
                
    def _parse_super_chats(self, root: ET.Element):
        """解析SuperChat"""
        for sc_elem in root.findall('sc'):
            try:
                ts_str = sc_elem.get('ts', '')
                timestamp = self._parse_timestamp(ts_str)
                
                sc = SuperChat(
                    time=timestamp,
                    user=sc_elem.get('user', 'unknown'),
                    content=sc_elem.text or '',
                    price=float(sc_elem.get('price', '0')),
                    duration=int(sc_elem.get('time', '0')),  # 注意这里的time是显示时长
                    uid=self._safe_int(sc_elem.get('uid'))
                )
                self.super_chats.append(sc)
                
            except Exception as e:
                logger.warning(f"解析SuperChat失败: {e}")
                
    def _parse_guards(self, root: ET.Element):
        """解析舰长购买"""
        for guard_elem in root.findall('guard'):
            try:
                ts_str = guard_elem.get('ts', '')
                timestamp = self._parse_timestamp(ts_str)
                
                guard = Guard(
                    time=timestamp,
                    user=guard_elem.get('user', 'unknown'),
                    level=int(guard_elem.get('level', '3')),
                    count=int(guard_elem.get('count', '1')),
                    uid=self._safe_int(guard_elem.get('uid'))
                )
                self.guards.append(guard)
                
            except Exception as e:
                logger.warning(f"解析舰长失败: {e}")
                
    def _parse_timestamp(self, ts_str: str) -> float:
        """解析时间戳字符串，返回相对时间（秒）"""
        if not ts_str or not self.recording_info:
            return 0.0
            
        try:
            # 时间戳格式可能是 "HH:MM:SS" 或其他格式
            if ':' in ts_str:
                parts = ts_str.split(':')
                if len(parts) == 3:
                    hours, minutes, seconds = parts
                    return float(hours) * 3600 + float(minutes) * 60 + float(seconds)
            
            # 如果是数字，可能是相对时间或时间戳
            return float(ts_str)
            
        except:
            return 0.0
            
    def _safe_int(self, value: Optional[str]) -> Optional[int]:
        """安全转换为整数"""
        if value:
            try:
                return int(value)
            except:
                pass
        return None
        
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        result = {
            'recording_info': None,
            'danmakus': [],
            'gifts': [],
            'super_chats': [],
            'guards': [],
            'statistics': {
                'danmaku_count': len(self.danmakus),
                'gift_count': len(self.gifts),
                'super_chat_count': len(self.super_chats),
                'guard_count': len(self.guards)
            }
        }
        
        if self.recording_info:
            result['recording_info'] = {
                'room_id': self.recording_info.room_id,
                'room_name': self.recording_info.room_name,
                'title': self.recording_info.title,
                'start_time': self.recording_info.start_time.isoformat(),
                'recorder_version': self.recording_info.recorder_version
            }
            
        # 转换弹幕列表
        result['danmakus'] = [
            {
                'time': d.time,
                'text': d.text,
                'user': d.user,
                'color': d.color
            }
            for d in sorted(self.danmakus, key=lambda x: x.time)
        ]
        
        # 转换礼物列表
        result['gifts'] = [
            {
                'time': g.time,
                'user': g.user,
                'gift_name': g.gift_name,
                'gift_count': g.gift_count,
                'uid': g.uid
            }
            for g in sorted(self.gifts, key=lambda x: x.time)
        ]
        
        # 转换SuperChat列表
        result['super_chats'] = [
            {
                'time': sc.time,
                'user': sc.user,
                'content': sc.content,
                'price': sc.price,
                'duration': sc.duration,
                'uid': sc.uid
            }
            for sc in sorted(self.super_chats, key=lambda x: x.time)
        ]
        
        # 转换舰长列表
        result['guards'] = [
            {
                'time': g.time,
                'user': g.user,
                'level': g.level,
                'level_name': ['', '总督', '提督', '舰长'][g.level] if g.level <= 3 else '未知',
                'count': g.count,
                'uid': g.uid
            }
            for g in sorted(self.guards, key=lambda x: x.time)
        ]
        
        return result 