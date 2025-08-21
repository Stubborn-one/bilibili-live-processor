"""
FastAPI 应用主文件
提供Web UI和REST API接口
"""
from fastapi import FastAPI, HTTPException, BackgroundTasks, Request, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import asyncio
import logging
from typing import Optional, List, Dict, Any
from datetime import datetime

from .routes import router, require_auth
from ..services.monitor import LiveMonitor
from ..services.recording_manager import RecordingManager
from ..services.task_manager import TaskManager
from ..services.media_processor import MediaProcessor
from ..utils.config import config

logger = logging.getLogger(__name__)

# 全局实例
monitor: Optional[LiveMonitor] = None
recording_manager: Optional[RecordingManager] = None
task_manager: Optional[TaskManager] = None
media_processor: Optional[MediaProcessor] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    global monitor, recording_manager, task_manager, media_processor
    
    # 启动时初始化
    logger.info("初始化应用...")
    
    # 创建任务管理器
    task_manager = TaskManager()
    
    # 创建媒体处理器
    media_processor = MediaProcessor(output_dir=config.output_dir)
    
    # 创建录播管理器
    recording_manager = RecordingManager(
        recording_dir=config.recording_source_dir,
        segment_gap=config.get('recording.segment_gap', 1800)
    )
    
    # 创建监控器（传入TaskManager实例）
    if config.get('monitor.enabled', True):
        monitor = LiveMonitor(task_manager=task_manager)
        
        # 不再设置额外的关播回调，让监控器内置的自动处理功能工作
        # 监控器内部的 _handle_live_end 方法会自动调用 _auto_process_recordings
            
        # 默认启动监控（可通过配置禁用）
        if config.get('monitor.auto_start', True):
            logger.info("自动启动直播监控...")
            # 在后台启动监控，避免阻塞应用启动
            asyncio.create_task(monitor.start())
    
    # 将服务实例保存到app.state，方便后续重新初始化
    app.state.monitor = monitor
    app.state.recording_manager = recording_manager
    app.state.task_manager = task_manager
    app.state.media_processor = media_processor
    
    yield
    
    # 关闭时清理
    logger.info("关闭应用...")
    if monitor and monitor.is_running:
        await monitor.stop()


# 创建应用
app = FastAPI(
    title="直播处理服务",
    description="直播录播自动处理系统",
    version="1.0.0",
    lifespan=lifespan
)

# CORS中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(router, prefix="/api")

# 文件下载路由
@app.get("/download/{file_type}/{filename}")
async def download_file(file_type: str, filename: str, user: str = Depends(require_auth)):
    """下载输出文件（支持AI分析报告等）"""
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    import mimetypes
    
    # 验证文件类型
    allowed_types = ["audio", "danmaku", "ai_analysis", "report"]
    if file_type not in allowed_types:
        raise HTTPException(status_code=400, detail="不支持的文件类型")
    
    # 构建文件路径
    file_path = Path(config.output_dir) / filename
    
    # 安全检查 - 确保文件在输出目录内
    try:
        file_path = file_path.resolve()
        output_dir = Path(config.output_dir).resolve()
        if not str(file_path).startswith(str(output_dir)):
            raise HTTPException(status_code=403, detail="访问被拒绝")
    except:
        raise HTTPException(status_code=400, detail="文件路径无效")
    
    # 检查文件是否存在
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="文件不存在")
    
    # 根据文件类型设置合适的Content-Type
    content_type = None
    if file_type == "ai_analysis":
        content_type = "text/markdown; charset=utf-8"
    elif file_type == "audio":
        content_type = "audio/mpeg"
    elif file_type == "danmaku":
        content_type = "text/plain; charset=utf-8"
    elif file_type == "report":
        content_type = "application/json; charset=utf-8"
    else:
        content_type, _ = mimetypes.guess_type(str(file_path))
    
    return FileResponse(
        path=str(file_path),
        filename=filename,
        media_type=content_type
    )


