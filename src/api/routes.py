"""
API路由定义
"""
import json
import logging
import asyncio
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, HTTPException, BackgroundTasks, Query, Request, Depends
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

from ..services.recording_manager import RecordingManager
from ..services.processing_service import ProcessingService
from ..services.task_manager import TaskManager
from ..utils.config import config
from ..services.monitor import LiveMonitor
from ..utils.auth import require_auth, authenticate_user, create_session, logout_session, get_current_user

logger = logging.getLogger(__name__)

router = APIRouter()


# 请求/响应模型
class ProcessRequest(BaseModel):
    """处理请求"""
    session_id: str
    force: bool = False

class LoginRequest(BaseModel):
    """登录请求"""
    username: str
    password: str

class SegmentInfo(BaseModel):
    """片段信息"""
    unique_id: str
    video_path: str
    danmaku_path: Optional[str]

class ProcessSegmentsRequest(BaseModel):
    """处理选中片段的请求"""
    segments: List[SegmentInfo]
    merge_as_one: bool = True
    task_name: Optional[str] = None
    force: bool = False

class TaskInfo(BaseModel):
    """任务信息"""
    task_id: str
    task_name: str
    status: str  # pending, processing, completed, failed
    created_at: datetime
    updated_at: Optional[datetime]
    progress: int = 0  # 0-100
    message: str = ""
    segments_count: int
    total_size_gb: float


class MonitorStatus(BaseModel):
    """监控状态"""
    is_running: bool
    last_check: Optional[datetime] = None


class RecordingInfo(BaseModel):
    """录播信息"""
    session_id: str
    title: str
    start_time: datetime
    duration: float
    segment_count: int


class StatusResponse(BaseModel):
    """状态响应"""
    monitor: MonitorStatus
    live_status: Optional[str] = None
    room_id: int
    recording_active: bool = False


class AnalysisConfigRequest(BaseModel):
    """分析配置请求"""
    skip_existing_analysis: bool = True
    enable_batch_analysis: bool = False
    cache_enabled: bool = True


# 认证相关端点
@router.post("/auth/login")
async def login(request: LoginRequest):
    """用户登录"""
    if authenticate_user(request.username, request.password):
        session_id = create_session(request.username)
        response = JSONResponse({"status": "success", "message": "登录成功"})
        response.set_cookie(
            key="session_id", 
            value=session_id, 
            httponly=True,
            secure=False,  # 开发环境设为False
            samesite="lax"
        )
        return response
    else:
        raise HTTPException(status_code=401, detail="用户名或密码错误")

@router.post("/auth/logout")
async def logout(request: Request):
    """用户登出"""
    session_id = request.cookies.get("session_id")
    if session_id:
        logout_session(session_id)
    
    response = JSONResponse({"status": "success", "message": "登出成功"})
    response.delete_cookie("session_id")
    return response

@router.get("/auth/me")
async def get_current_user_info(request: Request):
    """获取当前用户信息"""
    user = get_current_user(request)
    if user:
        return {"username": user, "authenticated": True}
    else:
        return {"username": None, "authenticated": False}


# API路由（需要认证）
@router.get("/status", response_model=StatusResponse)
async def get_status(request: Request, user: str = Depends(require_auth)):
    """获取服务状态"""
    # 从app.state获取服务实例
    monitor = getattr(request.app.state, 'monitor', None)
    recording_manager = getattr(request.app.state, 'recording_manager', None)
    
    # 监控状态
    monitor_status = MonitorStatus(
        is_running=monitor.is_running if monitor else False,
        last_check=getattr(monitor, 'last_check_time', None) if monitor else None
    )
    
    # 直播状态
    live_status = None
    if monitor and monitor.last_status:
        live_status = monitor.last_status.name
        
    # 录制状态
    recording_active = False
    if recording_manager:
        recording_active = recording_manager.is_recording_active()
    
    return StatusResponse(
        monitor=monitor_status,
        live_status=live_status,
        room_id=monitor.room_id if monitor else 0,
        recording_active=recording_active
    )


