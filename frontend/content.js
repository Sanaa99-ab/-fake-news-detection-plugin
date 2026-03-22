function extractArticle() {
  const documentClone = document.cloneNode(true);
  const article = new Readability(documentClone).parse();
  const root = getHighlightRoot();
  const collapsed = root ? buildCollapsedIndex(root).text : "";

  if (!article || !article.textContent) {
    if (!collapsed) return null;
    return {
      url: window.location.href,
      title: document.title,
      text: collapsed
    };
  }

  const articleText = article.textContent.replace(/\s+/g, " ").trim();
  // Prefer the longer text to avoid grabbing just a title or stub.
  const text = (collapsed && collapsed.length >= articleText.length * 0.7)
    ? collapsed
    : articleText;

  return {
    url: window.location.href,
    title: article.title || document.title,
    text
  };
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === "GET_ARTICLE_TEXT") {
    const article = extractArticle();

    // Fallback if Readability fails
    if (!article) {
      sendResponse({
        url: window.location.href,
        title: document.title,
        text: document.body.innerText.slice(0, 8000)
      });
    } else {
      sendResponse(article);
    }
  }
});

function getHighlightRoot() {
  return (
    document.querySelector("article") ||
    document.querySelector("main") ||
    document.body
  );
}

function clearHighlights(root) {
  const marks = root.querySelectorAll(".fn-highlight");
  marks.forEach(mark => {
    const parent = mark.parentNode;
    if (!parent) return;
    parent.replaceChild(document.createTextNode(mark.textContent || ""), mark);
    parent.normalize();
  });
}

function buildCollapsedIndex(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let text = "";
  const map = [];
  let lastWasSpace = true;

  while (walker.nextNode()) {
    const node = walker.currentNode;
    const value = node.nodeValue || "";
    for (let i = 0; i < value.length; i++) {
      const ch = value[i];
      if (/\s/.test(ch)) {
        if (lastWasSpace || text.length === 0) {
          continue;
        }
        text += " ";
        map.push({ node, offset: i });
        lastWasSpace = true;
      } else {
        text += ch;
        map.push({ node, offset: i });
        lastWasSpace = false;
      }
    }
  }

  if (text.endsWith(" ")) {
    text = text.slice(0, -1);
    map.pop();
  }

  return { text, map };
}

const LABEL_COLORS = {
  fake: [255, 90, 90],
  real: [98, 199, 110],
  unsure: [255, 193, 7],
};

function applyHighlights(highlights, opts = {}) {
  const root = getHighlightRoot();
  if (!root) return 0;

  clearHighlights(root);
  if (!Array.isArray(highlights) || highlights.length === 0) return 0;

  const { text, map } = buildCollapsedIndex(root);

  const sorted = highlights
    .filter(h => Number.isInteger(h.start) && Number.isInteger(h.end) && h.end > h.start)
    .sort((a, b) => b.start - a.start);

  const label = (opts.label || "unsure").toLowerCase();
  const baseColor = Array.isArray(opts.color) ? opts.color : (LABEL_COLORS[label] || LABEL_COLORS.unsure);
  let applied = 0;

  sorted.forEach(h => {
    if (h.start < 0 || h.end > text.length) return;
    const startPos = map[h.start];
    const endPos = map[h.end - 1];
    if (!startPos || !endPos) return;

    const range = document.createRange();
    range.setStart(startPos.node, startPos.offset);
    range.setEnd(endPos.node, endPos.offset + 1);

    const mark = document.createElement("mark");
    mark.className = "fn-highlight";
    const weight = typeof h.weight === "number" ? h.weight : 0.25;
    const alpha = Math.max(0.2, Math.min(0.8, 0.25 + weight));
    const bg = `rgba(${baseColor[0]}, ${baseColor[1]}, ${baseColor[2]}, ${alpha})`;
    mark.style.setProperty("background-color", bg, "important");
    mark.style.setProperty("box-shadow", `0 0 0 2px ${bg}`, "important");
    mark.style.padding = "0 2px";
    mark.style.borderRadius = "2px";

    try {
      mark.appendChild(range.extractContents());
      range.insertNode(mark);
      applied += 1;
    } catch (e) {
      // If wrapping fails, skip this highlight
    }
  });
  return applied;
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg?.type === "APPLY_HIGHLIGHTS") {
    const total = Array.isArray(msg.highlights) ? msg.highlights.length : 0;
    const applied = applyHighlights(msg.highlights || [], { label: msg.label, color: msg.color });
    try {
      setPanelStatus(`Highlights: ${applied}/${total}`);
    } catch (e) {
      // panel may not be available yet
    }
    sendResponse({ ok: true, applied, total });
  }
});

