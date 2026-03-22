import os
import sys
import time
import logging
import re
import math
from pathlib import Path
from typing import Dict, Any, Tuple, Optional

from huggingface_hub import snapshot_download
import torch

from .config import (
    MODEL_MODE,
    HF_REPO_ID,
    HF_TOKEN,
    LOCAL_MODEL_DIR,
    LOG_MODEL_OUTPUT,
    ENABLE_IG_HIGHLIGHTS,
    ENABLE_IG_DELETION,
    IG_STEPS,
    IG_TOP_K,
    IG_DEL_MIN,
)

_PREDICTOR = None
_PREDICTOR_MODE = None
logger = logging.getLogger("fake-news-model")

# Arabic cleaning (mirror inference.py)
URL_RE = re.compile(r"https?://\S+|www\.\S+")
MENTION_RE = re.compile(r"@\w+")
HASHTAG_RE = re.compile(r"#\w+")
DIACRITICS_RE = re.compile(r"[\u0617-\u061A\u064B-\u0652]")
TATWEEL = "\u0640"

_ALLOWED_RE = re.compile(r"[\u0600-\u06FF0-9!?\s\.\:\-]")
WORD_RE = re.compile(r"[\u0600-\u06FF]+")
WORD_BOUNDARY_RE = re.compile(r"[\u0600-\u06FF0-9A-Za-z]")

# Sensational words (EWMF) using unicode escapes to keep ASCII source
W_EXT = {
    "\u0641\u0627\u0636\u062d",  # فاضح
    "\u0645\u062f\u0645\u0631",  # مدمر
    "\u0645\u0647\u0644\u0643",  # مهلك
    "\u0642\u0627\u062a\u0644",  # قاتل
    "\u062d\u0635\u0631\u064a",  # حصري
    "\u0639\u0627\u062c\u0644",  # عاجل
    "\u0633\u0631\u064a",        # سري
    "\u062e\u0637\u064a\u0631",  # خطير
    "\u062d\u0633\u0627\u0633",  # حساس
    "\u0633\u0631\u064a\u0647",  # سريه
    "\u0645\u0643\u0634\u0648\u0641",  # مكشوف
    "\u0645\u0641\u0636\u0648\u062d",  # مفضوح
}
W_INT = {
    "\u062c\u062f\u0627",        # جدا
    "\u0644\u0644\u063a\u0627\u064a\u0629",  # للغاية
    "\u062a\u0645\u0627\u0645\u0627",  # تماما
    "\u062d\u0642\u0627",        # حقا
    "\u0641\u0639\u0644\u0627",  # فعلا
    "\u0645\u0630\u0647\u0644",  # مذهل
    "\u0645\u0631\u0639\u0628",  # مرعب
    "\u0643\u0627\u0631\u062b\u064a",  # كارثي
    "\u0635\u0627\u062f\u0645",  # صادم
}
P_CLICK = [
    "\u0644\u0646 \u062a\u0635\u062f\u0642",  # لن تصدق
    "\u0634\u0627\u0647\u062f \u0628\u0646\u0641\u0633\u0643",  # شاهد بنفسك
    "\u0627\u0644\u062d\u0642\u064a\u0642\u0647 \u0627\u0644\u0643\u0627\u0645\u0644\u0647",  # الحقيقه الكامله
    "\u0627\u0644\u062d\u0642\u064a\u0642\u0629 \u0627\u0644\u0643\u0627\u0645\u0644\u0629",  # الحقيقة الكاملة
    "\u0628\u0627\u0644\u062f\u0644\u064a\u0644 \u0627\u0644\u0642\u0627\u0637\u0639",  # بالدليل القاطع
    "\u0634\u0627\u0647\u062f",  # شاهد
    "\u0645\u0641\u0627\u062c\u0627\u0647",  # مفاجاه
    "\u0645\u0641\u0627\u062c\u0623\u0629",  # مفاجأة
    "\u0635\u062f\u0645\u0629",  # صدمة
    "\u0641\u0636\u064a\u062d\u0647",  # فضيحه
    "\u0641\u0636\u064a\u062d\u0629",  # فضيحة
]


