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

function removeJobQuestionCards(jobId) {
  document.querySelectorAll(`.question-card[data-job-id="${jobId}"]`).forEach((el) => {
    el.remove();
  });
  const list = document.getElementById("questions-list");
  if (list && !list.querySelector(".question-card")) {
    let empty = document.getElementById("questions-empty");
    if (!empty) {
      empty = document.createElement("div");
      empty.className = "card";
      empty.id = "questions-empty";
      empty.innerHTML = '<p class="muted">Queue is empty.</p>';
      list.before(empty);
    }
  }
}

function renderOptions(container, options) {
  container.innerHTML = "";
  (options || []).forEach((opt, i) => {
    const label = document.createElement("label");
    label.className = "q-opt";
    const idx = i + 1;
    label.innerHTML =
      `<input type="radio" name="index" value="${idx}" ${i === 0 ? "checked" : ""}>` +
      `<span class="q-opt-num">${idx}</span>` +
      `<span class="q-opt-text">${escapeHtml(opt)}</span>`;
    container.appendChild(label);
  });
}

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderSource(card, source) {
  let box = card.querySelector(".source-box");
  const ask = card.querySelector(".q-ask");
  if (!source || !Object.keys(source).length) {
    if (box) box.remove();
    return;
  }
  if (!box) {
    box = document.createElement("section");
    box.className = "source-box";
    box.setAttribute("aria-label", "Source for this question");
    if (ask) card.insertBefore(box, ask);
    else card.appendChild(box);
  }
  const rows = Object.entries(source)
    .filter(([, v]) => v)
    .map(
      ([k, v]) =>
        `<div class="source-item"><div class="source-key">${escapeHtml(k.replace(/_/g, " "))}</div>` +
        `<div class="source-val">${escapeHtml(v)}</div></div>`
    )
    .join("");
  box.innerHTML =
    `<div class="source-label">Source for this question</div>` +
    `<div class="source-list">${rows}</div>`;
}

document.addEventListener("click", async (ev) => {
  const btn = ev.target.closest("[data-q-action]");
  if (!btn) return;
  ev.preventDefault();
  const card = btn.closest(".question-card");
  if (!card) return;
  const qid = card.getAttribute("data-question-id");
  const jobId = card.getAttribute("data-job-id");
  const action = btn.getAttribute("data-q-action");
  const status = card.querySelector(".q-action-status");
  const confirmMsg = {
    cancel: "Cancel this job and remove all its questions?",
    restart: "Restart this job from scratch? All questions for it will be removed.",
    regenerate: null,
  }[action];
  if (confirmMsg && !window.confirm(confirmMsg)) return;

  const buttons = card.querySelectorAll("[data-q-action]");
  buttons.forEach((b) => { b.disabled = true; });
  if (status) {
    status.hidden = false;
    status.textContent = action === "regenerate" ? "Regenerating…" : "Working…";
    status.className = "muted q-action-status";
  }

  try {
    const res = await fetch(`/api/questions/${qid}/${action}`, { method: "POST" });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    if (action === "cancel" || action === "restart") {
      removeJobQuestionCards(jobId);
      return;
    }
    if (action === "regenerate" && data.question) {
      const q = data.question;
      const title = card.querySelector(".q-title");
      const prompt = card.querySelector(".q-prompt");
      if (title) title.textContent = q.title || q.step;
      if (prompt) prompt.textContent = q.prompt || "";
      else if (q.prompt) {
        const p = document.createElement("p");
        p.className = "q-prompt";
        p.textContent = q.prompt;
        title.after(p);
      }
      renderSource(card, q.source);
      const opts = card.querySelector(".q-options");
      if (opts) renderOptions(opts, q.options);
      if (status) {
        status.textContent = "Regenerated.";
        status.className = "ok q-action-status";
      }
    }
  } catch (e) {
    if (status) {
      status.textContent = e.message || String(e);
      status.className = "error q-action-status";
    } else {
      alert(e.message || String(e));
    }
  } finally {
    buttons.forEach((b) => { b.disabled = false; });
  }
});