const PANEL_ID = "fn-panel";
const PANEL_STYLE_ID = "fn-panel-style";
const PANEL_WIDTH = 320;

function ensurePanelStyle() {
  if (document.getElementById(PANEL_STYLE_ID)) return;
  const style = document.createElement("style");
  style.id = PANEL_STYLE_ID;
  style.textContent = `
    html.fn-panel-open body { padding-right: ${PANEL_WIDTH}px !important; }
  `;
  document.documentElement.appendChild(style);
}

function ensurePanel() {
  let panel = document.getElementById(PANEL_ID);
  if (panel) return panel;

  ensurePanelStyle();

  panel = document.createElement("div");
  panel.id = PANEL_ID;
  panel.style.position = "fixed";
  panel.style.top = "0";
  panel.style.right = "0";
  panel.style.width = `${PANEL_WIDTH}px`;
  panel.style.height = "100vh";
  panel.style.zIndex = "2147483647";
  panel.style.display = "none";
  panel.style.pointerEvents = "auto";

  const shadow = panel.attachShadow({ mode: "open" });
  shadow.innerHTML = `
    <style>
      :host {
        all: initial;
        font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
        color: #0f172a;
      }
      .panel {
        box-sizing: border-box;
        height: 100vh;
        display: flex;
        flex-direction: column;
        background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%);
        border-left: 1px solid #e2e8f0;
      }
      .header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 14px 14px 10px;
        border-bottom: 1px solid #e2e8f0;
        background: #ffffff;
      }
      .brand {
        display: flex;
        flex-direction: column;
        gap: 2px;
      }
      .title {
        font-weight: 800;
        font-size: 14px;
        letter-spacing: 0.2px;
      }
      .subtitle {
        font-size: 11px;
        color: #475569;
      }
      .subtitle-ar {
        font-size: 12px;
        color: #475569;
        direction: rtl;
        font-family: "Segoe UI", Tahoma, Arial, sans-serif;
      }
      .close {
        border: 1px solid #e2e8f0;
        background: #0f172a;
        color: #fff;
        padding: 6px 10px;
        border-radius: 8px;
        cursor: pointer;
        font-size: 12px;
      }
      .content { padding: 14px; overflow: auto; }
      .card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 12px;
        box-shadow: 0 6px 16px rgba(15, 23, 42, 0.06);
      }
      .status {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        font-size: 12px;
        color: #475569;
        padding: 6px 10px;
        border-radius: 999px;
        background: #f1f5f9;
      }
      .badge { display: inline-block; padding: 5px 10px; border-radius: 999px; font-weight: 800; font-size: 11px; }
      .fake { background: #ffe5e5; color: #991b1b; }
      .real { background: #e7ffe5; color: #166534; }
      .unsure { background: #fff4d6; color: #92400e; }
      .muted { color: #64748b; font-size: 12px; }
      .error { color: #b00020; font-size: 12px; margin-top: 8px; }
      .section-title { margin: 12px 0 6px; font-weight: 800; font-size: 12px; color: #0f172a; }
      ul { margin: 6px 0 0 18px; padding: 0; }
      li { margin: 0 0 4px; font-size: 12px; color: #0f172a; }
      a { word-break: break-all; color: #0ea5e9; text-decoration: none; }
      a:hover { text-decoration: underline; }
      .hidden { display: none; }
      .row { display: flex; align-items: center; gap: 8px; }
      .metric { margin-top: 10px; padding: 10px; border-radius: 10px; background: #f8fafc; border: 1px solid #e2e8f0; }
      .metric-title { font-size: 11px; color: #64748b; }
      .metric-value { font-size: 16px; font-weight: 800; }
    </style>
    <div class="panel">
      <div class="header">
        <div class="brand">
          <div class="title">Fake News Detector</div>
          <div class="subtitle">Simple, quick credibility check</div>
          <div class="subtitle-ar">فحص مصداقية سريع وبسيط</div>
        </div>
        <button id="fn-close" class="close" type="button">Close</button>
      </div>
      <div class="content">
        <div class="card">
          <div id="fn-status" class="status">Ready.</div>
          <div id="fn-error" class="error"></div>
          <div id="fn-result" class="hidden" style="margin-top:12px;">
            <div class="row">
              <span id="fn-badge" class="badge">-</span>
              <span id="fn-result-en" class="muted"></span>
            </div>
            <div id="fn-result-ar" class="muted" style="margin-top:4px; direction: rtl; font-family: 'Segoe UI', Tahoma, Arial, sans-serif;"></div>
            <div class="metric">
              <div id="fn-score-big" class="metric-value">--</div>
            </div>
            <div id="fn-reasons-wrap" class="hidden">
              <div class="section-title">Top reasons</div>
              <ul id="fn-reasons"></ul>
            </div>
            <div id="fn-sources-wrap" class="hidden">
              <div class="section-title">Suggested checks</div>
              <ul id="fn-sources"></ul>
            </div>
          </div>
        </div>
      </div>
    </div>
  `;

  shadow.getElementById("fn-close").addEventListener("click", () => {
    setPanelOpen(false);
  });

  document.documentElement.appendChild(panel);
  return panel;
}