def _normalize_arabic_char(ch: str) -> Optional[str]:
    if ch == TATWEEL:
        return None
    if DIACRITICS_RE.match(ch):
        return None
    if ch in "إأآا":
        return "ا"
    if ch == "ى":
        return "ي"
    if ch == "ؤ":
        return "و"
    if ch == "ئ":
        return "ي"
    if ch == "ة":
        return "ه"
    return ch


def _normalize_arabic_char_fixed(ch: str) -> Optional[str]:
    if ch == TATWEEL:
        return None
    if DIACRITICS_RE.match(ch):
        return None
    if ch in "\u0625\u0623\u0622\u0627":  # إأآا
        return "\u0627"  # ا
    if ch == "\u0649":  # ى
        return "\u064a"  # ي
    if ch == "\u0624":  # ؤ
        return "\u0648"  # و
    if ch == "\u0626":  # ئ
        return "\u064a"  # ي
    if ch == "\u0629":  # ة
        return "\u0647"  # ه
    return ch


def _clean_text_with_map(text: str) -> Tuple[str, list[int]]:
    if not isinstance(text, str):
        text = str(text)

    n = len(text)
    removed = [False] * n
    for m in URL_RE.finditer(text):
        for i in range(m.start(), m.end()):
            removed[i] = True
    for m in MENTION_RE.finditer(text):
        for i in range(m.start(), m.end()):
            removed[i] = True
    for m in HASHTAG_RE.finditer(text):
        for i in range(m.start(), m.end()):
            removed[i] = True

    out_chars: list[str] = []
    out_map: list[int] = []

    i = 0
    while i < n:
        if removed[i]:
            # coalesce removed spans into a single space
            j = i + 1
            while j < n and removed[j]:
                j += 1
            if len(out_chars) == 0 or out_chars[-1] != " ":
                out_chars.append(" ")
                out_map.append(i)
            i = j
            continue

        ch = text[i]
        if not _ALLOWED_RE.match(ch):
            if len(out_chars) == 0 or out_chars[-1] != " ":
                out_chars.append(" ")
                out_map.append(i)
            i += 1
            continue

        norm = _normalize_arabic_char_fixed(ch)
        if norm is None:
            i += 1
            continue

        if norm.isspace():
            if len(out_chars) == 0 or out_chars[-1] != " ":
                out_chars.append(" ")
                out_map.append(i)
        else:
            out_chars.append(norm)
            out_map.append(i)
        i += 1

    # collapse spaces and trim
    collapsed: list[str] = []
    collapsed_map: list[int] = []
    last_space = True
    for idx, ch in enumerate(out_chars):
        if ch.isspace():
            if last_space:
                continue
            collapsed.append(" ")
            collapsed_map.append(out_map[idx])
            last_space = True
        else:
            collapsed.append(ch)
            collapsed_map.append(out_map[idx])
            last_space = False
    if collapsed and collapsed[-1] == " ":
        collapsed.pop()
        collapsed_map.pop()

    return "".join(collapsed), collapsed_map


def _snap_to_word_bounds(text: str, start: int, end: int) -> Optional[Tuple[int, int]]:
    if start < 0 or end > len(text) or end <= start:
        return None
    n = len(text)
    s = start
    e = end

    # expand left to word boundary
    while s > 0 and WORD_BOUNDARY_RE.match(text[s - 1]):
        s -= 1
    # expand right to word boundary
    while e < n and WORD_BOUNDARY_RE.match(text[e]):
        e += 1

    if e <= s:
        return None
    return s, e


def _extract_arabic_words(text: str) -> list[str]:
    return WORD_RE.findall(text or "")


def ewmf_one(text: str, T0: int = 10, sigma: float = 3.0) -> float:
    t = text or ""
    words = _extract_arabic_words(t)
    count = 0
    V_sens = W_EXT.union(W_INT)

    for w in words:
        if w in V_sens:
            count += 1
    for p in P_CLICK:
        if p in t:
            count += 1

    if count == 0:
        m = 0.0
    elif count >= T0:
        m = 1.0
    else:
        exponent = (sigma * count) / float(T0)
        m = 1.0 - (1.0 / math.exp(exponent))
    return float(max(0.0, min(1.0, m)))


