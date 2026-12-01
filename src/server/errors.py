"""AppError 族 → HTTP 状态码映射（api-design.md 的错误语义）"""
import logging
from typing import Optional

from fastapi import Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class AppError(Exception):
    status_code = 500
    detail = "internal error"

    def __init__(self, detail: Optional[str] = None):
        if detail:
            self.detail = detail
        super().__init__(self.detail)


class ActorNotFound(AppError):      status_code = 404
class ActionNotFound(AppError):     status_code = 404
class SessionNotFound(AppError):    status_code = 404
class ResourceNotFound(AppError):   status_code = 404
class ProfileNotFound(AppError):    status_code = 404
class SessionClosed(AppError):      status_code = 410
class ModeMismatch(AppError):       status_code = 400
class BadRequest(AppError):         status_code = 400
class SessionInitFailed(AppError):  status_code = 400
class UpstreamUnavailable(AppError): status_code = 503


class ProfileBusy(AppError):
    status_code = 409


def install_error_handlers(app):
    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception):
        import traceback
        logger.error(f"Unhandled error on {request.method} {request.url.path}: "
                     f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}")
        return JSONResponse(
            status_code=500,
            content={"detail": f"{type(exc).__name__}: {exc}"},
        )
