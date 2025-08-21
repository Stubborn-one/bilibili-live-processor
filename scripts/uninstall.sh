#!/bin/bash
# 一键卸载脚本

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

print_warn "即将卸载 live_processing_local 服务"
echo "此操作将："
echo "  - 停止并删除Docker容器（如果使用Docker）"
echo "  - 停止并删除systemd服务（如果使用systemd）"
echo "  - 保留Docker镜像、虚拟环境和源代码配置"
echo "  - 可选择是否删除数据文件（默认保留）"
echo
read -p "确定要继续吗？(y/N) " -n 1 -r
echo
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    print_info "取消卸载"
    exit 0
fi

# 1. 停止并删除Docker服务
if command -v docker &> /dev/null && docker ps -a | grep -q live_processing_local; then
    print_info "停止并删除Docker容器..."
    cd docker
    docker-compose down
    
    # 保留Docker镜像以便重新安装
    print_info "保留Docker镜像以便重新安装"
    cd ..
fi

# 2. 停止并删除systemd服务
if systemctl list-unit-files | grep -q live-processing.service; then
    print_info "停止并删除systemd服务..."
    sudo systemctl stop live-processing
    sudo systemctl disable live-processing
    sudo rm -f /etc/systemd/system/live-processing.service
    sudo systemctl daemon-reload
fi

# 3. 保留开发环境文件
print_info "保留Python虚拟环境和开发配置文件"

# 4. 询问是否删除数据
echo
print_warn "是否删除数据文件？"
echo "数据目录: /data/volumes/live_processing/"
read -p "删除数据？(y/N) " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    print_info "删除数据目录..."
    sudo rm -rf /data/volumes/live_processing/
else
    print_info "保留数据文件"
fi

# 5. 保留源代码配置文件
print_info "保留源代码目录中的配置文件"

# 6. 保留Python缓存以加速重新安装
print_info "保留Python缓存以加速重新安装"

echo
print_info "========== 卸载完成 =========="
print_info "服务已停止并删除"
print_info "如需重新安装，运行: ./scripts/install.sh"
echo
print_info "==============================" 