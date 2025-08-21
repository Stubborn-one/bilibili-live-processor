"""
任务管理器 - 跟踪和管理处理任务
"""
import asyncio
import os
from typing import Dict, List, Optional
from datetime import datetime
from dataclasses import dataclass, field
from pathlib import Path
import logging

logger = logging.getLogger(__name__)

@dataclass
class Task:
    """任务信息"""
    task_id: str
    task_name: str
    status: str = "pending"  # pending, processing, completed, failed
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: Optional[datetime] = None
    progress: int = 0
    message: str = ""
    segments_count: int = 0
    total_size_gb: float = 0.0
    error: Optional[str] = None
    logs: List[str] = field(default_factory=list)
    
    def add_log(self, message: str):
        """添加日志"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_entry = f"[{timestamp}] {message}"
        self.logs.append(log_entry)
        logger.info(f"Task {self.task_id}: {message}")
        
        # 写入文件日志
        self._write_to_file(log_entry)
    
    def _write_to_file(self, log_entry: str):
        """写入文件日志"""
        try:
            log_dir = Path("/data/logs")
            log_dir.mkdir(exist_ok=True)
            
            log_file = log_dir / f"task_{self.task_id}.log"
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(log_entry + "\n")
        except Exception as e:
            logger.error(f"写入日志文件失败: {e}")
    
    def update_progress(self, progress: int, message: str = ""):
        """更新进度"""
        self.progress = progress
        self.message = message
        self.updated_at = datetime.now()
        self.add_log(f"进度: {progress}% - {message}")
    
    def set_status(self, status: str, message: str = ""):
        """设置状态"""
        self.status = status
        self.message = message
        self.updated_at = datetime.now()
        self.add_log(f"状态变更: {status} - {message}")


class TaskManager:
    """任务管理器（单例模式）"""
    
    _instance = None
    _tasks: Dict[str, Task] = {}
    _lock = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(TaskManager, cls).__new__(cls)
            cls._lock = asyncio.Lock()
        return cls._instance
    
    def __init__(self):
        # 单例模式：避免重复初始化
        if not hasattr(self, '_initialized'):
            self.tasks = TaskManager._tasks  # 使用类级别的共享存储
            self._initialized = True
    
    async def create_task(self, task_id: str, task_name: str, 
                         segments_count: int, total_size_gb: float) -> Task:
        """创建新任务"""
        async with self._lock:
            task = Task(
                task_id=task_id,
                task_name=task_name,
                segments_count=segments_count,
                total_size_gb=total_size_gb
            )
            task.add_log(f"任务创建: {task_name}")
            self.tasks[task_id] = task
            return task
    
    async def get_task(self, task_id: str) -> Optional[Task]:
        """获取任务"""
        return self.tasks.get(task_id)
    
    async def get_all_tasks(self) -> List[Task]:
        """获取所有任务"""
        return list(self.tasks.values())
    
    async def get_recent_tasks(self, limit: int = 10) -> List[Task]:
        """获取最近的任务"""
        tasks = sorted(self.tasks.values(), 
                      key=lambda t: t.created_at, 
                      reverse=True)
        return tasks[:limit]
    
    async def update_task_progress(self, task_id: str, progress: int, message: str):
        """更新任务进度"""
        task = self.tasks.get(task_id)
        if task:
            task.update_progress(progress, message)
    
    async def update_task_status(self, task_id: str, status: str, message: str = ""):
        """更新任务状态"""
        task = self.tasks.get(task_id)
        if task:
            task.set_status(status, message)
    
    async def add_task_log(self, task_id: str, message: str):
        """添加任务日志"""
        task = self.tasks.get(task_id)
        if task:
            task.add_log(message)
    
    async def fail_task(self, task_id: str, error: str):
        """标记任务失败"""
        task = self.tasks.get(task_id)
        if task:
            task.set_status("failed", error)
            task.error = error
    
    async def complete_task(self, task_id: str, message: str = "任务完成"):
        """标记任务完成"""
        task = self.tasks.get(task_id)
        if task:
            task.set_status("completed", message)
            task.progress = 100 