@router.post("/monitor/start")
async def start_monitor(request: Request, background_tasks: BackgroundTasks, user: str = Depends(require_auth)):
    """启动监控"""
    monitor = getattr(request.app.state, 'monitor', None)
    
    if not monitor:
        raise HTTPException(status_code=500, detail="监控器未初始化")
        
    if monitor.is_running:
        return {"message": "监控已在运行"}
        
    # 在后台启动监控
    background_tasks.add_task(monitor.start)
    
    return {"message": "监控启动中..."}


@router.post("/monitor/stop")
async def stop_monitor(request: Request, user: str = Depends(require_auth)):
    """停止监控"""
    monitor = getattr(request.app.state, 'monitor', None)
    
    if not monitor:
        raise HTTPException(status_code=500, detail="监控器未初始化")
        
    if not monitor.is_running:
        return {"message": "监控未运行"}
        
    await monitor.stop()
    
    return {"message": "监控已停止"}


# 重复的路由已删除，使用下方的版本

@router.post("/monitor/check")
async def check_live_status(request: Request, user: str = Depends(require_auth)):
    """立即检查直播状态"""
    monitor = getattr(request.app.state, 'monitor', None)
    
    if not monitor:
        raise HTTPException(status_code=500, detail="监控器未初始化")
        
    try:
        # 记录旧状态
        old_status = monitor.last_status
        
        # 如果监控器没有运行，需要创建临时session
        temp_session = None
        if not monitor._session:
            import aiohttp
            temp_session = aiohttp.ClientSession(
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Referer": f"https://live.bilibili.com/{monitor.room_id}"
                }
            )
            monitor._session = temp_session
        
        try:
            # 获取最新的直播状态
            new_status = await monitor._get_live_status()
            if new_status:
                # 更新状态
                monitor.last_status = new_status
                
                # 获取直播间信息用于显示
                room_info = await monitor.get_room_info()
                
                return {
                    "message": "检查完成",
                    "room_id": monitor.room_id,
                    "old_status": old_status.name if old_status else None,
                    "new_status": new_status.name,
                    "room_info": {
                        "title": room_info.get("title", "") if room_info else "",
                        "uname": room_info.get("uname", "") if room_info else "",
                        "live_status": room_info.get("live_status", 0) if room_info else 0
                    }
                }
            else:
                return {"message": "无法获取直播状态", "error": "API请求失败"}
        finally:
            # 如果创建了临时session，需要清理
            if temp_session:
                await temp_session.close()
                monitor._session = None
            
    except Exception as e:
        logger.error(f"手动检查直播状态失败: {e}")
        raise HTTPException(status_code=500, detail="检查失败")


@router.get("/recordings/segments", response_model=Dict[str, Any])
async def list_segments(
    request: Request,
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(50, ge=10, le=200, description="每页数量"),
    start_date: Optional[str] = Query(None, description="开始日期 (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="结束日期 (YYYY-MM-DD)"),
    user: str = Depends(require_auth)
):
    """列出所有录播片段（不分组）"""
    recording_manager = getattr(request.app.state, 'recording_manager', None)
    
    if not recording_manager:
        raise HTTPException(status_code=500, detail="录播管理器未初始化")
    
    # 解析日期
    start_dt = None
    end_dt = None
    try:
        if start_date:
            start_dt = datetime.strptime(start_date, "%Y-%m-%d")
        if end_date:
            end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
    except ValueError:
        raise HTTPException(status_code=400, detail="日期格式错误，请使用 YYYY-MM-DD")
    
    # 获取所有片段（不分组）
    all_segments = recording_manager._scan_segments()
    
    # 按日期过滤
    if start_dt or end_dt:
        all_segments = recording_manager._filter_by_date(all_segments, start_dt, end_dt)
    
    # 倒序排列（最新的在前）
    all_segments.sort(key=lambda x: x.start_time, reverse=True)
    
    # 分页
    total = len(all_segments)
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size
    page_segments = all_segments[start_idx:end_idx]
    
    # 转换为响应格式
    segments = []
    for seg in page_segments:
        # 生成唯一ID（结合路径和时间）
        unique_id = f"{seg.segment_id}_{seg.start_time.strftime('%Y%m%d%H%M%S')}"
        segments.append({
            "unique_id": unique_id,
            "video_path": seg.video_path,
            "danmaku_path": seg.danmaku_path,
            "start_time": seg.start_time.isoformat(),
            "file_size": seg.file_size,
            "title": seg.title,
            "segment_id": seg.segment_id,
            "duration_estimate": seg.file_size * 8 / (5 * 1024 * 1024),  # 估算时长（秒）
            "file_size_gb": round(seg.file_size / 1024 / 1024 / 1024, 2)
        })
    
    return {
        "segments": segments,
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": (total + page_size - 1) // page_size,
            "has_next": end_idx < total,
            "has_prev": page > 1
        }
    }


