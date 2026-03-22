function $(id) { return document.getElementById(id); }

function setStatus(t) { $("status").textContent = t; }
function setError(t) { $("err").textContent = t; }

function logLine(msg) {
  const el = $("logs");
  const ts = new Date().toLocaleTimeString();
  el.textContent = `[${ts}] ${msg}\n` + el.textContent;
  console.log(msg);
}

$("btn").addEventListener("click", async () => {
  setError("");
  setStatus("Sending to backend...");
  logLine("Clicked Analyze (background)");

  try {
    const resp = await chrome.runtime.sendMessage({ type: "ANALYZE_ACTIVE_TAB" });
    if (!resp?.ok) {
      throw new Error("Failed to start analysis.");
    }
    setStatus("Running... (panel will update)");
    logLine("Analyze request sent to background.");
  } catch (e) {
    setError(e.message || String(e));
    setStatus("Failed.");
    logLine(`Error: ${e.message || String(e)}`);
  }
});
