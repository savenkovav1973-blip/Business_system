import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from app.settings import get_settings
from app.service import build_result
from app.sources import SourceAPIError

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_settings()
    yield


app = FastAPI(title="CRM and ERP Client Merger", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/result")
def result() -> dict[str, object]:
    try:
        return build_result(get_settings())
    except SourceAPIError as exc:
        logger.exception("Failed to retrieve or parse source data")
        raise HTTPException(status_code=502, detail="Source API request failed") from exc
