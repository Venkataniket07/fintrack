from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import accounts, categories
from app.categorize import active_categories
from app.repo.db import connect


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    connect().close()  # build or check the database before serving, so a bad DB fails at startup
    active_categories()  # and a bad categories.yaml
    yield


app = FastAPI(title="FinTrack", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
app.include_router(accounts.router)
app.include_router(categories.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
