# 直播处理服务 (live_processing_local)

自动监控直播状态并处理录播文件的服务系统。支持自动监控模式和手动处理模式。

> **录播工具**：本项目配合 [BililiveRecorder](https://github.com/BililiveRecorder/BililiveRecorder) 使用。BililiveRecorder 负责直播录制，本项目负责录播文件的后处理分析。

## 功能特点

- 🔴 **自动监控**：实时监控直播间状态，检测开播/关播事件
- 📁 **智能分组**：自动识别同一场直播的多个分段文件
- 📊 **弹幕解析**：支持新版 bililive-recorder XML 格式弹幕
- 🎵 **音频处理**：自动提取并合并多段音频文件
- 🤖 **AI分析**：支持 Gemini 多配置批量分析 + OpenAI 结果聚合
- 📄 **飞书集成**：自动上传分析报告到飞书文档
- 🧠 **智能缓存**：文件上传缓存和分析结果复用
- 🌐 **Web UI**：友好的管理界面，支持手动触发处理
- 🐳 **容器化**：完整的 Docker 支持，便于部署

## 快速开始

### 1. 一键安装

```bash
# 运行安装脚本
./scripts/install.sh
```

如果 `config.local.yaml.filled` 存在，会自动使用预配置的API密钥。

### 2. 访问 Web UI

安装完成后访问 http://localhost:8080

## 配置说明

项目使用分层配置：

- **config.yaml** - 基础配置（定义默认值，可提交Git）
- **config.local.yaml** - 本地配置（覆盖默认值 + API密钥，不提交Git）

### 必需的配置

在 `config.local.yaml` 中配置：

```yaml
# API密钥配置
api_keys:
  # Gemini配置
  gemini_api_key: "your-gemini-key"
  
  # OpenAI配置（用于结果聚合）
  openai_api_key: "your-openai-key"
  openai_base_url: "https://openrouter.ai/api/v1"  # 或其他端点
  
  # 飞书配置（可选）
  feishu_app_id: "your-app-id"
  feishu_app_secret: "your-app-secret"
  feishu_space_id: "your-space-id"
  feishu_parent_node: "your-parent-node"

# 代理配置（如需要）
proxy:
  http_proxy: "http://your-proxy:port"
  https_proxy: "http://your-proxy:port"
  no_proxy: "localhost,127.0.0.1"

# 房间配置
room:
  room_id: 123456
  directory_name: "123456-房间名称"  # 实际的录播目录名

# 录播文件配置
recording:
  source_dir: "/data/recordings"

# 分析配置
analysis:
  gemini:
    model: "gemini-2.5-pro-preview-06-05"
  openai:
    model: "openai/gpt-4.1"
```

### 数据目录

**Docker模式**（推荐）：
- 录播源：`/mnt/hdd/record/bililive-recorder` → 容器 `/data/recordings`
- 输出：容器 `/data/output` → `/data/volumes/live_processing/output`
- 日志：容器 `/data/logs` → `/data/volumes/live_processing/logs`

**本地模式**：使用项目下的 `data/` 目录

## 处理流程

系统支持完整的音频分析和报告生成流程：

1. **音频提取**：从多个录播视频中提取并合并音频
2. **弹幕处理**：解析XML弹幕文件，过滤和清理内容
3. **AI分析**：
   - 使用 Gemini 进行多配置批量分析（保守/常规/放飞）
   - 每种配置生成独立的分析结果
4. **结果聚合**：使用 OpenAI 将多个分析结果聚合成统一报告
5. **飞书上传**：自动将最终报告上传到飞书文档

## API 接口

### 服务状态

```
GET /api/status
GET /api/health
```

### 监控控制

```
POST /api/monitor/start  # 启动监控
POST /api/monitor/stop   # 停止监控
GET /api/monitor/status  # 监控状态
```

### 录播管理

```
GET /api/recordings                    # 列出最近录播
GET /api/recordings/segments          # 列出所有片段
GET /api/recordings/scan              # 扫描指定日期范围
POST /api/recordings/process          # 手动触发处理
POST /api/recordings/process/segments # 处理选中片段
```

### 任务管理

```
GET /api/tasks              # 获取任务列表
GET /api/tasks/{task_id}    # 获取任务详情
DELETE /api/tasks/{task_id} # 删除任务
```

## 文件结构

```
live_processing_local/
├── src/
│   ├── api/                    # Web API 和前端界面
│   │   ├── app.py             # 主应用和前端页面
│   │   └── routes.py          # API路由定义
│   ├── services/              # 核心服务模块
│   │   ├── monitor.py         # 直播状态监控
│   │   ├── recording_manager.py   # 录播文件管理
│   │   ├── audio_processor.py     # 音频处理服务
│   │   ├── danmaku_processor.py   # 弹幕处理服务
│   │   ├── ai_analyzer.py         # AI分析服务 (Gemini)
│   │   ├── result_refiner.py      # 结果聚合服务 (OpenAI)
│   │   ├── feishu_service.py      # 飞书文档服务
│   │   ├── processing_service.py  # 完整处理流程
│   │   ├── cache_manager.py       # 缓存管理
│   │   └── task_manager.py        # 任务管理
│   ├── parsers/               # 文件解析器
│   │   └── xml_parser.py      # XML弹幕解析
│   └── utils/                 # 工具模块
│       ├── config.py          # 配置管理
│       └── md_heading_parser.py   # Markdown解析
├── configs/                   # 配置文件
│   ├── config.yaml           # 基础配置
│   ├── config.local.yaml.example # 本地配置模板
│   └── prompts/              # AI分析提示词
├── docker/                    # Docker部署相关
│   ├── docker-compose.yml    # 容器编排
│   └── Dockerfile           # 镜像构建
├── scripts/                   # 管理脚本
│   ├── install.sh            # 一键安装和配置
│   ├── start.sh              # 启动服务
│   ├── stop.sh               # 停止服务
│   └── uninstall.sh          # 一键卸载和清理
└── requirements.txt          # Python依赖
```

## 使用说明

### 自动监控模式

1. 启动服务后，监控默认开启
2. 检测到关播后自动等待文件稳定
3. 自动处理最新的录播文件

### 手动处理模式

1. 在 Web UI 中选择"手动处理"标签
2. 选择日期范围扫描录播文件
3. 点击"处理"按钮触发处理

### 录播文件要求

支持 bililive-recorder 生成的文件格式：

- 视频：`录制-房间号-日期-时间-编号-标题.flv`
- 弹幕：`录制-房间号-日期-时间-编号-标题.xml`

## 开发指南

### 脚本使用

系统提供4个核心管理脚本，简化部署和维护：

```bash
# 一键安装和配置
./scripts/install.sh

# 启动服务
./scripts/start.sh

# 停止服务  
./scripts/stop.sh

# 一键卸载和清理
./scripts/uninstall.sh
```

### 本地开发

```bash
# 安装依赖
pip install -r requirements.txt

# 启动服务
python -m uvicorn src.api.app:app --reload
```

### 扩展功能

1. **添加新的解析器**：在 `src/parsers/` 下创建新的解析器类
2. **添加处理步骤**：扩展 `src/services/processor.py`
3. **自定义 API**：在 `src/api/routes.py` 添加新路由

## 注意事项

1. 确保录播文件目录有正确的读权限
2. 输出目录需要有写权限
3. 首次运行时会自动创建必要的目录结构
4. API 密钥等敏感信息请妥善保管

## License

MIT 