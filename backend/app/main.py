from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.repo.db import connect


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    connect().close()  # build or check the database before serving, so a bad DB fails at startup
    yield


app = FastAPI(title="FinTrack", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)


@app.get("/api/health")
def health():
    return {"status": "ok"}
