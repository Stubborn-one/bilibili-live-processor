#!/bin/bash
# 停止服务脚本

# 颜色定义
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

print_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

# 停止Docker服务
if command -v docker &> /dev/null && docker ps | grep -q live_processing_local; then
    print_info "停止Docker服务..."
    cd "$(dirname "$0")/../docker"
    docker-compose stop
    print_info "Docker服务已停止"
    
# 停止systemd服务
elif systemctl is-active --quiet live-processing; then
    print_info "停止systemd服务..."
    sudo systemctl stop live-processing
    print_info "systemd服务已停止"
    
# 停止进程
elif pgrep -f "uvicorn.*src.api.app" > /dev/null; then
    print_info "停止uvicorn进程..."
    pkill -f "uvicorn.*src.api.app"
    print_info "进程已停止"
else
    print_warn "服务未运行"
fi 