@router.get("/recordings/{session_id}")
async def get_recording(request: Request, session_id: str):
    """获取录播详情"""
    recording_manager = getattr(request.app.state, 'recording_manager', None)
    
    if not recording_manager:
        raise HTTPException(status_code=500, detail="录播管理器未初始化")
        
    session = recording_manager.get_session_by_id(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="录播不存在")
        
    return {
        "session_id": session.session_id,
        "title": session.title,
        "start_time": session.start_time.isoformat(),
        "total_duration": session.total_duration,
        "segments": [
            {
                "video_path": seg.video_path,
                "danmaku_path": seg.danmaku_path,
                "start_time": seg.start_time.isoformat(),
                "file_size": seg.file_size,
                "title": seg.title
            }
            for seg in session.segments
        ]
    }


@router.get("/config/models")
async def get_model_config():
    """获取模型配置信息"""
    from ..utils.config import config
    
    return {
        "gemini": {
            "model": config.gemini_model,
            "api_key_configured": bool(config.gemini_api_key)
        },
        "openai": {
            "model": config.openai_model,
            "base_url": config.openai_base_url,
            "api_key_configured": bool(config.openai_api_key)
        },
        "proxy": {
            "configured": bool(config.proxy_config)
        }
    }

@router.get("/config/room")
async def get_room_config(user: str = Depends(require_auth)):
    """获取直播间配置信息"""
    from ..utils.config import config
    
    return {
        "room_id": config.room_id,
        "directory_name": config.room_directory_name,
        "recording_source_dir": config.recording_source_dir,
        "output_dir": config.output_dir
    }

@router.get("/config/analysis")
async def get_analysis_config(user: str = Depends(require_auth)):
    """获取分析配置信息"""
    from ..utils.config import config
    
    return {
        "skip_existing_analysis": config.skip_existing_analysis,
        "enable_batch_analysis": config.enable_batch_analysis,
        "batch_configs": config.batch_configs,
        "cache": {
            "enabled": config.cache_enabled,
            "cache_file": config.cache_file,
            "cache_file_path": config.cache_file_path,
            "upload_timeout": config.upload_timeout,
            "upload_max_retries": config.upload_max_retries,
            "upload_retry_delay": config.upload_retry_delay
        }
    }

@router.post("/config/analysis")
async def update_analysis_config(
    request: AnalysisConfigRequest,
    user: str = Depends(require_auth)
):
    """更新分析配置"""
    from ..utils.config import config
    import yaml
    
    try:
        # 读取当前本地配置
        local_config_path = config.config_dir / "config.local.yaml"
        local_config = {}
        
        if local_config_path.exists():
            with open(local_config_path, 'r', encoding='utf-8') as f:
                local_config = yaml.safe_load(f) or {}
        
        # 更新分析配置
        if 'analysis' not in local_config:
            local_config['analysis'] = {}
        
        local_config['analysis']['skip_existing_analysis'] = request.skip_existing_analysis
        local_config['analysis']['enable_batch_analysis'] = request.enable_batch_analysis
        
        if 'cache' not in local_config['analysis']:
            local_config['analysis']['cache'] = {}
        local_config['analysis']['cache']['enabled'] = request.cache_enabled
        
        # 保存配置
        with open(local_config_path, 'w', encoding='utf-8') as f:
            yaml.dump(local_config, f, default_flow_style=False, allow_unicode=True)
        
        # 重新加载配置
        config._load_config()
        
        logger.info(f"用户 {user} 更新了分析配置")
        
        return {
            "message": "分析配置已更新",
            "config": {
                "skip_existing_analysis": request.skip_existing_analysis,
                "enable_batch_analysis": request.enable_batch_analysis,
                "cache_enabled": request.cache_enabled
            }
        }
        
    except Exception as e:
        logger.error(f"更新分析配置失败: {e}")
        raise HTTPException(status_code=500, detail=f"更新配置失败: {str(e)}")