def mean_pool(last_hidden, attention_mask):
    mask = attention_mask.unsqueeze(-1).float()
    summed = (last_hidden * mask).sum(dim=1)
    denom = mask.sum(dim=1).clamp_min(1.0)
    return summed / denom

HF_REPO_ID = HF_REPO_ID or "sanaa-11/Palestine-Fake-News-EWMF-BiLSTM"
MODEL_MODE = (MODEL_MODE or "hf").lower()


def _ensure_predictor(mode: str):
    global _PREDICTOR, _PREDICTOR_MODE
    if _PREDICTOR is not None and _PREDICTOR_MODE == mode:
        return _PREDICTOR

    if mode == "hf":
        local_dir = snapshot_download(repo_id=HF_REPO_ID, token=HF_TOKEN)
    elif mode == "local":
        if not LOCAL_MODEL_DIR:
            candidate = Path(__file__).resolve().parent.parent / "final_model.pt"
            local_dir = str(candidate) if candidate.exists() else str(candidate.parent)
        else:
            local_dir = LOCAL_MODEL_DIR
        if Path(local_dir).is_file():
            local_dir = str(Path(local_dir).parent)
    else:
        raise ValueError(f"Unsupported MODEL_MODE: {mode}")

    if local_dir not in sys.path:
        sys.path.append(local_dir)

    from inference import FakeNewsPredictor  # type: ignore

    _PREDICTOR = FakeNewsPredictor(model_dir=local_dir)
    _PREDICTOR_MODE = mode
    return _PREDICTOR


def _normalize_pred_output(out: Any) -> Tuple[str, float, Optional[float], Optional[float], Optional[float]]:
    label = "real"
    score = 0.5
    p_real: Optional[float] = None
    p_fake: Optional[float] = None
    fuzzy_score: Optional[float] = None
    if isinstance(out, dict):
        if "p_real" in out:
            try:
                p_real = float(out.get("p_real"))
            except (TypeError, ValueError):
                p_real = None
        if "p_fake" in out:
            try:
                p_fake = float(out.get("p_fake"))
            except (TypeError, ValueError):
                p_fake = None
        if "fuzzy_score" in out:
            try:
                fuzzy_score = float(out.get("fuzzy_score"))
            except (TypeError, ValueError):
                fuzzy_score = None

        label_val = out.get("label") or out.get("prediction") or out.get("pred")
        if label_val:
            label = str(label_val).lower()
        elif p_real is not None and p_fake is not None:
            label = "real" if p_real >= p_fake else "fake"

        score_val = out.get("score") or out.get("prob") or out.get("confidence")
        if score_val is not None:
            score = float(score_val)
        elif p_real is not None and p_fake is not None:
            score = p_real if label == "real" else p_fake
    elif isinstance(out, (list, tuple)) and len(out) >= 2:
        label = str(out[0]).lower()
        score = float(out[1])
    elif isinstance(out, str):
        label = out.lower()
    return label, score, p_real, p_fake, fuzzy_score


def model_infer(text: str) -> Tuple[str, float, Optional[float], Optional[float], Optional[float]]:
    predictor = _ensure_predictor(MODEL_MODE)
    t0 = time.time()
    out = predictor.predict(text or "")
    if LOG_MODEL_OUTPUT:
        try:
            logger.info("[MODEL_OUT] %s", out)
        except Exception:
            logger.info("[MODEL_OUT] <unprintable>")
    _ = int((time.time() - t0) * 1000)
    label, score, p_real, p_fake, fuzzy_score = _normalize_pred_output(out)
    return label, score, p_real, p_fake, fuzzy_score


def _confidence_for_label(label: str, score: float, p_real: Optional[float], p_fake: Optional[float]) -> float:
    if label == "real" and p_real is not None:
        return float(p_real)
    if label == "fake" and p_fake is not None:
        return float(p_fake)
    try:
        return float(score)
    except (TypeError, ValueError):
        return 0.5


