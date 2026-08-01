from __future__ import annotations

import logging
import re
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes import router
from app.config import get_settings
from app.db.session import init_db
from app.services.privacy import redact_text

logger = logging.getLogger("forget_me_flow")
logging.basicConfig(level=logging.INFO)

_SUBJECT_RE = re.compile(r"CUST-\d+", re.IGNORECASE)


def _deep_redact(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, dict):
        return {k: _deep_redact(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_deep_redact(v) for v in obj]
    return obj


def create_app() -> FastAPI:
    settings = get_settings()
    init_db()

    app = FastAPI(
        title="Forget-Me Flow",
        description=(
            "Technical remediation planner: compile DataHub-grounded deletion/anonymization "
            "plans with approval-gated sandbox execution. Not a compliance certification tool."
        ),
        version="0.1.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        detail = _deep_redact(exc.errors())
        logger.warning("validation_error path=%s", request.url.path)
        return JSONResponse(status_code=422, content={"detail": detail})

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        detail = redact_text(str(exc.detail)) if exc.detail else "error"
        logger.warning("http_error path=%s status=%s", request.url.path, exc.status_code)
        return JSONResponse(status_code=exc.status_code, content={"detail": detail})

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("unhandled_error path=%s", request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    return app


app = create_app()