@router.get("/config/cache-stats")
async def get_cache_stats(user: str = Depends(require_auth)):
    """获取缓存统计信息"""
    from ..services.cache_manager import CacheManager
    from ..utils.config import config
    
    if not config.cache_enabled:
        return {
            "enabled": False,
            "message": "缓存功能未启用"
        }
    
    try:
        cache_manager = CacheManager(config.cache_file_path)
        stats = cache_manager.get_cache_stats()
        
        return {
            "enabled": True,
            "stats": stats
        }
    except Exception as e:
        logger.error(f"获取缓存统计失败: {e}")
        return {
            "enabled": True,
            "error": str(e)
        }

@router.post("/config/cache-cleanup")
async def cleanup_cache(
    max_age_hours: int = Query(24, ge=1, le=168, description="缓存最大保留小时数"),
    user: str = Depends(require_auth)
):
    """清理过期缓存"""
    from ..services.cache_manager import CacheManager
    from ..utils.config import config
    
    if not config.cache_enabled:
        raise HTTPException(status_code=400, detail="缓存功能未启用")
    
    try:
        cache_manager = CacheManager(config.cache_file_path)
        cache_manager.cleanup_expired_cache(max_age_hours)
        
        logger.info(f"用户 {user} 清理了超过 {max_age_hours} 小时的缓存")
        
        # 返回清理后的统计
        stats = cache_manager.get_cache_stats()
        
        return {
            "message": f"已清理超过 {max_age_hours} 小时的缓存",
            "stats": stats
        }
    except Exception as e:
        logger.error(f"清理缓存失败: {e}")
        raise HTTPException(status_code=500, detail=f"清理缓存失败: {str(e)}")


@router.post("/process")
async def process_recording(
    request_data: ProcessRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: str = Depends(require_auth)
):
    """处理录播"""
    recording_manager = getattr(request.app.state, 'recording_manager', None)
    
    if not recording_manager:
        raise HTTPException(status_code=500, detail="录播管理器未初始化")
        
    # 获取录播会话
    session = recording_manager.get_session_by_id(request_data.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="录播不存在")
        
    # TODO: 实现处理逻辑
    # 这里应该调用处理服务
    
    return {
        "message": "处理任务已提交",
        "session_id": request_data.session_id,
        "task_id": f"task_{request_data.session_id}_{int(datetime.now().timestamp())}"
    }

