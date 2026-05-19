"""Flight data S3 ingest service.

FastAPI app that exposes the S4 router (ADS-B Exchange downloads to AWS S3).
Built on the BTS Big Data Infrastructure scaffold by Miquel Farre. The S4
implementation in this repo is mine.
"""
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

import uvicorn
from fastapi import FastAPI
from starlette import status
from starlette.responses import JSONResponse

import bdi_api
from bdi_api.s4.exercise import s4

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator:
    logger.setLevel(logging.INFO)
    logger.info(
        "Application started. Docs at http://localhost:8080/docs/"
    )
    yield
    logger.warning("Application shutdown")


description = """
# Flight data S3 ingest

A focused FastAPI service that downloads ADS-B Exchange historical flight
data into AWS S3, and prepares it for downstream analysis.

Endpoints are documented under `/api/s4/`.
"""

app = FastAPI(
    title="flight-data-s3-ingest",
    version=bdi_api.__version__,
    description=description,
    lifespan=lifespan,
)

app.include_router(s4)


@app.get("/health", status_code=200)
async def get_health() -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content="ok",
    )


@app.get("/version", status_code=200)
async def get_version() -> dict:
    return {"version": bdi_api.__version__}


def main() -> None:
    uvicorn.run(
        app, host="0.0.0.0", port=8080, proxy_headers=True, access_log=False
    )


if __name__ == "__main__":
    main()
