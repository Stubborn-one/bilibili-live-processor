"""
音频处理模块 - 独立实现
从视频文件中提取音频并合并
"""
import asyncio
import subprocess
import logging
from pathlib import Path
from typing import List, Optional, Callable
import tempfile
import os

logger = logging.getLogger(__name__)

class AudioProcessor:
    """音频处理器"""
    
    def __init__(self, output_dir: str = "/data/output"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)
        
        # 音频参数
        self.audio_format = "mp3"
        self.sample_rate = "44100"
        self.channels = "2"
        self.bitrate = "128k"
        
        # 跳过已存在文件
        self.skip_if_exists = True
    
    async def process_video_batch(
        self,
        video_files: List[str],
        output_name: str,
        progress_callback: Optional[Callable[[int, str], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None
    ) -> str:
        """
        批量处理视频文件，提取音频并合并
        
        Args:
            video_files: 视频文件路径列表
            output_name: 输出文件名（不含扩展名）
            progress_callback: 进度回调
            log_callback: 日志回调
            
        Returns:
            合并后的音频文件路径
        """
        try:
            # 生成最终输出路径
            final_output = self.output_dir / f"{output_name}.{self.audio_format}"
            
            # 检查是否跳过已存在的音频文件
            if self.skip_if_exists and final_output.exists():
                file_size_mb = final_output.stat().st_size / (1024 * 1024)
                await self._log(log_callback, f"⏭️ 跳过音频处理，已存在文件: {final_output}")
                await self._log(log_callback, f"文件大小: {file_size_mb:.2f}MB")
                await self._progress(progress_callback, 100, "使用已存在的音频文件")
                return str(final_output)
            
            await self._log(log_callback, f"开始处理 {len(video_files)} 个视频文件")
            
            # 创建临时目录
            with tempfile.TemporaryDirectory() as temp_dir:
                temp_path = Path(temp_dir)
                await self._progress(progress_callback, 10, "创建临时工作空间")
                
                # 提取每个视频的音频
                audio_files = []
                for i, video_file in enumerate(video_files):
                    video_path = Path(video_file)
                    if not video_path.exists():
                        raise FileNotFoundError(f"视频文件不存在: {video_file}")
                    
                    # 生成临时音频文件名
                    temp_audio = temp_path / f"audio_{i:03d}.{self.audio_format}"
                    
                    await self._log(log_callback, f"提取音频 {i+1}/{len(video_files)}: {video_path.name}")
                    
                    # 使用ffmpeg提取音频
                    await self._extract_audio(video_path, temp_audio)
                    audio_files.append(temp_audio)
                    
                    # 更新进度
                    extract_progress = 10 + (i + 1) * 60 // len(video_files)
                    await self._progress(progress_callback, extract_progress, f"已提取 {i+1}/{len(video_files)} 个音频")
                
                # 合并音频文件
                await self._progress(progress_callback, 75, "合并音频文件...")
                await self._log(log_callback, f"开始合并 {len(audio_files)} 个音频文件")
                
                if len(audio_files) == 1:
                    # 只有一个文件，直接复制
                    await self._copy_file(audio_files[0], final_output)
                    await self._log(log_callback, f"单个音频文件，直接复制: {final_output}")
                else:
                    # 多个文件，使用ffmpeg合并
                    await self._merge_audio_files(audio_files, final_output)
                    await self._log(log_callback, f"合并完成: {final_output}")
                
                await self._progress(progress_callback, 100, "音频处理完成")
                await self._log(log_callback, f"✅ 音频处理完成: {final_output}")
                
                return str(final_output)
                
        except Exception as e:
            error_msg = f"音频处理失败: {str(e)}"
            await self._log(log_callback, f"❌ {error_msg}")
            raise e
    
    async def _extract_audio(self, video_path: Path, output_path: Path):
        """从视频文件提取音频"""
        cmd = [
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-vn",  # 不要视频
            "-acodec", "libmp3lame" if self.audio_format == "mp3" else "pcm_s16le",
            "-ar", self.sample_rate,
            "-ac", self.channels,
            "-ab", self.bitrate,
            str(output_path)
        ]
        
        await self._run_command(cmd)
    
    async def _merge_audio_files(self, audio_files: List[Path], output_path: Path):
        """合并多个音频文件"""
        # 创建ffmpeg concat文件
        concat_file = output_path.parent / "concat_list.txt"
        
        try:
            with open(concat_file, 'w', encoding='utf-8') as f:
                for audio_file in audio_files:
                    f.write(f"file '{audio_file}'\n")
            
            # 使用ffmpeg合并
            cmd = [
                "ffmpeg", "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", str(concat_file),
                "-c", "copy",
                str(output_path)
            ]
            
            await self._run_command(cmd)
            
        finally:
            # 清理临时文件
            if concat_file.exists():
                concat_file.unlink()
    
    async def _copy_file(self, source: Path, dest: Path):
        """异步复制文件"""
        def _copy():
            import shutil
            shutil.copy2(source, dest)
        
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _copy)
    
    async def _run_command(self, cmd: List[str]):
        """运行外部命令"""
        def _run():
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=True
            )
            return result
        
        loop = asyncio.get_event_loop()
        try:
            result = await loop.run_in_executor(None, _run)
            logger.debug(f"命令执行成功: {' '.join(cmd)}")
        except subprocess.CalledProcessError as e:
            logger.error(f"命令执行失败: {' '.join(cmd)}")
            logger.error(f"错误输出: {e.stderr}")
            raise e
    
    async def _progress(self, callback: Optional[Callable], progress: int, message: str):
        """更新进度"""
        if callback:
            await callback(progress, message)
    
    async def _log(self, callback: Optional[Callable], message: str):
        """记录日志"""
        if callback:
            await callback(message)
        logger.info(message) 