"""API v1 router assembly."""

from fastapi import APIRouter

from app.api.v1.endpoints import assistant, health, scans

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(assistant.router)
api_router.include_router(scans.router)