@router.post("/process/segments")
async def process_segments(
    request_data: ProcessSegmentsRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: str = Depends(require_auth)
):
    """处理选中的片段"""
    from pathlib import Path
    
    # 从app.state获取服务实例
    recording_manager = getattr(request.app.state, 'recording_manager', None)
    task_manager = getattr(request.app.state, 'task_manager', None)
    media_processor = getattr(request.app.state, 'media_processor', None)
    
    if not recording_manager:
        raise HTTPException(status_code=500, detail="录播管理器未初始化")
    
    if not task_manager:
        raise HTTPException(status_code=500, detail="任务管理器未初始化")
    
    if not media_processor:
        raise HTTPException(status_code=500, detail="媒体处理器未初始化")
    
    if not request_data.segments:
        raise HTTPException(status_code=400, detail="至少选择一个片段")
    
    if len(request_data.segments) > 20:
        raise HTTPException(status_code=400, detail="单次最多处理20个片段")
    
    # 验证所有文件都存在
    for seg in request_data.segments:
        video_path = Path(seg.video_path)
        if not video_path.exists():
            raise HTTPException(status_code=404, detail=f"视频文件不存在: {seg.video_path}")
    
    # 生成任务ID和名称
    task_id = f"task_{int(datetime.now().timestamp())}"
    
    # 如果没有指定任务名称，使用第一个片段的标题和时间
    if not request_data.task_name:
        first_seg = request_data.segments[0]
        # 从文件名解析时间 - 使用完整日期时间避免缓存冲突
        import re
        match = re.search(r'录制-(\d+)-(\d{8})-(\d{6})-(\d+)', Path(first_seg.video_path).name)
        if match:
            room_id_str, date_str, time_str, segment_id = match.groups()
            # 使用完整的日期时间格式确保唯一性
            task_name = f"录播处理_{room_id_str}_{date_str}_{time_str}"
        else:
                         # 备用方案：使用当前时间戳确保唯一性
             from ..utils.config import config
             current_time = datetime.now().strftime("%Y%m%d_%H%M%S")
             task_name = f"录播处理_{config.room_id}_{current_time}"
    else:
        task_name = request_data.task_name
    
    # 计算总文件大小
    total_size = sum(Path(seg.video_path).stat().st_size for seg in request_data.segments)
    total_size_gb = round(total_size / 1024 / 1024 / 1024, 2)
    
    # 创建任务
    task = await task_manager.create_task(
        task_id=task_id,
        task_name=task_name,
        segments_count=len(request_data.segments),
        total_size_gb=total_size_gb
    )
    
    # 在后台处理任务
    async def process_in_background():
        try:
            await task_manager.update_task_status(task_id, "processing", "开始处理")
            
            # 准备片段数据
            segments_data = []
            for seg in request_data.segments:
                segments_data.append({
                    'video_path': seg.video_path,
                    'danmaku_path': seg.danmaku_path
                })
            
            # 使用媒体处理器处理
            result = await media_processor.process_segments(
                segments=segments_data,
                task_name=task_name,
                merge_as_one=request_data.merge_as_one,
                progress_callback=lambda progress, msg: task_manager.update_task_progress(task_id, progress, msg),
                log_callback=lambda msg: task_manager.add_task_log(task_id, msg)
            )
            
            await task_manager.complete_task(task_id, f"处理完成 - 输出目录: {result['output_directory']}")
            
        except Exception as e:
            logger.error(f"处理任务失败: {e}")
            await task_manager.fail_task(task_id, str(e))
    
    # 使用BackgroundTasks来执行
    background_tasks.add_task(process_in_background)
    
    return {
        "message": f"处理任务已提交，共{len(request_data.segments)}个片段",
        "task_id": task_id,
        "task_name": task_name,
        "segments_count": len(request_data.segments),
        "merge_as_one": request_data.merge_as_one,
        "total_size_gb": total_size_gb
    }


@router.get("/tasks", response_model=List[TaskInfo])
async def list_tasks(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    user: str = Depends(require_auth)
):
    """获取任务列表"""
    task_manager = getattr(request.app.state, 'task_manager', None)
    
    if not task_manager:
        raise HTTPException(status_code=500, detail="任务管理器未初始化")
    
    tasks = await task_manager.get_recent_tasks(limit)
    
    return [
        TaskInfo(
            task_id=task.task_id,
            task_name=task.task_name,
            status=task.status,
            created_at=task.created_at,
            updated_at=task.updated_at,
            progress=task.progress,
            message=task.message,
            segments_count=task.segments_count,
            total_size_gb=task.total_size_gb
        )
        for task in tasks
    ]

@router.get("/tasks/{task_id}")
async def get_task_status(request: Request, task_id: str, user: str = Depends(require_auth)):
    """获取任务状态"""
    task_manager = getattr(request.app.state, 'task_manager', None)
    
    if not task_manager:
        raise HTTPException(status_code=500, detail="任务管理器未初始化")
    
    task = await task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    
    return {
        "task_id": task.task_id,
        "task_name": task.task_name,
        "status": task.status,
        "created_at": task.created_at.isoformat(),
        "updated_at": task.updated_at.isoformat() if task.updated_at else None,
        "progress": task.progress,
        "message": task.message,
        "segments_count": task.segments_count,
        "total_size_gb": task.total_size_gb,
        "error": task.error
    }

@router.get("/tasks/{task_id}/logs")
async def get_task_logs(request: Request, task_id: str, user: str = Depends(require_auth)):
    """获取任务日志"""
    task_manager = getattr(request.app.state, 'task_manager', None)
    
    if not task_manager:
        raise HTTPException(status_code=500, detail="任务管理器未初始化")
    
    task = await task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    
    return {
        "task_id": task_id,
        "task_name": task.task_name,
        "status": task.status,
        "logs": task.logs
    }


