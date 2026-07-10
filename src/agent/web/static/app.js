async function copyText(text, btn) {
  const label = btn ? btn.textContent : "";
  try {
    await navigator.clipboard.writeText(text);
    if (btn) {
      btn.textContent = "Copied";
      setTimeout(() => { btn.textContent = label; }, 1500);
    }
  } catch (e) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
      if (btn) {
        btn.textContent = "Copied";
        setTimeout(() => { btn.textContent = label; }, 1500);
      }
    } finally {
      document.body.removeChild(ta);
    }
  }
}

function csvDelimiter() {
  const el = document.getElementById("csv_delimiter");
  const v = el ? el.value : "comma";
  if (v === "semicolon") return ";";
  if (v === "tab") return "\t";
  return ",";
}

const CSV_HEADER_LABELS = [
  "Part numbers (space separated)",
  "HITL",
  "Project",
  "task",
  "device",
  "controlled object",
];

document.addEventListener("click", (ev) => {
  const btn = ev.target.closest("[data-copy]");
  if (!btn) return;
  ev.preventDefault();
  const kind = btn.getAttribute("data-copy");
  if (kind === "csv-header") {
    copyText(CSV_HEADER_LABELS.join(csvDelimiter()), btn);
    return;
  }
  if (kind === "result") {
    const el = document.getElementById("job-result-text");
    if (el) copyText(el.textContent || "", btn);
  }
});
