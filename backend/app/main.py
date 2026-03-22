from fastapi import FastAPI, Request, Header
from fastapi.middleware.cors import CORSMiddleware
import time
import logging
from dotenv import load_dotenv

from .schemas import AnalyzeRequest, AnalyzeResponse
from .security import rate_limit, require_api_key
from .hf_client import infer
from .config import _config_snapshot
from .news import suggest_news_links

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("fake-news-gateway")

app = FastAPI(title="Fake News Gateway API", version="0.1.0")
load_dotenv()
try:
    logger.info("[CFG] %s", _config_snapshot())
except Exception:
    logger.info("[CFG] <unavailable>")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten later
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def root():
    return {"message": "API is running. Visit /docs or /health"}

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/api/analyze", response_model=AnalyzeResponse)
def analyze(
    payload: AnalyzeRequest,
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-KEY"),
):
    t0 = time.time()

    require_api_key(x_api_key)
    client_ip = request.client.host if request.client else "unknown"
    rate_limit(client_ip)

    text_len = len(payload.text or "")
    url = payload.url or "-"
    title = (payload.title or "-")[:120]

    logger.info(f"[REQ] ip={client_ip} text_len={text_len} url={url} title={title}")

    result = infer(payload.text)
    if not result.get("suggested_urls"):
        logger.info("[NEWS] suggest start: title_len=%s url=%s", len(payload.title or ""), payload.url or "-")
        try:
            result["suggested_urls"] = suggest_news_links(payload.title, payload.url)
        except Exception as e:
            logger.info("[NEWS] suggest failed: %s", e)

    dt_ms = int((time.time() - t0) * 1000)
    logger.info(f"[RES] ip={client_ip} label={result['label']} score={result['score']} ms={dt_ms}")

    return AnalyzeResponse(**result)


 
