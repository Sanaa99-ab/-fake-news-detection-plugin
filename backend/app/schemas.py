from pydantic import BaseModel, Field
from typing import List, Optional

class AnalyzeRequest(BaseModel):
    url: Optional[str] = None
    title: Optional[str] = None
    text: str = Field(..., min_length=20)

class Highlight(BaseModel):
    start: int
    end: int
    weight: float

class AnalyzeResponse(BaseModel):
    label: str         # "fake" | "real"
    score: float       # 0..1
    p_real: Optional[float] = None
    p_fake: Optional[float] = None
    fuzzy_score: Optional[float] = None
    highlights: List[Highlight] = Field(default_factory=list)
    top_reasons: List[str] = Field(default_factory=list)
    suggested_urls: List[str] = Field(default_factory=list)
    model: str = "hf-v1"
