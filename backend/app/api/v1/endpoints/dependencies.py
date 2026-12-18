"""FastAPI dependencies: access services stored on ``app.state``."""

from fastapi import Request

from app.services.assistant_service import AssistantService
from app.services.health_service import HealthService
from app.services.scan_service import ScanService


def get_assistant_service(request: Request) -> AssistantService:
    return request.app.state.assistant_service


def get_health_service(request: Request) -> HealthService:
    return request.app.state.health_service


def get_scan_service(request: Request) -> ScanService:
    return request.app.state.scan_service
