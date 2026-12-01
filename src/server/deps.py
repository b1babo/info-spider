"""依赖注入：从 app.state 取进程级单例"""
from fastapi import Request

from src.sessions.manager import SessionManager
from src.profiles.manager import ProfileManager
from src.storage import Storage
from src.models import AppConfig


def get_config(request: Request) -> AppConfig:
    return request.app.state.config


def get_storage(request: Request) -> Storage:
    return request.app.state.storage


def get_sessions(request: Request) -> SessionManager:
    return request.app.state.sessions


def get_profiles(request: Request) -> ProfileManager:
    return request.app.state.profiles
