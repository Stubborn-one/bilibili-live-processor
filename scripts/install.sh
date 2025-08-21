#!/bin/bash
# 一键安装脚本

set -e  # 遇到错误立即退出

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# 打印函数
print_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# 切换到项目根目录
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_ROOT"

print_info "开始安装 live_processing_local 服务..."

# 1. 检查并创建本地配置文件
if [ ! -f "configs/config.local.yaml" ]; then
    print_info "创建本地配置文件..."
    
    # 如果有filled版本，直接使用
    if [ -f "configs/config.local.yaml.filled" ]; then
        print_info "使用预填充的配置文件..."
        cp configs/config.local.yaml.filled configs/config.local.yaml
    else
        cp configs/config.local.yaml.example configs/config.local.yaml
        print_warn "请编辑 configs/config.local.yaml 填入API密钥"
    fi
else
    print_info "config.local.yaml 已存在"
fi

# 3. 创建Docker环境变量文件（从config.local.yaml生成）
if [ -f "configs/config.local.yaml" ]; then
    print_info "生成Docker环境变量文件..."
    
    # 使用Python从YAML生成.env
    python3 << 'EOF'
import yaml
import os

# 读取配置
with open('configs/config.local.yaml', 'r') as f:
    config = yaml.safe_load(f) or {}

# 生成.env内容
env_lines = []
env_lines.append("# 自动生成的环境变量文件")
env_lines.append("# 由 install.sh 从 config.local.yaml 生成")
env_lines.append("")

# API密钥
api_keys = config.get('api_keys', {})
if api_keys.get('gemini_api_key'):
    env_lines.append(f"GEMINI_API_KEY={api_keys['gemini_api_key']}")
if api_keys.get('openai_api_key'):
    env_lines.append(f"OPENAI_API_KEY={api_keys['openai_api_key']}")
if api_keys.get('openai_base_url'):
    env_lines.append(f"OPENAI_BASE_URL={api_keys['openai_base_url']}")
if api_keys.get('feishu_app_id'):
    env_lines.append(f"FEISHU_APP_ID={api_keys['feishu_app_id']}")
if api_keys.get('feishu_app_secret'):
    env_lines.append(f"FEISHU_APP_SECRET={api_keys['feishu_app_secret']}")
if api_keys.get('feishu_space_id'):
    env_lines.append(f"FEISHU_SPACE_ID={api_keys['feishu_space_id']}")
if api_keys.get('feishu_parent_node'):
    env_lines.append(f"FEISHU_PARENT_NODE={api_keys['feishu_parent_node']}")

# 代理配置
proxy = config.get('proxy', {})
if proxy.get('http_proxy'):
    env_lines.append(f"HTTP_PROXY={proxy['http_proxy']}")
    env_lines.append(f"HTTPS_PROXY={proxy['http_proxy']}")

# 其他配置
env_lines.append("")
env_lines.append("# 服务配置")
env_lines.append("PORT=8080")
env_lines.append("DEBUG=false")
env_lines.append("TZ=Asia/Shanghai")

# 写入文件
os.makedirs('docker', exist_ok=True)
with open('docker/.env', 'w') as f:
    f.write('\n'.join(env_lines))

print("Docker环境变量文件已生成")
EOF
fi

# 4. 创建必要的目录
print_info "创建数据目录..."
sudo mkdir -p /data/volumes/live_processing/{output,logs,configs}
sudo chmod 755 /data/volumes/live_processing/{output,logs,configs}

# 如果配置目录为空，复制默认配置文件
if [ ! -f "/data/volumes/live_processing/configs/config.yaml" ]; then
    print_info "初始化配置文件到数据卷..."
    sudo cp configs/config.yaml /data/volumes/live_processing/configs/
    sudo chmod 644 /data/volumes/live_processing/configs/config.yaml
fi

# 如果本地配置存在，也复制到数据卷
if [ -f "configs/config.local.yaml" ]; then
    print_info "复制本地配置到数据卷..."
    sudo cp configs/config.local.yaml /data/volumes/live_processing/configs/
    sudo chmod 644 /data/volumes/live_processing/configs/config.local.yaml
fi

# 5. 检查Docker安装
if command -v docker &> /dev/null && command -v docker-compose &> /dev/null; then
    print_info "检测到Docker，使用Docker方式安装..."
    
    # 构建镜像
    print_info "构建Docker镜像..."
    cd docker
    docker-compose build
    
    # 创建并启动容器
    print_info "启动服务..."
    docker-compose up -d
    
    # 等待服务启动
    print_info "等待服务启动..."
    sleep 5
    
    # 检查服务状态
    if curl -f http://localhost:8080/api/health > /dev/null 2>&1; then
        print_info "服务启动成功！"
        print_info "访问地址: http://localhost:8080"
        print_info "查看日志: docker logs -f live_processing_local"
    else
        print_error "服务启动失败，请检查日志"
        docker logs live_processing_local
        exit 1
    fi
else
    print_info "未检测到Docker，使用Python虚拟环境安装..."
    
    # 检查Python版本
    if ! python3 --version | grep -E "3\.(9|10|11)" > /dev/null; then
        print_error "需要Python 3.9+，当前版本: $(python3 --version)"
        exit 1
    fi
    
    # 创建虚拟环境
    print_info "创建Python虚拟环境..."
    python3 -m venv venv
    source venv/bin/activate
    
    # 升级pip
    pip install --upgrade pip
    
    # 安装依赖
    print_info "安装Python依赖..."
    pip install -r requirements.txt
    
    # 创建systemd服务（可选）
    print_info "创建systemd服务..."
    sudo tee /etc/systemd/system/live-processing.service > /dev/null << EOF
[Unit]
Description=Live Processing Local Service
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$PROJECT_ROOT
Environment="PATH=$PROJECT_ROOT/venv/bin:/usr/local/bin:/usr/bin:/bin"
ExecStart=$PROJECT_ROOT/venv/bin/python -m uvicorn src.api.app:app --host 0.0.0.0 --port 8080
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
    
    sudo systemctl daemon-reload
    sudo systemctl enable live-processing
    sudo systemctl start live-processing
    
    print_info "服务已安装并启动"
    print_info "查看状态: sudo systemctl status live-processing"
    print_info "查看日志: sudo journalctl -u live-processing -f"
fi

# 6. 显示安装信息
echo
print_info "========== 安装完成 =========="
print_info "Web UI: http://localhost:8080"
print_info "API文档: http://localhost:8080/docs"
echo
print_info "快速命令:"
print_info "  启动服务: ./scripts/start.sh"
print_info "  停止服务: ./scripts/stop.sh"  
print_info "  查看日志: ./scripts/logs.sh"
print_info "  卸载服务: ./scripts/uninstall.sh"
echo
print_warn "重要提示："
print_warn "  请确保已在 configs/config.local.yaml 中配置API密钥"
echo
print_info "==============================" 