def _refine_by_deletion(
    text: str,
    highlights: list[Dict[str, Any]],
    base_label: str,
    base_score: float,
    base_p_real: Optional[float],
    base_p_fake: Optional[float],
) -> list[Dict[str, Any]]:
    if not highlights:
        return highlights

    base_conf = _confidence_for_label(base_label, base_score, base_p_real, base_p_fake)
    deltas: list[float] = []
    refined: list[Dict[str, Any]] = []

    for h in highlights:
        start = h.get("start")
        end = h.get("end")
        if not isinstance(start, int) or not isinstance(end, int) or end <= start:
            continue
        if start < 0 or end > len(text):
            continue

        altered = f"{text[:start]} {text[end:]}"
        label2, score2, p_real2, p_fake2, _ = model_infer(altered)

        conf2 = _confidence_for_label(base_label, score2, p_real2, p_fake2)
        if label2 != base_label and p_real2 is None and p_fake2 is None:
            try:
                s2 = float(score2)
                if 0.0 <= s2 <= 1.0:
                    conf2 = 1.0 - s2
            except (TypeError, ValueError):
                conf2 = 0.5

        delta = max(0.0, base_conf - conf2)
        deltas.append(delta)
        refined.append(dict(h, _del_delta=delta))

    max_delta = max(deltas) if deltas else 0.0
    logger.info("[DEL] raw=%d max_delta=%.4f min_delta=%.4f", len(refined), max_delta, IG_DEL_MIN)

    if IG_DEL_MIN > 0:
        refined = [h for h in refined if float(h.get("_del_delta", 0.0)) >= IG_DEL_MIN]
    if not refined:
        logger.info("[DEL] filtered_all=true")
        return []

    if max_delta <= 0:
        for h in refined:
            h.pop("_del_delta", None)
        return refined

    for h in refined:
        delta = float(h.get("_del_delta", 0.0))
        norm_delta = min(1.0, max(0.0, delta / max_delta))
        ig_w = h.get("weight")
        try:
            ig_w = float(ig_w)
        except (TypeError, ValueError):
            ig_w = 0.25
        combined = 0.5 * ig_w + 0.5 * norm_delta
        h["weight"] = float(min(1.0, max(0.1, combined)))
        h.pop("_del_delta", None)

    logger.info("[DEL] refined=%d max_delta=%.4f min_delta=%.4f", len(refined), max_delta, IG_DEL_MIN)
    return refined


