from fastapi import HTTPException
import time
from collections import defaultdict

_REQS = defaultdict(list)
MAX_REQ_PER_MIN = 60  # dev value

def rate_limit(client_id: str):
    now = time.time()
    window_start = now - 60
    _REQS[client_id] = [t for t in _REQS[client_id] if t >= window_start]
    if len(_REQS[client_id]) >= MAX_REQ_PER_MIN:
        raise HTTPException(status_code=429, detail="Too many requests. Try again later.")
    _REQS[client_id].append(now)

def require_api_key(x_api_key: str | None):
    # For dev we allow empty key. Enforce later.
    return x_api_key
