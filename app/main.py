from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import router
from app.errors import AppError
from app.mcp_server import mcp, mcp_app

STATUS = {"NOT_FOUND": 404, "LOGIN_FAILED": 401}
STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Mounting the MCP app skips its own lifespan, so its session manager is started here.
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
app.include_router(router)


@app.exception_handler(AppError)
def app_error(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(exc.as_dict(), status_code=STATUS.get(exc.code, 409))


@app.api_route("/healthz", methods=["GET", "HEAD"])
def healthz() -> dict[str, str]:
    # Never touch the database here: uptime pingers call this (with HEAD) every few minutes,
    # and waking Neon each time would use up its free compute hours.
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
# Last, so the routes above win. The MCP app serves /mcp itself, so it mounts at the root.
app.mount("/", mcp_app)
