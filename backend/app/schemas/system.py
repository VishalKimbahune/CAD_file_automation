"""Pydantic schemas for root, health, and system information endpoints."""

from pydantic import BaseModel, Field


class RootInfoResponse(BaseModel):
    """Basic API metadata returned by the root endpoint."""

    name: str = Field(..., description="Application name")
    version: str = Field(..., description="Application semantic version")
    description: str = Field(..., description="Short API description")
    docs_url: str = Field(..., description="Swagger UI documentation path")
    health_url: str = Field(..., description="Health check endpoint path")


class HealthResponse(BaseModel):
    """Application health check payload."""

    status: str = Field(..., description="Service health state")
    version: str = Field(..., description="Application semantic version")
    environment: str = Field(..., description="Configured runtime environment")


class SystemInfoResponse(BaseModel):
    """Safe runtime and application metadata without sensitive environment data."""

    application: str = Field(..., description="Application name")
    version: str = Field(..., description="Application semantic version")
    environment: str = Field(..., description="Configured runtime environment")
    python_version: str = Field(..., description="Python interpreter version")
    platform: str = Field(..., description="Host operating system and architecture")
