"""
认证模块
"""
import hashlib
import secrets
from typing import Optional
from fastapi import HTTPException, Request, status
from fastapi.responses import RedirectResponse

# 默认用户信息
DEFAULT_USERNAME = "admin"
DEFAULT_PASSWORD = "recorder123456"

# Session存储（简单内存存储）
active_sessions = {}

def hash_password(password: str) -> str:
    """密码哈希"""
    return hashlib.sha256(password.encode()).hexdigest()

def verify_password(password: str, hashed: str) -> bool:
    """验证密码"""
    return hash_password(password) == hashed

def create_session(username: str) -> str:
    """创建会话"""
    session_id = secrets.token_urlsafe(32)
    active_sessions[session_id] = username
    return session_id

def get_current_user(request: Request) -> Optional[str]:
    """获取当前用户"""
    session_id = request.cookies.get("session_id")
    if session_id and session_id in active_sessions:
        return active_sessions[session_id]
    return None

def require_auth(request: Request) -> str:
    """需要认证的依赖"""
    user = get_current_user(request)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="需要登录"
        )
    return user

def logout_session(session_id: str):
    """登出会话"""
    if session_id in active_sessions:
        del active_sessions[session_id]

def authenticate_user(username: str, password: str) -> bool:
    """验证用户"""
    if username == DEFAULT_USERNAME:
        return verify_password(password, hash_password(DEFAULT_PASSWORD))
    return False 