@router.get("/health")
async def health_check():
    """健康检查"""
    return {"status": "ok", "timestamp": datetime.now().isoformat()} 

@router.post("/monitor/auto-process")
async def set_auto_process(request: Request, user: str = Depends(require_auth)):
    """设置自动处理状态"""
    try:
        body = await request.json()
    except:
        raise HTTPException(status_code=400, detail="请求体格式错误")
    
    if 'enabled' not in body:
        raise HTTPException(status_code=400, detail="缺少enabled参数")
    
    enabled = body.get('enabled', False)
    
    # 从app.state获取monitor
    monitor = getattr(request.app.state, 'monitor', None)
    if not monitor:
        raise HTTPException(status_code=500, detail="监控服务未初始化")
    
    # 保存到内存
    monitor.auto_process_enabled = enabled
    
    # 持久化到配置文件
    try:
        import yaml
        config_path = config.config_dir / "config.local.yaml"
        current_config = {}
        
        if config_path.exists():
            with open(config_path, 'r', encoding='utf-8') as f:
                current_config = yaml.safe_load(f) or {}
        
        # 确保monitor配置存在
        if 'monitor' not in current_config:
            current_config['monitor'] = {}
        
        current_config['monitor']['auto_process_enabled'] = enabled
        
        # 写回配置文件
        with open(config_path, 'w', encoding='utf-8') as f:
            yaml.dump(current_config, f, default_flow_style=False, allow_unicode=True)
        
        logger.info(f"自动处理状态已保存到配置文件: {enabled}")
        
    except Exception as e:
        logger.error(f"保存自动处理状态到配置文件失败: {e}")
        # 即使保存失败也不影响功能，只是重启后会丢失状态
    
    logger.info(f"自动处理状态已设置为: {enabled}")
    return {"success": True, "enabled": enabled}

@router.get("/monitor/auto-process")
async def get_auto_process(request: Request, user: str = Depends(require_auth)):
    """获取自动处理状态"""
    # 从app.state获取monitor
    monitor = getattr(request.app.state, 'monitor', None)
    if not monitor:
        return {"enabled": False}
    
    return {"enabled": getattr(monitor, 'auto_process_enabled', False)}

# 配置管理相关模型
class ConfigUpdateRequest(BaseModel):
    """配置更新请求"""
    room_id: Optional[str] = None
    room_directory_name: Optional[str] = None
    recordings_dir: Optional[str] = None
    output_dir: Optional[str] = None
    recording_cooldown: Optional[int] = None
    enable_feishu_upload: Optional[bool] = None
    skip_existing_analysis: Optional[bool] = None
    enable_batch_analysis: Optional[bool] = None
    cache_enabled: Optional[bool] = None
    gemini_model: Optional[str] = None
    openai_model: Optional[str] = None
    monitor: Optional[Dict[str, Any]] = None

@router.get("/config")
async def get_config(user=Depends(require_auth)):
    """获取当前配置"""
    try:
        editable_config = config.get_editable_config()
        sensitive_template = config.get_sensitive_config_template()
        
        return {
            "success": True,
            "config": editable_config,
            "sensitive_template": sensitive_template,
            "config_dir": str(config.config_dir)
        }
    except Exception as e:
        logger.error(f"获取配置失败: {e}")
        raise HTTPException(status_code=500, detail=f"获取配置失败: {str(e)}")

