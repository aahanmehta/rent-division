"""Rent Division: envy-free rent splitting for roommates. Run with

    uvicorn app.main:app
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.db import init_db
from app.routes import admin, bids, houses, pages, results
from app.templating import STATIC_DIR, render


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Rent Division", lifespan=lifespan, docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

for module in (pages, houses, admin, bids, results):
    app.include_router(module.router)


@app.exception_handler(StarletteHTTPException)
async def html_http_error(request: Request, exc: StarletteHTTPException):
    return render(request, "error.html", status_code=exc.status_code,
                  status=exc.status_code, detail=exc.detail)