def _ig_highlights(text: str) -> list[Dict[str, Any]]:
    predictor = _ensure_predictor(MODEL_MODE)
    device = predictor.device

    cleaned, idx_map = _clean_text_with_map(text or "")
    if not cleaned:
        logger.info("[IG] empty cleaned text")
        return []

    tokenizer = predictor.tokenizer
    max_len = int(getattr(predictor, "max_len", 256))
    enc = tokenizer(
        cleaned,
        truncation=True,
        max_length=max_len,
        padding="max_length",
        return_tensors="pt",
        return_offsets_mapping=True,
    )
    input_ids = enc["input_ids"].to(device)
    attention_mask = enc["attention_mask"].to(device)
    offsets = enc.get("offset_mapping")
    if offsets is None:
        logger.info("[IG] no offset_mapping from tokenizer")
        return []

    offsets = offsets[0].tolist()

    # Forward once to pick target class
    with torch.no_grad():
        out = predictor.bert(input_ids=input_ids, attention_mask=attention_mask)
        hB = mean_pool(out.last_hidden_state, attention_mask)
        hC = predictor.cnn(input_ids)
        fuzzy = torch.tensor([[ewmf_one(cleaned, T0=predictor.T0, sigma=predictor.SIGMA)]], dtype=torch.float32).to(device)
        logits = predictor.clf(hB, hC, fuzzy)
        target_idx = int(torch.argmax(logits, dim=1).item())

    emb_layer = predictor.bert.get_input_embeddings()
    input_emb = emb_layer(input_ids)
    pad_id = tokenizer.pad_token_id or 0
    baseline_ids = torch.full_like(input_ids, pad_id)
    baseline_emb = emb_layer(baseline_ids)
    diff = input_emb - baseline_emb

    total_grad = torch.zeros_like(input_emb)
    steps = max(4, IG_STEPS)
    for i in range(1, steps + 1):
        alpha = float(i) / float(steps)
        emb = (baseline_emb + alpha * diff).detach()
        emb.requires_grad_(True)

        out = predictor.bert(inputs_embeds=emb, attention_mask=attention_mask)
        hB = mean_pool(out.last_hidden_state, attention_mask)
        hC = predictor.cnn(input_ids)
        fuzzy = torch.tensor([[ewmf_one(cleaned, T0=predictor.T0, sigma=predictor.SIGMA)]], dtype=torch.float32).to(device)
        logits = predictor.clf(hB, hC, fuzzy)
        target = logits[:, target_idx]

        predictor.bert.zero_grad()
        predictor.cnn.zero_grad()
        predictor.clf.zero_grad()
        if emb.grad is not None:
            emb.grad.zero_()

        target.backward(torch.ones_like(target))
        if emb.grad is None:
            continue
        total_grad += emb.grad.detach()

    avg_grad = total_grad / float(steps)
    ig = (diff * avg_grad).abs().sum(dim=-1).squeeze(0)  # [T]

    scores = ig * attention_mask.squeeze(0)
    scores = scores.detach().cpu().tolist()

    # Build token spans with scores
    spans: list[tuple[int, int, float]] = []
    for i, (s, e) in enumerate(offsets):
        if s == 0 and e == 0:
            continue
        if e <= s:
            continue
        score = float(scores[i])
        spans.append((s, e, score))

    if not spans:
        logger.info("[IG] no token spans")
        return []

    # pick top-k tokens
    spans.sort(key=lambda x: x[2], reverse=True)
    top = spans[: max(1, IG_TOP_K)]
    max_score = top[0][2] if top else 1.0

    # merge overlapping spans
    top.sort(key=lambda x: x[0])
    merged: list[tuple[int, int, float]] = []
    for s, e, sc in top:
        if not merged:
            merged.append((s, e, sc))
            continue
        ps, pe, psc = merged[-1]
        if s <= pe + 1:
            merged[-1] = (ps, max(pe, e), max(psc, sc))
        else:
            merged.append((s, e, sc))

    highlights: list[Dict[str, Any]] = []
    for s, e, sc in merged:
        if s < 0 or e > len(cleaned) or e <= s:
            continue
        if s >= len(idx_map) or e - 1 >= len(idx_map):
            continue
        orig_s = idx_map[s]
        orig_e = idx_map[e - 1] + 1
        if orig_e <= orig_s:
            continue
        snapped = _snap_to_word_bounds(text, orig_s, orig_e)
        if snapped:
            orig_s, orig_e = snapped
        weight = sc / max_score if max_score > 0 else 0.25
        highlights.append({"start": int(orig_s), "end": int(orig_e), "weight": float(min(1.0, max(0.1, weight)))})

    logger.info("[IG] cleaned_len=%d spans=%d top=%d highlights=%d", len(cleaned), len(spans), len(top), len(highlights))
    return highlights


def infer(text: str) -> Dict[str, Any]:
    label, score, p_real, p_fake, fuzzy_score = model_infer(text)
    resp: Dict[str, Any] = {
        "label": label,
        "score": round(float(score), 4),
        "highlights": [],
        "top_reasons": [],
        "suggested_urls": [],
        "model": "hf-v1" if MODEL_MODE in {"hf", "local"} else "unknown",
    }
    if ENABLE_IG_HIGHLIGHTS:
        try:
            highlights = _ig_highlights(text)
            if ENABLE_IG_DELETION and highlights:
                highlights = _refine_by_deletion(
                    text,
                    highlights,
                    base_label=label,
                    base_score=score,
                    base_p_real=p_real,
                    base_p_fake=p_fake,
                )
            resp["highlights"] = highlights
        except Exception as e:
            logger.info("[IG] failed: %s", e)
    if p_real is not None:
        resp["p_real"] = p_real
    if p_fake is not None:
        resp["p_fake"] = p_fake
    if fuzzy_score is not None:
        resp["fuzzy_score"] = fuzzy_score
    return resp