@router.post("/config")
async def update_config(request_data: ConfigUpdateRequest, request: Request, user=Depends(require_auth)):
    """更新配置"""
    try:
        # 转换为字典，过滤None值
        updates = {k: v for k, v in request_data.dict().items() if v is not None}
        
        if not updates:
            raise HTTPException(status_code=400, detail="没有需要更新的配置项")
        
        # 更新配置文件
        success = config.update_config(updates)
        
        if success:
            # 如果更新包含房间配置，自动重启监控服务
            need_restart = any(key in updates for key in ['room_id', 'room_directory_name'])
            
            if need_restart:
                # 获取现有的服务实例
                monitor = getattr(request.app.state, 'monitor', None)
                
                if monitor:
                    # 保存当前自动处理状态
                    current_auto_process = getattr(monitor, 'auto_process_enabled', False)
                    
                    # 停止现有监控
                    await monitor.stop()
                    logger.info("配置更新后停止现有监控服务")
                    
                    # 重新初始化监控服务（使用新配置）
                    from ..services.monitor import LiveMonitor
                    new_monitor = LiveMonitor(room_id=config.room_id)
                    
                    # 恢复自动处理状态（如果配置文件中没有，则保持当前状态）
                    if not config.auto_process_enabled and current_auto_process:
                        new_monitor.auto_process_enabled = current_auto_process
                        logger.info(f"恢复自动处理状态: {current_auto_process}")
                    
                    # 更新应用状态
                    request.app.state.monitor = new_monitor
                    
                    # 如果配置了自动启动，则启动监控
                    if config.get('monitor.auto_start', True):
                        asyncio.create_task(new_monitor.start())
                        logger.info("配置更新后启动新的监控服务")
                
                # 重新初始化录播管理器（使用新的录播路径）
                recording_manager = getattr(request.app.state, 'recording_manager', None)
                if recording_manager:
                    logger.info("配置更新后重新初始化录播管理器")
                    from ..services.recording_manager import RecordingManager
                    new_recording_manager = RecordingManager(
                        recording_dir=config.recording_source_dir,
                        segment_gap=config.get('recording.segment_gap', 1800)
                    )
                    
                    # 更新应用状态
                    request.app.state.recording_manager = new_recording_manager
                    logger.info(f"录播管理器已更新到新的录播路径: {config.recording_source_dir}")
            
            return {
                "success": True,
                "message": "配置已更新" + ("，监控服务已重启" if need_restart else ""),
                "updated_config": config.get_editable_config()
            }
        else:
            raise HTTPException(status_code=500, detail="配置更新失败")
            
    except Exception as e:
        logger.error(f"更新配置失败: {e}")
        raise HTTPException(status_code=500, detail=f"更新配置失败: {str(e)}")

@router.post("/config/reload")
async def reload_service(request: Request, user=Depends(require_auth)):
    """重新加载配置并重启相关服务"""
    try:
        # 重新加载配置
        config.reload_config()
        
        # 获取现有的服务实例
        monitor = getattr(request.app.state, 'monitor', None)
        
        if monitor:
            # 保存当前自动处理状态
            current_auto_process = getattr(monitor, 'auto_process_enabled', False)
            
            # 停止现有监控
            await monitor.stop()
            logger.info("已停止现有监控服务")
            
            # 重新初始化监控服务（使用新配置）
            from ..services.monitor import LiveMonitor
            new_monitor = LiveMonitor(room_id=config.room_id)
            
            # 恢复自动处理状态（如果配置文件中没有，则保持当前状态）
            if not config.auto_process_enabled and current_auto_process:
                new_monitor.auto_process_enabled = current_auto_process
                logger.info(f"恢复自动处理状态: {current_auto_process}")
            
            # 更新应用状态
            request.app.state.monitor = new_monitor
            
            # 如果配置了自动启动，则启动监控
            if config.get('monitor.auto_start', True):
                asyncio.create_task(new_monitor.start())
                logger.info("已启动新的监控服务")
            
        return {
            "success": True,
            "message": "配置已重新加载，服务已重启",
            "new_config": config.get_editable_config()
        }
        
    except Exception as e:
        logger.error(f"重新加载服务失败: {e}")
        raise HTTPException(status_code=500, detail=f"重新加载服务失败: {str(e)}")

@router.get("/config/status")
async def get_config_status(request: Request):
    """获取配置和服务状态"""
    try:
        monitor = getattr(request.app.state, 'monitor', None)
        
        return {
            "config_loaded": True,
            "monitor_active": monitor is not None and monitor.is_running if monitor else False,
            "room_id": config.room_id,
            "room_directory_name": config.room_directory_name,
            "auto_start": config.get('monitor.auto_start', True)
        }
    except Exception as e:
        logger.error(f"获取配置状态失败: {e}")
        return {
            "config_loaded": False,
            "monitor_active": False,
            "error": str(e)
        } 