@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    """首页 - 带登录的Web UI"""
    from .routes import get_current_user
    
    user = get_current_user(request)
    if not user:
        # 未登录，显示登录页面
        return HTMLResponse(content=login_html())
    
    # 已登录，显示主界面
    html_content = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>直播处理服务</title>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
            body {
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
                margin: 0;
                padding: 0;
                background: #f5f5f5;
            }
            .container {
                max-width: 1200px;
                margin: 0 auto;
                padding: 20px;
            }
            .header {
                background: white;
                padding: 20px;
                border-radius: 8px;
                box-shadow: 0 2px 4px rgba(0,0,0,0.1);
                margin-bottom: 20px;
            }
            .card {
                background: white;
                padding: 20px;
                border-radius: 8px;
                box-shadow: 0 2px 4px rgba(0,0,0,0.1);
                margin-bottom: 20px;
            }
            h1 {
                margin: 0 0 10px 0;
                color: #333;
            }
            .status {
                display: inline-block;
                padding: 4px 12px;
                border-radius: 4px;
                font-size: 14px;
                font-weight: 500;
            }
            .status.online {
                background: #d4edda;
                color: #155724;
            }
            .status.offline {
                background: #f8d7da;
                color: #721c24;
            }
            
            /* 开关样式 */
            .switch {
                position: relative;
                display: inline-block;
                width: 50px;
                height: 25px;
            }
            
            .switch input {
                opacity: 0;
                width: 0;
                height: 0;
            }
            
            .slider {
                position: absolute;
                cursor: pointer;
                top: 0;
                left: 0;
                right: 0;
                bottom: 0;
                background-color: #ccc;
                transition: .4s;
                border-radius: 25px;
            }
            
            .slider:before {
                position: absolute;
                content: "";
                height: 19px;
                width: 19px;
                left: 3px;
                bottom: 3px;
                background-color: white;
                transition: .4s;
                border-radius: 50%;
            }
            
            input:checked + .slider {
                background-color: #28a745;
            }
            
            input:checked + .slider:before {
                transform: translateX(25px);
            }
            .button {
                display: inline-block;
                padding: 8px 16px;
                background: #007bff;
                color: white;
                border: none;
                border-radius: 4px;
                cursor: pointer;
                text-decoration: none;
                font-size: 14px;
                margin-right: 10px;
            }
            .button:hover {
                background: #0056b3;
            }
            .button.danger {
                background: #dc3545;
            }
            .button.danger:hover {
                background: #c82333;
            }
            .button.secondary {
                background: #6c757d;
            }
            .button.secondary:hover {
                background: #545b62;
            }
            .recordings-list {
                margin-top: 20px;
            }
            .recording-item {
                display: flex;
                align-items: center;
                padding: 15px;
                border-bottom: 1px solid #eee;
                transition: background-color 0.2s;
                cursor: pointer;
            }
            .recording-item:hover {
                background-color: #f8f9fa;
            }
            .recording-item.selected {
                background-color: #e7f3ff;
                border-left: 3px solid #007bff;
            }
            .recording-item:last-child {
                border-bottom: none;
            }
            .recording-checkbox {
                margin-right: 15px;
                cursor: pointer;
            }
            .recording-info {
                flex: 1;
                min-width: 0;
            }
            .recording-info h4 {
                margin: 0 0 5px 0;
                color: #333;
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
            }
            .recording-info p {
                margin: 0;
                color: #666;
                font-size: 14px;
            }
            .recording-segments {
                margin-top: 8px;
                padding: 8px;
                background: #f8f9fa;
                border-radius: 4px;
                font-size: 12px;
                display: none;
            }
            .recording-segments.expanded {
                display: block;
            }
            .segment-detail {
                background: #f0f0f0;
                padding: 6px 10px;
                border-radius: 4px;
                font-size: 13px;
                margin-top: 5px;
                display: flex;
                gap: 15px;
                align-items: center;
            }
            .recording-actions {
                display: flex;
                gap: 8px;
                align-items: center;
            }
            .expand-btn {
                background: none;
                border: 1px solid #ddd;
                border-radius: 4px;
                padding: 4px 8px;
                cursor: pointer;
                font-size: 12px;
                color: #666;
            }
            .expand-btn:hover {
                background: #f0f0f0;
            }
            /* 任务相关样式 */
            .task-item {
                background: white;
                padding: 15px;
                border-radius: 6px;
                margin-bottom: 10px;
                border: 1px solid #ddd;
                transition: all 0.3s;
            }
            .task-item:hover {
                box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            }
            .task-header {
                display: flex;
                justify-content: space-between;
                align-items: center;
                margin-bottom: 10px;
            }
            .task-status {
                display: inline-block;
                padding: 4px 12px;
                border-radius: 4px;
                font-size: 13px;
                font-weight: 500;
            }
            .task-status.pending {
                background: #f0f0f0;
                color: #666;
            }
            .task-status.processing {
                background: #fff3cd;
                color: #856404;
            }
            .task-status.completed {
                background: #d4edda;
                color: #155724;
            }
            .task-status.failed {
                background: #f8d7da;
                color: #721c24;
            }
            .progress-bar {
                width: 100%;
                height: 20px;
                background: #f0f0f0;
                border-radius: 10px;
                overflow: hidden;
                margin: 10px 0;
            }
            .progress-fill {
                height: 100%;
                background: #007bff;
                transition: width 0.3s;
                display: flex;
                align-items: center;
                justify-content: center;
                color: white;
                font-size: 12px;
            }
            .task-logs {
                background: #f8f9fa;
                padding: 10px;
                border-radius: 4px;
                max-height: 300px;
                overflow-y: auto;
                font-family: monospace;
                font-size: 12px;
                line-height: 1.5;
            }
            .tabs {
                display: flex;
                gap: 10px;
                margin-bottom: 20px;
                border-bottom: 2px solid #ddd;
            }
            .tab {
                padding: 10px 20px;
                cursor: pointer;
                border-bottom: 2px solid transparent;
                transition: all 0.3s;
            }
            .tab.active {
                color: #007bff;
                border-bottom-color: #007bff;
            }
            .tab-content {
                display: none;
            }
            .tab-content.active {
                display: block;
            }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <div>
                        <h1>直播处理服务</h1>
                        <p>自动监控直播状态，处理录播文件</p>
                    </div>
                    <div>
                        <span style="margin-right: 1rem; color: #666;">👤 admin</span>
                        <button onclick="logout()" style="padding: 0.5rem 1rem; background: #dc3545; color: white; border: none; border-radius: 4px; cursor: pointer;">登出</button>
                    </div>
                </div>
            </div>
            
            <div class="card">
                <h2>服务状态</h2>
                <div id="status">
                    <p>监控状态：<span id="monitor-status" class="status">加载中...</span></p>
                    <p>直播状态：<span id="live-status" class="status">加载中...</span></p>
                    <p>房间号：<span id="room-id">-</span></p>
                    <p>录播目录：<span id="recording-dir">-</span></p>
                </div>
                <div style="margin-top: 20px;">
                    <button id="monitor-toggle-btn" class="button" onclick="toggleMonitor()">启动监控</button>
                    <button class="button secondary" onclick="refreshStatus()">手动刷新</button>
                    <button class="button secondary" onclick="checkLiveNow()">立即检查</button>
                </div>
                
                <div style="margin-top: 15px; padding: 10px; background: #e8f4f8; border-radius: 4px; border-left: 4px solid #17a2b8;">
                    <div style="display: flex; align-items: center; justify-content: space-between;">
                        <div>
                            <strong>🤖 自动处理：</strong>
                            <span id="auto-process-status" style="margin-left: 8px;">未启用</span>
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="auto-process-toggle" onchange="toggleAutoProcess()">
                            <span class="slider"></span>
                        </label>
                    </div>
                    <div style="font-size: 12px; color: #666; margin-top: 5px;">
                        开启后，检测到关播将自动查找并处理录播文件
                    </div>
                </div>
                
                <div style="margin-top: 15px; padding: 10px; background: #f8f9fa; border-radius: 4px; font-size: 14px; color: #666;">
                    <strong>🔧 功能说明：</strong><br>
                    • <strong>启动/停止监控</strong>：开启后每30秒自动检查直播状态<br>
                    • <strong>自动处理</strong>：关播后自动根据开播时间查找录播并处理<br>
                    • <strong>手动刷新</strong>：刷新页面显示的状态信息和录播列表<br>
                    • <strong>立即检查</strong>：手动触发一次直播状态检查
                </div>
            </div>
            
            <div class="card">
                <div class="tabs">
                    <div class="tab active" onclick="switchTab('recordings')">录播管理</div>
                    <div class="tab" onclick="switchTab('tasks')">任务中心</div>
                    <div class="tab" onclick="switchTab('config')">配置管理</div>
                </div>
                
                <div id="recordings" class="tab-content active">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 15px;">
                        <h3>录播片段管理</h3>
                        <div style="display: flex; gap: 10px; align-items: center;">
                            <span id="selected-count" style="color: #666; font-size: 14px;">已选择 0 个片段</span>
                            <button id="process-segments-btn" class="button" onclick="processSelectedSegments()" disabled>处理选中片段</button>
                            <button class="button secondary" onclick="toggleSelectAll()">全选/取消</button>
                        </div>
                    </div>
                    
                    <!-- 筛选器 -->
                    <div style="background: #f8f9fa; padding: 15px; border-radius: 6px; margin-bottom: 20px;">
                        <div style="display: grid; grid-template-columns: auto auto auto 1fr; gap: 15px; align-items: center;">
                            <div>
                                <label style="font-size: 14px; color: #666;">开始日期：</label>
                                <input type="date" id="filter-start-date" style="padding: 6px; border: 1px solid #ddd; border-radius: 4px;">
                            </div>
                            <div>
                                <label style="font-size: 14px; color: #666;">结束日期：</label>
                                <input type="date" id="filter-end-date" style="padding: 6px; border: 1px solid #ddd; border-radius: 4px;">
                            </div>
                            <div>
                                <label style="font-size: 14px; color: #666;">每页：</label>
                                <select id="page-size" style="padding: 6px; border: 1px solid #ddd; border-radius: 4px;">
                                    <option value="30">30</option>
                                    <option value="50" selected>50</option>
                                    <option value="100">100</option>
                                </select>
                            </div>
                            <div style="text-align: right;">
                                <button class="button secondary" onclick="applyFilters()">应用筛选</button>
                                <button class="button secondary" onclick="clearFilters()">清除</button>
                            </div>
                        </div>
                    </div>
                    
                    <!-- 录播列表 -->
                    <div id="recordings-container">
                        <div id="recordings-list" class="recordings-list">
                            <p>加载中...</p>
                        </div>
                        
                        <!-- 分页器 -->
                        <div id="pagination" style="display: flex; justify-content: center; align-items: center; gap: 10px; margin-top: 20px; display: none;">
                            <button id="prev-page" class="button secondary" onclick="changePage(-1)">上一页</button>
                            <span id="page-info">第 1 页，共 1 页</span>
                            <button id="next-page" class="button secondary" onclick="changePage(1)">下一页</button>
                        </div>
                    </div>
                    
                    <!-- 处理选项 -->
                    <div id="segment-options" style="background: #f0f8ff; padding: 15px; border-radius: 6px; margin-top: 20px; display: none;">
                        <h4>处理选项</h4>
                        <div style="margin-bottom: 15px;">
                            <label>任务名称（可选）：</label>
                            <input type="text" id="task-name" placeholder="自动生成" style="width: 300px; padding: 6px; border: 1px solid #ddd; border-radius: 4px;">
                        </div>
                        <label style="display: block; margin: 10px 0;">
                            <input type="checkbox" id="merge-as-one" checked>
                            <span style="margin-left: 8px;">将选中片段合并为一个视频文件</span>
                        </label>
                        <label style="display: block; margin: 10px 0;">
                            <input type="checkbox" id="force-process">
                            <span style="margin-left: 8px;">强制重新处理（覆盖已存在的结果）</span>
                        </label>
                        <div style="background: #fffacd; padding: 10px; border-radius: 4px; margin-top: 15px;">
                            <p style="font-size: 14px; color: #856404; margin: 0;">
                                ⚠️ <strong>重要提示：</strong><br>
                                • 录播软件的自动分段可能不准确，请仔细选择属于同一次直播的片段<br>
                                • 建议查看时间戳，确保选中的片段是连续的<br>
                                • 可以点击"查看详情"查看每个片段的具体信息
                            </p>
                        </div>
                    </div>
                </div>
                
                <div id="config" class="tab-content">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px;">
                    <h3>配置管理</h3>
                        <div style="display: flex; gap: 10px;">
                            <button class="button secondary" onclick="loadCurrentConfig()">🔄 刷新配置</button>
                            <button class="button" onclick="showConfigEditor()">✏️ 编辑配置</button>
                            <button class="button" style="background: #dc3545;" onclick="reloadService()">🔄 重启服务</button>
                        </div>
                    </div>
                    
                    <!-- 当前配置显示 -->
                    <div id="config-display">
                    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 20px;">
                        <div class="card" style="margin: 0; padding: 15px;">
                                <h4>🏠 直播间配置</h4>
                                <div id="room-config-display">
                                    <p><strong>房间ID：</strong><span id="display-room-id">-</span></p>
                                    <p><strong>目录名：</strong><span id="display-directory-name">-</span></p>
                                    <p><strong>录播路径：</strong><code id="display-recording-path">-</code></p>
                                    <p><strong>输出路径：</strong><code id="display-output-path">-</code></p>
                                    <p><strong>处理延迟：</strong><span id="display-cooldown">-</span> 秒</p>
                            </div>
                            </div>
                            
                            <div class="card" style="margin: 0; padding: 15px;">
                                <h4>🤖 AI模型配置</h4>
                                <div id="model-config-display">
                                    <p><strong>Gemini模型：</strong><span id="display-gemini-model">-</span></p>
                                    <p><strong>OpenAI模型：</strong><span id="display-openai-model">-</span></p>
                                    <p><strong>跳过已分析：</strong><span id="display-skip-existing">-</span></p>
                                    <p><strong>批量分析：</strong><span id="display-batch-analysis">-</span></p>
                                    <p><strong>缓存功能：</strong><span id="display-cache-enabled">-</span></p>
                                </div>
                            </div>
                        </div>
                        
                        <div class="card" style="margin-top: 20px; padding: 15px;">
                            <h4>⚙️ 监控服务配置</h4>
                            <div id="monitor-config-display" style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 15px;">
                                                        <p><strong>自动启动：</strong><span id="display-auto-start">-</span></p>
                        <p><strong>轮询间隔：</strong><span id="display-poll-interval">-</span> 秒</p>
                        <p><strong>处理延迟：</strong><span id="display-monitor-cooldown">-</span> 秒</p>
                        <p><strong>时间缓冲：</strong><span id="display-time-buffer">-</span> 分钟</p>
                            </div>
                        </div>
                        
                            <div style="margin-top: 15px; padding: 10px; background: #e7f3ff; border-radius: 4px; font-size: 14px;">
                            <strong>💡 配置说明：</strong><br>
                            • <strong>房间ID</strong>：要监控的B站直播间ID<br>
                            • <strong>目录名</strong>：录播软件保存文件的目录名（通常为直播间ID）<br>
                            • <strong>处理延迟</strong>：关播后等待多少秒再开始处理（确保文件稳定）<br>
                            • <strong>时间缓冲</strong>：自动处理时向前/向后多找几分钟的录播片段
                            </div>
                        </div>
                        
                    <!-- 配置编辑器 -->
                    <div id="config-editor" style="display: none;">
                        <form id="config-form">
                            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-bottom: 20px;">
                        <div class="card" style="margin: 0; padding: 15px;">
                                    <h4>🏠 直播间配置</h4>
                                    <div style="margin-bottom: 15px;">
                                        <label style="display: block; margin-bottom: 5px;">房间ID *</label>
                                        <input type="text" id="edit-room-id" required style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px;">
                            </div>
                                    <div style="margin-bottom: 15px;">
                                        <label style="display: block; margin-bottom: 5px;">目录名</label>
                                        <input type="text" id="edit-directory-name" placeholder="留空使用房间ID" style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px;">
                        </div>
                                    <div style="margin-bottom: 15px;">
                                        <label style="display: block; margin-bottom: 5px; color: #666;">录播路径（自动计算）</label>
                                        <input type="text" id="edit-recording-path" readonly style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px; background: #f5f5f5; color: #666;">
                                        <small style="color: #888;">= /data/recordings/ + 目录名</small>
                                    </div>
                                    <div style="margin-bottom: 15px;">
                                        <label style="display: block; margin-bottom: 5px;">处理延迟（秒）</label>
                                        <input type="number" id="edit-cooldown" min="0" max="3600" style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px;">
                                    </div>
                                </div>
                                
                                <div class="card" style="margin: 0; padding: 15px;">
                                    <h4>🤖 AI模型配置</h4>
                                    <div style="margin-bottom: 15px;">
                                        <label style="display: block; margin-bottom: 5px;">Gemini模型</label>
                                        <input type="text" id="edit-gemini-model" style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px;">
                                    </div>
                                    <div style="margin-bottom: 15px;">
                                        <label style="display: block; margin-bottom: 5px;">OpenAI模型</label>
                                        <input type="text" id="edit-openai-model" style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px;">
                                    </div>
                                    <div style="margin-bottom: 15px;">
                                        <label style="display: flex; align-items: center;">
                                            <input type="checkbox" id="edit-skip-existing" style="margin-right: 8px;">
                                            跳过已存在的分析结果
                                        </label>
                                    </div>
                                    <div style="margin-bottom: 15px;">
                                        <label style="display: flex; align-items: center;">
                                            <input type="checkbox" id="edit-batch-analysis" style="margin-right: 8px;">
                                            启用批量分析
                                        </label>
                                    </div>
                                    <div style="margin-bottom: 15px;">
                                        <label style="display: flex; align-items: center;">
                                            <input type="checkbox" id="edit-cache-enabled" style="margin-right: 8px;">
                                            启用文件上传缓存
                                        </label>
                                    </div>
                                    <div style="margin-bottom: 15px;">
                                        <label style="display: flex; align-items: center;">
                                            <input type="checkbox" id="edit-feishu-upload" style="margin-right: 8px;">
                                            启用飞书文档上传
                                        </label>
                                    </div>
                                </div>
                            </div>
                            
                            <div class="card" style="margin-bottom: 20px; padding: 15px;">
                                <h4>⚙️ 监控服务配置</h4>
                                <div style="display: grid; grid-template-columns: repeat(4, 1fr); gap: 15px;">
                                    <div>
                                        <label style="display: flex; align-items: center;">
                                            <input type="checkbox" id="edit-auto-start" style="margin-right: 8px;">
                                            服务自动启动
                                        </label>
                                    </div>
                                    <div>
                                        <label style="display: block; margin-bottom: 5px;">轮询间隔（秒）</label>
                                        <input type="number" id="edit-poll-interval" min="5" max="300" style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px;" 
                                               title="检查直播状态的间隔时间，越小响应越快但消耗更多资源">
                                    </div>
                                    <div>
                                        <label style="display: block; margin-bottom: 5px;">处理延迟（秒）</label>
                                        <input type="number" id="edit-monitor-cooldown" min="0" max="3600" style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px;">
                                    </div>
                                    <div>
                                        <label style="display: block; margin-bottom: 5px;">时间缓冲（分钟）</label>
                                        <input type="number" id="edit-time-buffer" min="0" max="60" style="width: 100%; padding: 8px; border: 1px solid #ddd; border-radius: 4px;">
                                    </div>
                                </div>
                            </div>
                            
                            <div style="display: flex; gap: 10px; justify-content: center;">
                                <button type="button" class="button secondary" onclick="cancelConfigEdit()">取消</button>
                                <button type="submit" class="button">保存配置</button>
                            </div>
                        </form>
                    </div>
                </div>
                
                <div id="tasks" class="tab-content">
                    <h3>任务中心</h3>
                    <div style="margin-bottom: 20px;">
                        <button class="button secondary" onclick="refreshTasks()">🔄 刷新任务列表</button>
                        <span style="margin-left: 10px; color: #666;">自动每5秒刷新</span>
                    </div>
                    
                    <div id="tasks-list">
                        <p>加载中...</p>
                    </div>
                    
                    <!-- 任务详情模态框 -->
                    <div id="task-modal" style="display: none; position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.5); z-index: 1000;">
                        <div style="position: relative; width: 80%; max-width: 800px; margin: 50px auto; background: white; border-radius: 8px; padding: 20px;">
                            <button onclick="closeTaskModal()" style="position: absolute; right: 20px; top: 20px; background: none; border: none; font-size: 24px; cursor: pointer;">×</button>
                            <h3 id="modal-task-name">任务详情</h3>
                            <div id="modal-task-content" style="margin-top: 20px;">
                                <!-- 任务详情内容 -->
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
        
        <script>
            // 登出功能
            async function logout() {
                try {
                    await fetch('/api/auth/logout', {
                        method: 'POST',
                        credentials: 'include'
                    });
                    window.location.reload();
                } catch (error) {
                    console.error('登出失败:', error);
                    alert('登出失败，请重试');
                }
            }
            
            // 切换标签页
            function switchTab(tabName) {
                document.querySelectorAll('.tab').forEach(tab => {
                    tab.classList.remove('active');
                });
                document.querySelectorAll('.tab-content').forEach(content => {
                    content.classList.remove('active');
                });
                
                event.target.classList.add('active');
                document.getElementById(tabName).classList.add('active');
                
                // 如果切换到配置页面，加载配置信息并设置表单监听器
                if (tabName === 'config') {
                    loadConfigInfo();
                    setupConfigForm();
                }
                
                // 如果切换到任务页面，加载任务列表
                if (tabName === 'tasks') {
                    loadTasks();
                    startTaskAutoRefresh();
                } else {
                    stopTaskAutoRefresh();
                }
            }
            
            // 刷新状态
            async function refreshStatus() {
                try {
                    console.log('开始刷新状态...');
                    const response = await fetch('/api/status');
                    if (!response.ok) {
                        if (response.status === 401) {
                            // 未登录，跳过状态更新
                            console.log('用户未登录，跳过状态更新');
                            return;
                        }
                        throw new Error(`HTTP ${response.status}`);
                    }
                    const data = await response.json();
                    console.log('获取到状态数据:', data);
                    
                    // 更新监控状态
                    const monitorStatus = document.getElementById('monitor-status');
                    if (monitorStatus) {
                        const isRunning = data.monitor?.is_running;
                    monitorStatus.textContent = isRunning ? '运行中' : '已停止';
                    monitorStatus.className = 'status ' + (isRunning ? 'online' : 'offline');
                        console.log('监控状态已更新:', isRunning);
                    }
                    
                    // 更新监控按钮文字
                    const toggleBtn = document.getElementById('monitor-toggle-btn');
                    if (toggleBtn) {
                        const isRunning = data.monitor?.is_running;
                    toggleBtn.textContent = isRunning ? '停止监控' : '启动监控';
                    toggleBtn.className = isRunning ? 'button danger' : 'button';
                    }
                    
                    // 更新直播状态
                    const liveStatus = document.getElementById('live-status');
                    if (liveStatus) {
                    const status = data.live_status || '未知';
                    liveStatus.textContent = status;
                    liveStatus.className = 'status ' + (status === 'LIVE' ? 'online' : 'offline');
                        console.log('直播状态已更新:', status);
                    }
                    
                    // 更新房间号
                    const roomIdEl = document.getElementById('room-id');
                    if (roomIdEl) {
                        roomIdEl.textContent = data.room_id || '-';
                        console.log('房间号已更新:', data.room_id);
                    }
                    
                    // 获取并更新录播目录信息
                    try {
                        const roomConfigResponse = await fetch('/api/config/room');
                        if (roomConfigResponse.ok) {
                        const roomConfigData = await roomConfigResponse.json();
                            const recordingDirEl = document.getElementById('recording-dir');
                            if (recordingDirEl) {
                                recordingDirEl.textContent = 
                            `${roomConfigData.directory_name} (${roomConfigData.recording_source_dir})`;
                                console.log('录播目录已更新');
                            }
                        }
                    } catch (error) {
                        console.error('获取录播目录配置失败:', error);
                        const recordingDirEl = document.getElementById('recording-dir');
                        if (recordingDirEl) {
                            recordingDirEl.textContent = '配置获取失败';
                        }
                    }
                    
                    // 简化初始化，避免过多异步调用
                    console.log('状态刷新完成');
                } catch (error) {
                    console.error('获取状态失败:', error);
                    alert('刷新状态失败，请检查网络连接');
                }
            }
            
            // 切换监控
            async function toggleMonitor() {
                try {
                    const toggleBtn = document.getElementById('monitor-toggle-btn');
                    const originalText = toggleBtn.textContent;
                    toggleBtn.textContent = '操作中...';
                    toggleBtn.disabled = true;
                    
                    const response = await fetch('/api/status');
                    const data = await response.json();
                    
                    const endpoint = data.monitor.is_running ? '/api/monitor/stop' : '/api/monitor/start';
                    const result = await fetch(endpoint, { method: 'POST' });
                    
                    if (result.ok) {
                        // 刷新状态
                        setTimeout(refreshStatus, 1000);
                    } else {
                        alert('操作失败，请重试');
                        toggleBtn.textContent = originalText;
                        toggleBtn.disabled = false;
                    }
                } catch (error) {
                    console.error('切换监控失败:', error);
                    alert('网络错误，请重试');
                    const toggleBtn = document.getElementById('monitor-toggle-btn');
                    toggleBtn.disabled = false;
                }
            }
            
            // 切换自动处理状态
            async function toggleAutoProcess() {
                try {
                    const checkbox = document.getElementById('auto-process-toggle');
                    const enabled = checkbox.checked;
                    
                    const response = await fetch('/api/monitor/auto-process', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({ enabled: enabled })
                    });
                    
                    if (response.ok) {
                        updateAutoProcessStatus(enabled);
                        console.log('自动处理状态已更新:', enabled ? '启用' : '禁用');
                    } else {
                        // 操作失败，回滚开关状态
                        checkbox.checked = !enabled;
                        alert('设置失败');
                    }
                } catch (error) {
                    console.error('切换自动处理状态失败:', error);
                    // 操作失败，回滚开关状态
                    const checkbox = document.getElementById('auto-process-toggle');
                    checkbox.checked = !checkbox.checked;
                    alert('切换自动处理状态失败');
                }
            }
            
            // 更新自动处理状态显示
            function updateAutoProcessStatus(enabled) {
                const statusEl = document.getElementById('auto-process-status');
                statusEl.textContent = enabled ? '已启用' : '未启用';
                statusEl.style.color = enabled ? '#28a745' : '#666';
            }
            
            // 加载自动处理状态
            async function loadAutoProcessStatus() {
                try {
                    const response = await fetch('/api/monitor/auto-process');
                    if (!response.ok) {
                        if (response.status === 401) {
                            // 未登录，跳过自动处理状态更新
                            return;
                        }
                        throw new Error(`HTTP ${response.status}`);
                    }
                    const data = await response.json();
                    
                    const checkbox = document.getElementById('auto-process-toggle');
                    checkbox.checked = data.enabled;
                    updateAutoProcessStatus(data.enabled);
                } catch (error) {
                    console.error('加载自动处理状态失败:', error);
                    // 默认为禁用状态
                    updateAutoProcessStatus(false);
                }
            }
            
            // 立即检查直播状态
            async function checkLiveNow() {
                try {
                    const checkBtn = event.target;
                    const originalText = checkBtn.textContent;
                    checkBtn.textContent = '检查中...';
                    checkBtn.disabled = true;
                    
                    // 调用监控器手动检查
                    const response = await fetch('/api/monitor/check', { method: 'POST' });
                    if (response.ok) {
                        // 等待一下再刷新状态
                        setTimeout(async () => {
                            await refreshStatus();
                            checkBtn.textContent = originalText;
                            checkBtn.disabled = false;
                        }, 2000);
                    } else {
                        alert('检查失败');
                        checkBtn.textContent = originalText;
                        checkBtn.disabled = false;
                    }
                } catch (error) {
                    console.error('立即检查失败:', error);
                    alert('网络错误');
                    event.target.textContent = '立即检查';
                    event.target.disabled = false;
                }
            }
            
            // 全局变量
            let currentPage = 1;
            let selectedSegments = new Map(); // key: unique_id, value: segment info
            let allSegments = [];
            
            // 加载录播片段列表
            async function loadRecordings(page = 1) {
                try {
                    const pageSize = document.getElementById('page-size')?.value || '50';
                    const startDate = document.getElementById('filter-start-date')?.value || '';
                    const endDate = document.getElementById('filter-end-date')?.value || '';
                    
                    let url = `/api/recordings/segments?page=${page}&page_size=${pageSize}`;
                    if (startDate) url += `&start_date=${startDate}`;
                    if (endDate) url += `&end_date=${endDate}`;
                    
                    const response = await fetch(url);
                    if (!response.ok) {
                        if (response.status === 401) {
                            // 未登录，显示提示
                            const listEl = document.getElementById('recordings-list');
                            if (listEl) {
                                listEl.innerHTML = '<p>请先登录以查看录播列表</p>';
                            }
                            return;
                        }
                        throw new Error(`HTTP ${response.status}`);
                    }
                    const data = await response.json();
                    
                    allSegments = data.segments;
                    const listEl = document.getElementById('recordings-list');
                    const paginationEl = document.getElementById('pagination');
                    
                    if (data.segments.length === 0) {
                        listEl.innerHTML = '<p>暂无录播片段</p>';
                        paginationEl.style.display = 'none';
                        return;
                    }
                    
                    // 渲染片段列表
                    listEl.innerHTML = data.segments.map(segment => {
                        const startTime = new Date(segment.start_time);
                        const durationMinutes = Math.floor(segment.duration_estimate / 60);
                        
                        return `
                        <div class="recording-item" data-segment-id="${segment.unique_id}">
                            <input type="checkbox" class="recording-checkbox" 
                                   onchange="toggleSegmentSelection('${segment.unique_id}', this.checked)">
                            <div class="recording-info">
                                <h4>${segment.title || '无标题'}</h4>
                                <p><strong>开始时间：</strong>${startTime.toLocaleString()}</p>
                                <div class="segment-detail">
                                    <span>📼 片段ID: ${segment.segment_id}</span>
                                    <span>⏱️ 约${durationMinutes}分钟</span>
                                    <span>💾 ${segment.file_size_gb}GB</span>
                                </div>
                            </div>
                            <div class="recording-actions">
                                <button class="expand-btn" onclick="toggleDetails('${segment.unique_id}')">
                                    查看详情
                                </button>
                            </div>
                        </div>
                        <div id="details-${segment.unique_id}" style="display: none; padding: 10px 15px 10px 50px; background: #f8f9fa; border-bottom: 1px solid #ddd;">
                            <p style="margin: 5px 0; font-size: 13px;"><strong>视频文件：</strong><code style="font-size: 12px;">${segment.video_path}</code></p>
                            ${segment.danmaku_path ? `<p style="margin: 5px 0; font-size: 13px;"><strong>弹幕文件：</strong><code style="font-size: 12px;">${segment.danmaku_path}</code></p>` : ''}
                        </div>
                    `;
                    }).join('');
                    
                    // 更新分页信息
                    currentPage = page;
                    updatePagination(data.pagination);
                    
                    // 恢复选中状态
                    restoreSelection();
                    
                } catch (error) {
                    console.error('加载录播片段失败:', error);
                    document.getElementById('recordings-list').innerHTML = '<p>加载失败，请重试</p>';
                }
            }
            
            // 切换片段选择
            function toggleSegmentSelection(uniqueId, checked) {
                const segment = allSegments.find(s => s.unique_id === uniqueId);
                if (!segment) return;
                
                if (checked) {
                    selectedSegments.set(uniqueId, segment);
                } else {
                    selectedSegments.delete(uniqueId);
                }
                
                // 更新选中状态显示
                updateSelectionUI();
                
                // 更新片段项的视觉状态
                const item = document.querySelector(`[data-segment-id="${uniqueId}"]`);
                if (item) {
                    item.classList.toggle('selected', checked);
                }
            }
            
            // 更新选择UI
            function updateSelectionUI() {
                const count = selectedSegments.size;
                document.getElementById('selected-count').textContent = `已选择 ${count} 个片段`;
                
                const processBtn = document.getElementById('process-segments-btn');
                processBtn.disabled = count === 0;
                
                const optionsDiv = document.getElementById('segment-options');
                optionsDiv.style.display = count > 0 ? 'block' : 'none';
                
                // 显示选中片段的总大小
                if (count > 0) {
                    const totalSize = Array.from(selectedSegments.values())
                        .reduce((sum, seg) => sum + seg.file_size_gb, 0);
                    document.getElementById('selected-count').textContent = 
                        `已选择 ${count} 个片段 (共 ${totalSize.toFixed(2)}GB)`;
                }
            }
            
            // 恢复选中状态
            function restoreSelection() {
                selectedSegments.forEach((segment, uniqueId) => {
                    const checkbox = document.querySelector(`input[onchange*="${uniqueId}"]`);
                    const item = document.querySelector(`[data-segment-id="${uniqueId}"]`);
                    if (checkbox) checkbox.checked = true;
                    if (item) item.classList.add('selected');
                });
                updateSelectionUI();
            }
            
            // 全选/取消全选
            function toggleSelectAll() {
                const checkboxes = document.querySelectorAll('.recording-checkbox');
                const allChecked = Array.from(checkboxes).every(cb => cb.checked);
                
                checkboxes.forEach(checkbox => {
                    const uniqueId = checkbox.getAttribute('onchange').match(/'([^']+)'/)[1];
                    checkbox.checked = !allChecked;
                    toggleSegmentSelection(uniqueId, !allChecked);
                });
            }
            
            // 切换详情显示
            function toggleDetails(uniqueId) {
                const detailsDiv = document.getElementById(`details-${uniqueId}`);
                const btn = event.target;
                
                if (detailsDiv.style.display === 'none') {
                    detailsDiv.style.display = 'block';
                    btn.textContent = '隐藏详情';
                } else {
                    detailsDiv.style.display = 'none';
                    btn.textContent = '查看详情';
                }
            }
            
            // 更新分页信息
            function updatePagination(pagination) {
                const paginationEl = document.getElementById('pagination');
                const pageInfo = document.getElementById('page-info');
                const prevBtn = document.getElementById('prev-page');
                const nextBtn = document.getElementById('next-page');
                
                if (pagination.total_pages <= 1) {
                    paginationEl.style.display = 'none';
                    return;
                }
                
                paginationEl.style.display = 'flex';
                pageInfo.textContent = `第 ${pagination.page} 页，共 ${pagination.total_pages} 页 (总计 ${pagination.total} 个录播)`;
                prevBtn.disabled = !pagination.has_prev;
                nextBtn.disabled = !pagination.has_next;
            }
            
            // 翻页
            function changePage(delta) {
                const newPage = currentPage + delta;
                if (newPage >= 1) {
                    loadRecordings(newPage);
                }
            }
            
            // 应用筛选
            function applyFilters() {
                selectedSegments.clear();
                loadRecordings(1);
            }
            
            // 清除筛选
            function clearFilters() {
                document.getElementById('filter-start-date').value = '';
                document.getElementById('filter-end-date').value = '';
                document.getElementById('page-size').value = '50';
                selectedSegments.clear();
                loadRecordings(1);
            }
            

            
            // 处理选中的片段
            async function processSelectedSegments() {
                if (selectedSegments.size === 0) {
                    alert('请至少选择一个片段');
                    return;
                }
                
                if (selectedSegments.size > 20) {
                    alert('单次最多处理20个片段');
                    return;
                }
                
                const taskName = document.getElementById('task-name').value.trim();
                const mergeAsOne = document.getElementById('merge-as-one').checked;
                const force = document.getElementById('force-process').checked;
                
                // 按时间排序选中的片段
                const sortedSegments = Array.from(selectedSegments.values())
                    .sort((a, b) => new Date(a.start_time) - new Date(b.start_time));
                
                // 显示确认信息
                const firstTime = new Date(sortedSegments[0].start_time).toLocaleString();
                const lastTime = new Date(sortedSegments[sortedSegments.length - 1].start_time).toLocaleString();
                const totalSize = sortedSegments.reduce((sum, seg) => sum + seg.file_size_gb, 0).toFixed(2);
                
                const message = mergeAsOne ? 
                    `确定要将选中的 ${selectedSegments.size} 个片段合并处理吗？\n\n` +
                    `时间范围：${firstTime} ~ ${lastTime}\n` +
                    `总大小：${totalSize}GB` :
                    `确定要处理选中的 ${selectedSegments.size} 个片段吗？`;
                
                if (!confirm(message)) return;
                
                try {
                    // 构建请求数据
                    const segments = sortedSegments.map(seg => ({
                        unique_id: seg.unique_id,
                        video_path: seg.video_path,
                        danmaku_path: seg.danmaku_path
                    }));
                    
                    const response = await fetch('/api/process/segments', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            segments: segments,
                            merge_as_one: mergeAsOne,
                            task_name: taskName || null,
                            force: force
                        })
                    });
                    
                    if (response.ok) {
                        const result = await response.json();
                        alert(`处理任务已提交！\n\n任务ID: ${result.task_id}\n任务名称: ${result.task_name}\n片段数量: ${result.segments_count}\n总大小: ${result.total_size_gb}GB\n\n请到任务中心查看进度`);
                        
                        // 清除选择
                        selectedSegments.clear();
                        updateSelectionUI();
                        document.getElementById('task-name').value = '';
                        
                        // 自动切换到任务中心
                        document.querySelector('[onclick*="tasks"]').click();
                    } else {
                        const error = await response.json();
                        alert(`提交失败: ${error.detail}`);
                    }
                } catch (error) {
                    console.error('处理失败:', error);
                    alert('网络错误，请重试');
                }
            }
            

            
            // 任务相关变量
            let taskRefreshInterval = null;
            
            // 加载任务列表
            async function loadTasks() {
                try {
                    const response = await fetch('/api/tasks?limit=20');
                    const tasks = await response.json();
                    
                    const tasksListEl = document.getElementById('tasks-list');
                    
                    if (tasks.length === 0) {
                        tasksListEl.innerHTML = '<p>暂无任务</p>';
                        return;
                    }
                    
                    tasksListEl.innerHTML = tasks.map(task => {
                        const statusClass = task.status;
                        const statusText = {
                            'pending': '等待中',
                            'processing': '处理中',
                            'completed': '已完成',
                            'failed': '失败'
                        }[task.status] || task.status;
                        
                        const createdTime = new Date(task.created_at).toLocaleString();
                        
                        return `
                            <div class="task-item">
                                <div class="task-header">
                                    <div>
                                        <h4 style="margin: 0 0 5px 0;">${task.task_name}</h4>
                                        <p style="margin: 0; font-size: 13px; color: #666;">
                                            创建时间：${createdTime} | 
                                            片段数：${task.segments_count} | 
                                            大小：${task.total_size_gb}GB
                                        </p>
                                    </div>
                                    <span class="task-status ${statusClass}">${statusText}</span>
                                </div>
                                
                                ${task.status === 'processing' ? `
                                    <div class="progress-bar">
                                        <div class="progress-fill" style="width: ${task.progress}%">
                                            ${task.progress}%
                                        </div>
                                    </div>
                                ` : ''}
                                
                                <p style="margin: 10px 0 5px 0; color: #666; font-size: 14px;">
                                    ${task.message || '等待处理...'}
                                </p>
                                
                                <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                                    <button class="button secondary" onclick="viewTaskDetails('${task.task_id}')" style="font-size: 13px; padding: 5px 10px;">
                                        查看详情和日志
                                    </button>
                                    
                                    ${task.status === 'completed' ? `
                                        <div style="display: flex; gap: 5px; flex-wrap: wrap;">
                                            <a href="/download/audio/audio_${task.task_name}.mp3" class="button primary" style="font-size: 12px; padding: 4px 8px; text-decoration: none;">
                                                🎵 音频
                                            </a>
                                            <a href="/download/danmaku/danmaku_${task.task_name}.txt" class="button primary" style="font-size: 12px; padding: 4px 8px; text-decoration: none;">
                                                💬 弹幕
                                            </a>
                                            <a href="/download/ai_analysis/${task.task_name}_ai_analysis.md" class="button" style="font-size: 12px; padding: 4px 8px; text-decoration: none; background-color: #e74c3c; color: white;">
                                                🤖 AI分析
                                            </a>
                                            <a href="/download/report/${task.task_name}_report.json" class="button secondary" style="font-size: 12px; padding: 4px 8px; text-decoration: none;">
                                                📊 报告
                                            </a>
                                        </div>
                                    ` : ''}
                                </div>
                            </div>
                        `;
                    }).join('');
                    
                } catch (error) {
                    console.error('加载任务列表失败:', error);
                    document.getElementById('tasks-list').innerHTML = '<p>加载失败，请重试</p>';
                }
            }
            
            // 查看任务详情
            async function viewTaskDetails(taskId) {
                try {
                    // 获取任务详情
                    const detailResponse = await fetch(`/api/tasks/${taskId}`);
                    const task = await detailResponse.json();
                    
                    // 获取任务日志
                    const logsResponse = await fetch(`/api/tasks/${taskId}/logs`);
                    const logsData = await logsResponse.json();
                    
                    // 显示模态框
                    document.getElementById('modal-task-name').textContent = task.task_name;
                    
                    const statusText = {
                        'pending': '等待中',
                        'processing': '处理中',
                        'completed': '已完成',
                        'failed': '失败'
                    }[task.status] || task.status;
                    
                    const modalContent = document.getElementById('modal-task-content');
                    modalContent.innerHTML = `
                        <div style="margin-bottom: 20px;">
                            <p><strong>任务ID：</strong>${task.task_id}</p>
                            <p><strong>状态：</strong><span class="task-status ${task.status}">${statusText}</span></p>
                            <p><strong>进度：</strong>${task.progress}%</p>
                            <p><strong>创建时间：</strong>${new Date(task.created_at).toLocaleString()}</p>
                            ${task.updated_at ? `<p><strong>更新时间：</strong>${new Date(task.updated_at).toLocaleString()}</p>` : ''}
                            ${task.error ? `<p style="color: red;"><strong>错误信息：</strong>${task.error}</p>` : ''}
                        </div>
                        
                        <h4>处理日志</h4>
                        <div class="task-logs">
                            ${logsData.logs.length > 0 ? 
                                logsData.logs.join('<br>') : 
                                '暂无日志'
                            }
                        </div>
                    `;
                    
                    document.getElementById('task-modal').style.display = 'block';
                    
                } catch (error) {
                    console.error('获取任务详情失败:', error);
                    alert('获取任务详情失败');
                }
            }
            
            // 关闭任务详情模态框
            function closeTaskModal() {
                document.getElementById('task-modal').style.display = 'none';
            }
            
            // 刷新任务列表
            function refreshTasks() {
                loadTasks();
            }
            
            // 启动自动刷新
            function startTaskAutoRefresh() {
                if (!taskRefreshInterval) {
                    taskRefreshInterval = setInterval(loadTasks, 5000); // 每5秒刷新
                }
            }
            
            // 停止自动刷新
            function stopTaskAutoRefresh() {
                if (taskRefreshInterval) {
                    clearInterval(taskRefreshInterval);
                    taskRefreshInterval = null;
                }
            }
            
            // 加载当前配置信息
            async function loadConfigInfo() {
                await loadCurrentConfig();
            }
            
            // 加载当前配置（新版本）
            async function loadCurrentConfig() {
                try {
                    const response = await fetch('/api/config');
                    const data = await response.json();
                    
                    if (data.success) {
                        const config = data.config;
                        
                        // 更新显示区域
                        document.getElementById('display-room-id').textContent = config.room_id || '-';
                        document.getElementById('display-directory-name').textContent = config.room_directory_name || '-';
                        document.getElementById('display-recording-path').textContent = config.recordings_dir || '-';
                        document.getElementById('display-output-path').textContent = config.output_dir || '-';
                        document.getElementById('display-cooldown').textContent = config.recording_cooldown || '-';
                        
                        document.getElementById('display-gemini-model').textContent = config.gemini_model || '-';
                        document.getElementById('display-openai-model').textContent = config.openai_model || '-';
                        document.getElementById('display-skip-existing').textContent = config.skip_existing_analysis ? '✅ 是' : '❌ 否';
                        document.getElementById('display-batch-analysis').textContent = config.enable_batch_analysis ? '✅ 是' : '❌ 否';
                        document.getElementById('display-cache-enabled').textContent = config.cache_enabled ? '✅ 是' : '❌ 否';
                        
                        const monitor = config.monitor || {};
                        document.getElementById('display-auto-start').textContent = monitor.auto_start ? '✅ 是' : '❌ 否';
                        document.getElementById('display-poll-interval').textContent = monitor.poll_interval || '-';
                        document.getElementById('display-monitor-cooldown').textContent = monitor.cooldown_time || '-';
                        document.getElementById('display-time-buffer').textContent = monitor.time_buffer_minutes || '-';
                    }
                } catch (error) {
                    console.error('加载配置失败:', error);
                    showTempMessage('配置加载失败: ' + error.message, 3000);
                }
            }
            
            // 显示配置编辑器
            async function showConfigEditor() {
                try {
                    const response = await fetch('/api/config');
                    const data = await response.json();
                    
                    if (data.success) {
                        const config = data.config;
                        
                        // 填充编辑表单
                        document.getElementById('edit-room-id').value = config.room_id || '';
                        document.getElementById('edit-directory-name').value = config.room_directory_name || '';
                        document.getElementById('edit-recording-path').value = config.recordings_dir || '';
                        document.getElementById('edit-cooldown').value = config.recording_cooldown || 300;
                        
                        // 添加目录名变化时自动更新录播路径
                        document.getElementById('edit-directory-name').addEventListener('input', function() {
                            const dirName = this.value || document.getElementById('edit-room-id').value;
                            document.getElementById('edit-recording-path').value = `/data/recordings/${dirName}`;
                        });
                        
                        document.getElementById('edit-room-id').addEventListener('input', function() {
                            const dirName = document.getElementById('edit-directory-name').value || this.value;
                            document.getElementById('edit-recording-path').value = `/data/recordings/${dirName}`;
                        });
                        
                        document.getElementById('edit-gemini-model').value = config.gemini_model || '';
                        document.getElementById('edit-openai-model').value = config.openai_model || '';
                        document.getElementById('edit-skip-existing').checked = config.skip_existing_analysis || false;
                        document.getElementById('edit-batch-analysis').checked = config.enable_batch_analysis || false;
                        document.getElementById('edit-cache-enabled').checked = config.cache_enabled || false;
                        document.getElementById('edit-feishu-upload').checked = config.enable_feishu_upload || false;
                        
                        const monitor = config.monitor || {};
                        document.getElementById('edit-auto-start').checked = monitor.auto_start !== false;
                        document.getElementById('edit-poll-interval').value = monitor.poll_interval || 15;
                        document.getElementById('edit-monitor-cooldown').value = monitor.cooldown_time || 300;
                        document.getElementById('edit-time-buffer').value = monitor.time_buffer_minutes || 10;
                        
                        // 切换到编辑模式
                        document.getElementById('config-display').style.display = 'none';
                        document.getElementById('config-editor').style.display = 'block';
                    }
                } catch (error) {
                    console.error('加载配置编辑器失败:', error);
                    showTempMessage('加载配置编辑器失败: ' + error.message, 3000);
                }
            }
            
            // 取消配置编辑
            function cancelConfigEdit() {
                document.getElementById('config-display').style.display = 'block';
                document.getElementById('config-editor').style.display = 'none';
                console.log('已取消配置编辑');
            }
            
            // 保存配置 - 设置表单提交事件监听器
            function setupConfigForm() {
                const configForm = document.getElementById('config-form');
                if (configForm) {
                    configForm.addEventListener('submit', async function(e) {
                        e.preventDefault();
                        await saveConfig();
                    });
                }
            }
            
            async function saveConfig() {
                try {
                    const formData = {
                        room_id: document.getElementById('edit-room-id').value,
                        room_directory_name: document.getElementById('edit-directory-name').value,
                        recording_cooldown: parseInt(document.getElementById('edit-cooldown').value),
                        gemini_model: document.getElementById('edit-gemini-model').value,
                        openai_model: document.getElementById('edit-openai-model').value,
                        skip_existing_analysis: document.getElementById('edit-skip-existing').checked,
                        enable_batch_analysis: document.getElementById('edit-batch-analysis').checked,
                        cache_enabled: document.getElementById('edit-cache-enabled').checked,
                        enable_feishu_upload: document.getElementById('edit-feishu-upload').checked,
                        monitor: {
                            auto_start: document.getElementById('edit-auto-start').checked,
                            poll_interval: parseInt(document.getElementById('edit-poll-interval').value),
                            cooldown_time: parseInt(document.getElementById('edit-monitor-cooldown').value),
                            time_buffer_minutes: parseInt(document.getElementById('edit-time-buffer').value)
                        }
                    };
                    
                    const response = await fetch('/api/config', {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json'
                        },
                        body: JSON.stringify(formData)
                    });
                    
                    const result = await response.json();
                    
                    if (result.success) {
                        showTempMessage('配置保存成功！', 3000);
                        cancelConfigEdit();
                        await loadCurrentConfig();
                        
                        // 询问是否重启服务
                        if (confirm('配置已保存。是否立即重启服务以应用新配置？\\n\\n注意：重启服务会中断当前的监控和处理任务。')) {
                            await reloadService();
                        }
                    } else {
                        throw new Error(result.message || '保存失败');
                    }
                } catch (error) {
                    console.error('保存配置失败:', error);
                    showTempMessage('保存配置失败: ' + error.message, 5000);
                }
            }
            
            // 重启服务
            async function reloadService() {
                if (!confirm('确定要重启服务吗？\\n\\n这将：\\n• 停止当前的监控任务\\n• 重新加载配置文件\\n• 重新启动直播监控服务\\n\\n进行中的处理任务不会受影响。')) {
                    return;
                }
                
                try {
                    showTempMessage('正在重启服务...', 2000);
                    
                    const response = await fetch('/api/config/reload', {
                        method: 'POST'
                    });
                    
                    const result = await response.json();
                    
                    if (result.success) {
                        showTempMessage('服务重启成功！新配置已生效。', 3000);
                        await loadCurrentConfig();
                        await refreshStatus(); // 刷新页面状态
                    } else {
                        throw new Error(result.message || '重启失败');
                    }
                } catch (error) {
                    console.error('重启服务失败:', error);
                    showTempMessage('重启服务失败: ' + error.message, 5000);
                }
            }

            
            // 查看缓存统计
            async function loadCacheStats() {
                try {
                    const response = await fetch('/api/config/cache-stats');
                    const data = await response.json();
                    
                    if (data.enabled && data.stats) {
                        const stats = data.stats;
                        alert(`缓存统计信息:\n\n` +
                              `条目数量: ${stats.total_entries}\n` +
                              `总大小: ${stats.total_size_mb}MB\n` +
                              `缓存文件: ${stats.cache_file_path}\n` +
                              `最早条目: ${stats.oldest_entry || '无'}\n` +
                              `最新条目: ${stats.newest_entry || '无'}`);
                    } else {
                        alert(data.message || '缓存功能未启用');
                    }
                } catch (error) {
                    console.error('获取缓存统计失败:', error);
                    alert('获取缓存统计失败');
                }
            }
            
            // 清理过期缓存
            async function cleanupCache() {
                if (!confirm('确定要清理超过24小时的缓存吗？')) return;
                
                try {
                    const response = await fetch('/api/config/cache-cleanup', {
                        method: 'POST'
                    });
                    
                    if (response.ok) {
                        const result = await response.json();
                        alert(`${result.message}\n\n更新后统计:\n` +
                              `条目数量: ${result.stats.total_entries}\n` +
                              `总大小: ${result.stats.total_size_mb}MB`);
                    } else {
                        const error = await response.json();
                        alert('清理缓存失败: ' + error.detail);
                    }
                } catch (error) {
                    console.error('清理缓存失败:', error);
                    alert('网络错误，请重试');
                }
            }
            
            // 显示临时消息
            function showTempMessage(message, duration = 3000) {
                // 创建临时消息元素
                const msgEl = document.createElement('div');
                msgEl.textContent = message;
                msgEl.style.cssText = `
                    position: fixed; top: 20px; right: 20px; z-index: 9999;
                    background: #28a745; color: white; padding: 10px 15px;
                    border-radius: 5px; font-size: 14px; box-shadow: 0 2px 10px rgba(0,0,0,0.1);
                `;
                
                document.body.appendChild(msgEl);
                
                // 自动移除
                setTimeout(() => {
                    if (msgEl.parentNode) {
                        msgEl.parentNode.removeChild(msgEl);
                    }
                }, duration);
            }
            
            // 初始化 - 简化版本，逐步加载
            window.onload = function() {
                console.log('页面开始初始化...');
                
                // 先尝试基本的状态刷新
                setTimeout(() => {
                    try {
                        console.log('开始执行refreshStatus...');
                refreshStatus();
                    } catch (error) {
                        console.error('refreshStatus失败:', error);
                    }
                }, 100);
                
                // 延迟加载其他功能
                setTimeout(() => {
                    try {
                        console.log('开始加载录播列表...');
                loadRecordings(1);
                    } catch (error) {
                        console.error('loadRecordings失败:', error);
                    }
                }, 500);
                
                setTimeout(() => {
                    try {
                        console.log('开始加载自动处理状态...');
                        loadAutoProcessStatus();
                    } catch (error) {
                        console.error('loadAutoProcessStatus失败:', error);
                    }
                }, 1000);
                
                // 定时刷新
                setTimeout(() => {
                    setInterval(refreshStatus, 30000); // 每30秒刷新一次
                    console.log('定时器已设置');
                }, 2000);
                
                console.log('页面初始化函数执行完成');
            };
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)