function setPanelOpen(isOpen) {
  const panel = ensurePanel();
  panel.style.display = isOpen ? "block" : "none";
  document.documentElement.classList.toggle("fn-panel-open", isOpen);
}

function setPanelStatus(text) {
  const panel = ensurePanel();
  const el = panel.shadowRoot.getElementById("fn-status");
  el.textContent = text || "";
}

function setPanelError(text) {
  const panel = ensurePanel();
  const el = panel.shadowRoot.getElementById("fn-error");
  el.textContent = text || "";
}

function setPanelResult(data) {
  const panel = ensurePanel();
  const shadow = panel.shadowRoot;
  const result = shadow.getElementById("fn-result");
  const badge = shadow.getElementById("fn-badge");
  const resultEn = shadow.getElementById("fn-result-en");
  const resultAr = shadow.getElementById("fn-result-ar");
  const scoreBig = shadow.getElementById("fn-score-big");
  const reasonsWrap = shadow.getElementById("fn-reasons-wrap");
  const reasonsList = shadow.getElementById("fn-reasons");
  const sourcesWrap = shadow.getElementById("fn-sources-wrap");
  const sourcesList = shadow.getElementById("fn-sources");

  if (!data) {
    result.classList.add("hidden");
    return;
  }

  const label = (data.label || "unsure").toLowerCase();
  badge.textContent = label.toUpperCase();
  badge.className = `badge ${["fake", "real", "unsure"].includes(label) ? label : "unsure"}`;
  const scoreValue = (typeof data.score === "number") ? `${(data.score * 100).toFixed(1)}%` : "--";
  const labelUpper = label.toUpperCase();
  const labelArMap = { real: "حقيقي", fake: "مزيف", unsure: "غير مؤكد" };
  const labelAr = labelArMap[label] || labelUpper;
  resultEn.textContent = `Result: ${labelUpper}  Confidence: ${scoreValue}`;
  resultAr.textContent = `النتيجة: ${labelAr}  مستوى الثقة: ${scoreValue}`;
  scoreBig.textContent = scoreValue === "--" ? "--" : `${(data.score * 100).toFixed(0)}%`;


  reasonsList.innerHTML = "";
  const reasons = Array.isArray(data.top_reasons) ? data.top_reasons : [];
  reasons.forEach(r => {
    const li = document.createElement("li");
    li.textContent = r;
    reasonsList.appendChild(li);
  });
  reasonsWrap.classList.toggle("hidden", reasons.length === 0);

  sourcesList.innerHTML = "";
  const sources = Array.isArray(data.suggested_urls) ? data.suggested_urls : [];
  sources.forEach(u => {
    const li = document.createElement("li");
    const a = document.createElement("a");
    a.href = u;
    a.textContent = u;
    a.target = "_blank";
    a.rel = "noreferrer";
    li.appendChild(a);
    sourcesList.appendChild(li);
  });
  sourcesWrap.classList.toggle("hidden", sources.length === 0);

  result.classList.remove("hidden");
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || typeof msg.type !== "string") return;

  if (msg.type === "SHOW_PANEL") {
    setPanelOpen(true);
    setPanelError("");
    setPanelStatus(msg.status || "Ready.");
    setPanelResult(msg.data || null);
    sendResponse({ ok: true });
  }

  if (msg.type === "SHOW_PANEL_ERROR") {
    setPanelOpen(true);
    setPanelStatus("Failed.");
    setPanelError(msg.error || "Unknown error");
    setPanelResult(null);
    sendResponse({ ok: true });
  }
});
