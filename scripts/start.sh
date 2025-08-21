#!/bin/bash
# 快速启动脚本

# 切换到项目根目录
cd "$(dirname "$0")/.."

# 检查config.local.yaml是否存在
if [ ! -f "configs/config.local.yaml" ]; then
    echo "警告: configs/config.local.yaml 不存在"
    echo "请复制 configs/config.local.yaml.example 并填写必要的配置"
    echo "cp configs/config.local.yaml.example configs/config.local.yaml"
    exit 1
fi

# 检查是否使用Docker
if command -v docker &> /dev/null && command -v docker-compose &> /dev/null; then
    echo "使用 Docker Compose 启动服务..."
    cd docker
    docker-compose up -d
    echo "服务已启动，访问 http://localhost:8080"
else
    echo "Docker 未安装，使用本地Python启动..."
    
    # 检查Python环境
    if ! command -v python3 &> /dev/null; then
        echo "错误: Python3 未安装"
        exit 1
    fi
    
    # 创建虚拟环境（如果不存在）
    if [ ! -d "venv" ]; then
        echo "创建虚拟环境..."
        python3 -m venv venv
    fi
    
    # 激活虚拟环境
    source venv/bin/activate
    
    # 安装依赖
    echo "安装依赖..."
    pip install -r requirements.txt
    
    # 启动服务
    echo "启动服务..."
    python -m uvicorn src.api.app:app --host 0.0.0.0 --port 8080
fi 