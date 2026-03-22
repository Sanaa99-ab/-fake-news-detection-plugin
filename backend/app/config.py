import os
from dotenv import load_dotenv

# Load .env before reading config values.
load_dotenv()

def _env_bool(name: str, default: bool = False) -> bool:
    v = os.getenv(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}

def _env_int(name: str, default: int) -> int:
    v = os.getenv(name)
    try:
        return int(v) if v is not None else default
    except ValueError:
        return default

def _env_float(name: str, default: float) -> float:
    v = os.getenv(name)
    try:
        return float(v) if v is not None else default
    except ValueError:
        return default

def _env_str(name: str, default: str | None = None) -> str | None:
    return os.getenv(name, default)

MODEL_MODE = (_env_str("MODEL_MODE", "hf") or "hf").lower()
HF_REPO_ID = _env_str("HF_REPO_ID", "sanaa-11/Palestine-Fake-News-EWMF-BiLSTM")
HF_TOKEN = _env_str("HF_TOKEN", None)
LOCAL_MODEL_DIR = _env_str("LOCAL_MODEL_DIR", None)

LOG_MODEL_OUTPUT = _env_bool("LOG_MODEL_OUTPUT", False)
ENABLE_IG_HIGHLIGHTS = _env_bool("ENABLE_IG_HIGHLIGHTS", False)
ENABLE_IG_DELETION = _env_bool("ENABLE_IG_DELETION", False)
IG_STEPS = max(4, _env_int("IG_STEPS", 24))
IG_TOP_K = max(3, _env_int("IG_TOP_K", 12))
IG_DEL_MIN = max(0.0, _env_float("IG_DEL_MIN", 0.01))

THE_NEWS_API_TOKEN = _env_str("THE_NEWS_API_TOKEN", None)
THE_NEWS_API_ENDPOINT = _env_str("THE_NEWS_API_ENDPOINT", "https://api.thenewsapi.com/v1/news/all")
THE_NEWS_API_LIMIT = max(1, min(10, _env_int("THE_NEWS_API_LIMIT", 3)))
THE_NEWS_API_LANGUAGE = _env_str("THE_NEWS_API_LANGUAGE", "en")

def _config_snapshot() -> dict:
    return {
        "MODEL_MODE": MODEL_MODE,
        "HF_REPO_ID": HF_REPO_ID,
        "LOCAL_MODEL_DIR": LOCAL_MODEL_DIR,
        "LOG_MODEL_OUTPUT": LOG_MODEL_OUTPUT,
        "ENABLE_IG_HIGHLIGHTS": ENABLE_IG_HIGHLIGHTS,
        "ENABLE_IG_DELETION": ENABLE_IG_DELETION,
        "IG_STEPS": IG_STEPS,
        "IG_TOP_K": IG_TOP_K,
        "IG_DEL_MIN": IG_DEL_MIN,
        "THE_NEWS_API_ENDPOINT": THE_NEWS_API_ENDPOINT,
        "THE_NEWS_API_LIMIT": THE_NEWS_API_LIMIT,
        "THE_NEWS_API_LANGUAGE": THE_NEWS_API_LANGUAGE,
    }
