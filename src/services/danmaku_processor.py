"""
弹幕处理器 - 解析XML弹幕并转换为纯文本格式
"""
import asyncio
import logging
from pathlib import Path
from typing import List, Optional, Callable
import xml.etree.ElementTree as ET
from datetime import datetime
import json
import re

logger = logging.getLogger(__name__)

class DanmakuProcessor:
    """弹幕处理器"""
    
    def __init__(self, output_dir: str = "/data/output"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)
    
    async def process_danmaku_files(
        self,
        danmaku_files: List[str],
        output_name: str,
        progress_callback: Optional[Callable[[int, str], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None
    ) -> str:
        """
        处理弹幕文件，解析XML并合并为纯文本
        
        Args:
            danmaku_files: 弹幕文件路径列表
            output_name: 输出文件名（不含扩展名）
            progress_callback: 进度回调
            log_callback: 日志回调
            
        Returns:
            处理后的弹幕文件路径
        """
        try:
            await self._log(log_callback, f"🎭 开始处理 {len(danmaku_files)} 个弹幕文件")
            await self._progress(progress_callback, 0, "开始弹幕处理")
            
            # 输出文件路径
            output_file = self.output_dir / f"{output_name}.txt"
            
            # 检查是否跳过已存在的文件
            if output_file.exists():
                await self._log(log_callback, f"⏭️ 跳过已存在的弹幕文件: {output_file}")
                return str(output_file)
            
            all_danmakus = []
            
            # 处理每个弹幕文件
            for i, danmaku_file in enumerate(danmaku_files):
                await self._progress(progress_callback, int(30 + (i / len(danmaku_files)) * 60), f"处理弹幕文件 {i+1}/{len(danmaku_files)}")
                await self._log(log_callback, f"📄 处理弹幕文件: {Path(danmaku_file).name}")
                
                danmakus = await self._parse_xml_danmaku(danmaku_file)
                all_danmakus.extend(danmakus)
            
            # 按时间排序
            all_danmakus.sort(key=lambda x: x['timestamp'])
            await self._log(log_callback, f"📊 总共解析到 {len(all_danmakus)} 条弹幕")
            
            # 过滤和清理弹幕
            cleaned_danmakus = await self._clean_danmakus(all_danmakus)
            await self._log(log_callback, f"🧹 清理后剩余 {len(cleaned_danmakus)} 条弹幕")
            
            # 生成文本格式
            await self._progress(progress_callback, 90, "生成弹幕文本")
            text_content = await self._format_danmakus(cleaned_danmakus)
            
            # 保存文件
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write(text_content)
            
            await self._progress(progress_callback, 100, "弹幕处理完成")
            await self._log(log_callback, f"✅ 弹幕处理完成: {output_file}")
            
            return str(output_file)
            
        except Exception as e:
            error_msg = f"弹幕处理失败: {str(e)}"
            await self._log(log_callback, f"❌ {error_msg}")
            raise Exception(error_msg)
    
    async def _parse_xml_danmaku(self, xml_file: str) -> List[dict]:
        """解析XML弹幕文件"""
        danmakus = []
        
        try:
            tree = ET.parse(xml_file)
            root = tree.getroot()
            
            # 获取录播开始时间
            start_time = None
            info_elem = root.find('BililiveRecorderRecordInfo')
            if info_elem is not None:
                start_time_str = info_elem.get('start_time', '')
                try:
                    start_time = datetime.fromisoformat(start_time_str.replace('Z', '+00:00'))
                except:
                    pass
            
            # 解析弹幕
            for d in root.findall('d'):
                try:
                    # 解析p属性: 时间,模式,字号,颜色,时间戳,池,用户ID,弹幕ID
                    p_attr = d.get('p', '').split(',')
                    if len(p_attr) < 8:
                        continue
                    
                    video_time = float(p_attr[0])  # 视频内时间（秒）
                    mode = int(p_attr[1])  # 弹幕类型
                    font_size = int(p_attr[2])  # 字号
                    color = int(p_attr[3])  # 颜色
                    timestamp = int(p_attr[4])  # Unix时间戳
                    pool = int(p_attr[5])  # 弹幕池
                    user_hash = p_attr[6]  # 用户ID哈希
                    dmid = p_attr[7]  # 弹幕ID
                    
                    text = d.text or ''
                    text = text.strip()
                    
                    if text:
                        danmaku = {
                            'timestamp': timestamp,
                            'video_time': video_time,
                            'text': text,
                            'user': user_hash[:8],  # 只取前8位作为用户标识
                            'mode': mode,
                            'color': color
                        }
                        danmakus.append(danmaku)
                        
                except (ValueError, IndexError) as e:
                    continue
                    
        except Exception as e:
            logger.warning(f"解析XML弹幕文件失败 {xml_file}: {e}")
            
        return danmakus
    
    async def _clean_danmakus(self, danmakus: List[dict]) -> List[dict]:
        """清理和过滤弹幕"""
        cleaned = []
        
        # 过滤关键词
        skip_keywords = [
            "统计信息", "进入直播间", "欢迎", "关注", "点赞", "666", "wwww",
            "签到", "打卡", "来了", "up主", "主播", "刷屏", "复制", "粘贴"
        ]
        
        for danmaku in danmakus:
            text = danmaku['text']
            
            # 过滤太短的弹幕
            if len(text) < 2:
                continue
                
            # 过滤纯数字或符号
            if re.match(r'^[\d\s\.\-\+\*\/\=\(\)]+$', text):
                continue
                
            # 过滤包含关键词的弹幕
            if any(keyword in text for keyword in skip_keywords):
                continue
                
            # 过滤重复弹幕（相同文本在30秒内）
            is_duplicate = False
            for prev in cleaned[-10:]:  # 只检查最近10条
                if (prev['text'] == text and 
                    abs(danmaku['timestamp'] - prev['timestamp']) < 30):
                    is_duplicate = True
                    break
            
            if not is_duplicate:
                cleaned.append(danmaku)
        
        return cleaned
    
    async def _format_danmakus(self, danmakus: List[dict]) -> str:
        """格式化弹幕为纯文本"""
        lines = []
        lines.append("以下是直播过程中的弹幕记录：\n")
        
        for danmaku in danmakus:
            # 转换视频时间为MM:SS格式
            video_time = danmaku['video_time']
            minutes = int(video_time // 60)
            seconds = int(video_time % 60)
            time_str = f"{minutes:02d}:{seconds:02d}"
            
            # 格式化弹幕行
            line = f"[{time_str}] {danmaku['user']}: {danmaku['text']}"
            lines.append(line)
        
        return '\n'.join(lines)
    
    async def _progress(self, callback: Optional[Callable], progress: int, message: str):
        """更新进度"""
        if callback:
            await callback(progress, message)
    
    async def _log(self, callback: Optional[Callable], message: str):
        """记录日志"""
        if callback:
            await callback(message)
        logger.info(message) 