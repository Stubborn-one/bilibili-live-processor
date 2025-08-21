"""
缓存管理器 - 管理Gemini文件上传缓存
"""
import json
import hashlib
import logging
import os
import time
from pathlib import Path
from typing import Dict, Any, Optional
import google.generativeai as genai

logger = logging.getLogger(__name__)

class CacheManager:
    """文件上传缓存管理器"""
    
    def __init__(self, cache_file_path: str):
        self.cache_file_path = Path(cache_file_path)
        self.cache_file_path.parent.mkdir(parents=True, exist_ok=True)
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._load_cache()
        
    def _load_cache(self):
        """从文件加载缓存"""
        if self.cache_file_path.exists():
            try:
                with open(self.cache_file_path, 'r', encoding='utf-8') as f:
                    self._cache = json.load(f)
                logger.info(f"📋 加载缓存文件: {self.cache_file_path}, 包含 {len(self._cache)} 个条目")
            except Exception as e:
                logger.warning(f"⚠️ 加载缓存文件失败: {e}")
                self._cache = {}
        else:
            logger.info(f"📋 缓存文件不存在，将创建新的: {self.cache_file_path}")
            self._cache = {}
    
    def _save_cache(self):
        """保存缓存到文件"""
        try:
            with open(self.cache_file_path, 'w', encoding='utf-8') as f:
                json.dump(self._cache, f, indent=2, ensure_ascii=False)
            logger.debug(f"💾 缓存已保存到: {self.cache_file_path}")
        except Exception as e:
            logger.error(f"❌ 保存缓存文件失败: {e}")
    
    def _get_file_hash(self, file_path: str) -> str:
        """计算文件哈希值"""
        hash_sha256 = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_sha256.update(chunk)
        return hash_sha256.hexdigest()
    
    def get_cached_file_uri(self, file_path: str) -> Optional[str]:
        """获取缓存的文件URI"""
        file_path = str(Path(file_path).resolve())
        
        if not os.path.exists(file_path):
            logger.warning(f"⚠️ 文件不存在: {file_path}")
            return None
        
        # 计算文件哈希
        file_hash = self._get_file_hash(file_path)
        
        # 检查缓存
        if file_path in self._cache:
            cached_entry = self._cache[file_path]
            if cached_entry.get('hash') == file_hash:
                file_uri = cached_entry.get('uri')
                upload_time = cached_entry.get('upload_time', 0)
                
                # 检查缓存时效（24小时）
                if time.time() - upload_time < 24 * 3600:
                    logger.info(f"🎯 使用缓存文件: {file_path} -> {file_uri}")
                    return file_uri
                else:
                    logger.info(f"⏰ 缓存已过期: {file_path}")
            else:
                logger.info(f"🔄 文件已变更: {file_path}")
        
        return None
    
    def cache_file_uri(self, file_path: str, file_uri: str):
        """缓存文件URI"""
        file_path = str(Path(file_path).resolve())
        
        if not os.path.exists(file_path):
            logger.warning(f"⚠️ 无法缓存，文件不存在: {file_path}")
            return
        
        file_hash = self._get_file_hash(file_path)
        file_size = os.path.getsize(file_path)
        
        self._cache[file_path] = {
            'uri': file_uri,
            'hash': file_hash,
            'size': file_size,
            'upload_time': time.time(),
            'upload_timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
        }
        
        self._save_cache()
        logger.info(f"💾 已缓存文件: {file_path} -> {file_uri}")
    
    def upload_file_with_cache(self, file_path: str, max_retries: int = 3, retry_delay: int = 15, upload_timeout: int = 600) -> str:
        """带缓存的文件上传"""
        # 先尝试从缓存获取
        cached_uri = self.get_cached_file_uri(file_path)
        if cached_uri:
            return cached_uri
        
        # 缓存未命中，执行上传
        file_path = Path(file_path)
        file_size_mb = file_path.stat().st_size / (1024 * 1024)
        
        logger.info(f"📤 开始上传文件到Gemini: {file_path.name} ({file_size_mb:.2f}MB)")
        
        for attempt in range(1, max_retries + 1):
            try:
                logger.info(f"📤 上传尝试 {attempt}/{max_retries}")
                
                # 执行上传
                start_time = time.time()
                uploaded_file = genai.upload_file(path=str(file_path))
                upload_time = time.time() - start_time
                
                file_uri = uploaded_file.uri
                
                logger.info(f"✅ 文件上传成功 (耗时: {upload_time:.1f}秒): {file_uri}")
                
                # 缓存上传结果
                self.cache_file_uri(str(file_path), file_uri)
                
                return file_uri
                
            except Exception as e:
                error_msg = str(e)
                logger.warning(f"❌ 上传失败 (尝试 {attempt}/{max_retries}): {error_msg}")
                
                if "timeout" in error_msg.lower():
                    logger.warning("⏰ 上传超时，可能是文件过大或网络问题")
                elif "503" in error_msg or "failed to connect" in error_msg:
                    logger.warning("🌐 网络连接问题，可能是代理配置问题")
                
                if attempt < max_retries:
                    delay = retry_delay * attempt  # 递增延迟
                    logger.info(f"⏳ 等待 {delay} 秒后重试...")
                    time.sleep(delay)
                else:
                    logger.error(f"❌ 文件上传在 {max_retries} 次尝试后仍然失败")
                    raise Exception(f"文件上传失败: {error_msg}")
    
    def cleanup_expired_cache(self, max_age_hours: int = 24):
        """清理过期缓存"""
        current_time = time.time()
        expired_keys = []
        
        for file_path, cached_entry in self._cache.items():
            upload_time = cached_entry.get('upload_time', 0)
            if current_time - upload_time > max_age_hours * 3600:
                expired_keys.append(file_path)
        
        for key in expired_keys:
            del self._cache[key]
            logger.debug(f"🗑️ 清理过期缓存: {key}")
        
        if expired_keys:
            self._save_cache()
            logger.info(f"🗑️ 清理了 {len(expired_keys)} 个过期缓存条目")
    
    def get_cache_stats(self) -> Dict[str, Any]:
        """获取缓存统计信息"""
        if not self._cache:
            return {
                'total_entries': 0,
                'total_size_mb': 0,
                'cache_file_path': str(self.cache_file_path)
            }
        
        total_size = sum(entry.get('size', 0) for entry in self._cache.values())
        
        return {
            'total_entries': len(self._cache),
            'total_size_mb': round(total_size / (1024 * 1024), 2),
            'cache_file_path': str(self.cache_file_path),
            'oldest_entry': min(entry.get('upload_timestamp', '') for entry in self._cache.values()) if self._cache else None,
            'newest_entry': max(entry.get('upload_timestamp', '') for entry in self._cache.values()) if self._cache else None
        } 