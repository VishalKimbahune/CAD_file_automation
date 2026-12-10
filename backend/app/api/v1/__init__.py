"""API v1 router aggregation."""

from fastapi import APIRouter

from .dense import router as dense_router
from .features import router as features_router
from .meshes import router as meshes_router
from .pointclouds import router as pointclouds_router
from .projects import router as projects_router
from .reconstructions import router as reconstructions_router
from .system import router as system_router
from .uploads import router as uploads_router

v1_router = APIRouter()
v1_router.include_router(system_router)
v1_router.include_router(projects_router)
v1_router.include_router(uploads_router)
v1_router.include_router(reconstructions_router)
v1_router.include_router(dense_router)
v1_router.include_router(pointclouds_router)
v1_router.include_router(meshes_router)
v1_router.include_router(features_router)
