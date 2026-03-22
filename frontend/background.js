const API = "http://127.0.0.1:8000";
const LABEL_COLORS = {
  fake: [255, 90, 90],
  real: [98, 199, 110],
  unsure: [255, 193, 7],
};

async function getActiveTab() {
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  return tabs[0];
}

async function showPanel(tabId, payload) {
  try {
    await chrome.tabs.sendMessage(tabId, payload);
  } catch (e) {
    // Swallow; content script might not be ready yet.
  }
}

async function analyzeTab(tabId) {
  if (!tabId) return;

  await showPanel(tabId, { type: "SHOW_PANEL", status: "Extracting text..." });

  try {
    const article = await chrome.tabs.sendMessage(tabId, { type: "GET_ARTICLE_TEXT" });
    const textLen = article?.text?.length || 0;

    if (!article?.text || textLen < 200) {
      throw new Error("Not enough text extracted from this page.");
    }

    await showPanel(tabId, { type: "SHOW_PANEL", status: "Sending to backend..." });

    const payload = {
      url: article.url,
      title: article.title,
      text: article.text.slice(0, 8000),
    };

    const resp = await fetch(`${API}/api/analyze`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!resp.ok) {
      throw new Error(`API error ${resp.status}`);
    }

    const data = await resp.json();
    const meta = {
      text_len: payload.text.length,
      highlights: Array.isArray(data.highlights) ? data.highlights.length : 0
    };
    await showPanel(tabId, { type: "SHOW_PANEL", status: "Done.", data, meta });

    if (Array.isArray(data.highlights) && data.highlights.length > 0) {
      const label = (data.label || "unsure").toLowerCase();
      const color = LABEL_COLORS[label] || LABEL_COLORS.unsure;
      try {
        const res = await chrome.tabs.sendMessage(tabId, {
          type: "APPLY_HIGHLIGHTS",
          highlights: data.highlights,
          label,
          color,
        });
        const applied = res?.applied ?? 0;
        const total = res?.total ?? data.highlights.length;
        await showPanel(tabId, { type: "SHOW_PANEL", status: `Highlights: ${applied}/${total}`, data, meta });
      } catch (e) {
        await showPanel(tabId, { type: "SHOW_PANEL", status: "Highlights failed.", data, meta });
      }
    }
  } catch (e) {
    await showPanel(tabId, { type: "SHOW_PANEL_ERROR", error: e.message || String(e) });
  }
}

chrome.action.onClicked.addListener(async () => {
  const tab = await getActiveTab();
  await analyzeTab(tab?.id);
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg?.type === "ANALYZE_ACTIVE_TAB") {
    (async () => {
      const tab = await getActiveTab();
      await analyzeTab(tab?.id);
      sendResponse({ ok: true });
    })();
    return true; // keep service worker alive for async response
  }
});