def login_html():
    """登录页面HTML"""
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <title>登录 - 直播处理服务</title>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
            body {
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
                margin: 0;
                padding: 0;
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                height: 100vh;
                display: flex;
                justify-content: center;
                align-items: center;
            }
            .login-container {
                background: white;
                padding: 2rem;
                border-radius: 10px;
                box-shadow: 0 10px 30px rgba(0,0,0,0.2);
                width: 100%;
                max-width: 400px;
            }
            .logo {
                text-align: center;
                margin-bottom: 2rem;
            }
            .logo h1 {
                color: #333;
                font-size: 1.8rem;
                margin: 0;
            }
            .form-group {
                margin-bottom: 1.5rem;
            }
            label {
                display: block;
                margin-bottom: 0.5rem;
                color: #555;
                font-weight: 500;
            }
            input[type="text"], input[type="password"] {
                width: 100%;
                padding: 0.8rem;
                border: 2px solid #e1e5e9;
                border-radius: 5px;
                font-size: 1rem;
                transition: border-color 0.3s;
                box-sizing: border-box;
            }
            input[type="text"]:focus, input[type="password"]:focus {
                outline: none;
                border-color: #667eea;
            }
            .login-btn {
                width: 100%;
                padding: 0.8rem;
                background: #667eea;
                color: white;
                border: none;
                border-radius: 5px;
                font-size: 1rem;
                cursor: pointer;
                transition: background 0.3s;
            }
            .login-btn:hover {
                background: #5a6fd8;
            }
            .error {
                color: #e74c3c;
                text-align: center;
                margin-top: 1rem;
                display: none;
            }

        </style>
    </head>
    <body>
        <div class="login-container">
            <div class="logo">
                <h1>🎬 直播处理服务</h1>
            </div>
            

            
            <form id="loginForm">
                <div class="form-group">
                    <label for="username">用户名</label>
                    <input type="text" id="username" name="username" required>
                </div>
                
                <div class="form-group">
                    <label for="password">密码</label>
                    <input type="password" id="password" name="password" required>
                </div>
                
                <button type="submit" class="login-btn">登录</button>
                
                <div id="error" class="error"></div>
            </form>
        </div>
        
        <script>
            document.getElementById('loginForm').addEventListener('submit', async (e) => {
                e.preventDefault();
                
                const username = document.getElementById('username').value;
                const password = document.getElementById('password').value;
                const errorDiv = document.getElementById('error');
                
                try {
                    const response = await fetch('/api/auth/login', {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                        },
                        body: JSON.stringify({ username, password })
                    });
                    
                    if (response.ok) {
                        // 登录成功，重新加载页面
                        window.location.reload();
                    } else {
                        const data = await response.json();
                        errorDiv.textContent = data.detail || '登录失败';
                        errorDiv.style.display = 'block';
                    }
                } catch (error) {
                    errorDiv.textContent = '网络错误，请重试';
                    errorDiv.style.display = 'block';
                }
            });
        </script>
    </body>
    </html>
    """ 