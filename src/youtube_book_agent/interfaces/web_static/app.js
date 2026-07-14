const form = document.getElementById("job-form");
const formError = document.getElementById("form-error");
const startBtn = document.getElementById("start-btn");
const activeJobEl = document.getElementById("active-job");
const jobListEl = document.getElementById("job-list");
const voiceSelect = document.getElementById("voice-select");
const languageSelect = document.getElementById("language-select");
const providerSelect = document.getElementById("provider-select");
const modelSelect = document.getElementById("model-select");
const providerHint = document.getElementById("provider-hint");
const titleField = document.getElementById("title-field");
const pdfField = document.getElementById("pdf-field");

let selectedJobId = null;
let pollTimer = null;
let optionsCache = null;

function showError(msg) {
  formError.hidden = !msg;
  formError.textContent = msg || "";
}

function sourceType() {
  return form.querySelector('input[name="source_type"]:checked').value;
}

function syncSourceFields() {
  const isPdf = sourceType() === "pdf";
  titleField.hidden = isPdf;
  pdfField.hidden = !isPdf;
}

form.querySelectorAll('input[name="source_type"]').forEach((el) => {
  el.addEventListener("change", syncSourceFields);
});
syncSourceFields();

function fillVoices(language) {
  if (!optionsCache) return;
  const voices = optionsCache.voices.filter((v) => v.language === language);
  const list = voices.length ? voices : optionsCache.voices;
  voiceSelect.innerHTML = "";
  for (const v of list) {
    const opt = document.createElement("option");
    opt.value = v.id;
    opt.textContent = v.available ? v.label : `${v.label} (not installed)`;
    opt.disabled = !v.available;
    voiceSelect.appendChild(opt);
  }
}

function currentProvider() {
  return (optionsCache?.llm_providers || []).find((p) => p.id === providerSelect.value);
}

function fillModels() {
  const provider = currentProvider();
  modelSelect.innerHTML = "";
  if (!provider || !provider.models.length) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = provider?.id === "auto" ? "Auto picks best available" : "Default";
    modelSelect.appendChild(opt);
    modelSelect.disabled = true;
  } else {
    modelSelect.disabled = false;
    for (const m of provider.models) {
      const opt = document.createElement("option");
      opt.value = m.id;
      opt.textContent = m.label;
      if (m.id === provider.default_model) opt.selected = true;
      modelSelect.appendChild(opt);
    }
  }
  if (providerHint) {
    const status = provider?.configured
      ? "Key configured"
      : "Key missing in .env — add it, then restart serve";
    providerHint.textContent = provider
      ? `${provider.hint} (${status})`
      : "Add free API keys in .env";
  }
}

async function loadOptions() {
  const res = await fetch("/api/options");
  optionsCache = await res.json();

  providerSelect.innerHTML = "";
  for (const p of optionsCache.llm_providers || []) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.configured ? p.label : `${p.label} (set key in .env)`;
    if (p.id === optionsCache.default_llm_provider) opt.selected = true;
    providerSelect.appendChild(opt);
  }
  fillModels();

  languageSelect.innerHTML = "";
  for (const lang of optionsCache.languages) {
    const opt = document.createElement("option");
    opt.value = lang.id;
    opt.textContent = lang.label;
    languageSelect.appendChild(opt);
  }

  fillVoices(languageSelect.value);
}

languageSelect.addEventListener("change", () => fillVoices(languageSelect.value));
providerSelect.addEventListener("change", fillModels);

function stageClass(status) {
  if (status === "completed" || status === "skipped") return "done";
  if (status === "failed") return "fail";
  if (status === "running") return "run";
  return "";
}

function providerModelSelects(job) {
  const providers = optionsCache?.llm_providers || [];
  const providerOpts = providers
    .map(
      (p) =>
        `<option value="${p.id}" ${p.id === (job.llm_provider || "auto") ? "selected" : ""}>${escapeHtml(p.label)}</option>`
    )
    .join("");

  const selected =
    providers.find((p) => p.id === (job.llm_provider || "auto")) || providers[0];
  const models = selected?.models || [];
  const modelOpts = models.length
    ? models
        .map(
          (m) =>
            `<option value="${m.id}" ${m.id === job.llm_model ? "selected" : ""}>${escapeHtml(m.label)}</option>`
        )
        .join("")
    : `<option value="">Auto / default</option>`;

  return `
    <label class="field">
      <span>Retry with provider</span>
      <select data-resume-provider="${job.id}">${providerOpts}</select>
    </label>
    <label class="field">
      <span>Model</span>
      <select data-resume-model="${job.id}">${modelOpts}</select>
    </label>
  `;
}

function renderJobCard(job, { selected = false } = {}) {
  const stages = (job.stages || [])
    .map(
      (s) =>
        `<li class="${stageClass(s.status)}"><span>${s.stage}</span><span>${s.status}</span></li>`
    )
    .join("");

  const error = job.error
    ? `<div class="error-box"><strong>Error</strong><br>${escapeHtml(job.error)}</div>`
    : "";

  const yt = job.youtube_video_id
    ? `<p class="meta">YouTube: <a href="https://youtu.be/${job.youtube_video_id}" target="_blank" rel="noreferrer">${job.youtube_video_id}</a></p>`
    : "";

  const partLinks = (job.youtube_part_ids || [])
    .map(
      (id, i) =>
        `<a href="https://youtu.be/${id}" target="_blank" rel="noreferrer">Part ${i + 1}</a>`
    )
    .join(" · ");
  const partsMeta = partLinks ? `<p class="meta">Parts: ${partLinks}</p>` : "";

  const progress = job.script_progress;
  const progressNote =
    progress && progress.total
      ? `<p class="meta">Script chapters: ${progress.narrated}/${progress.total}${
          progress.complete ? " (complete)" : " (in progress — safe to Continue later)"
        }</p>`
      : "";

  const localNote =
    job.has_local_video && !job.youtube_video_id && !(job.youtube_part_ids || []).length
      ? `<p class="meta">Local video saved${
          job.local_video_path ? `: ${escapeHtml(job.local_video_path)}` : ""
        }</p>`
      : "";

  const continueBlock =
    job.resumable && !job.running
      ? `<div class="resume-box">
          ${providerModelSelects(job)}
          <button type="button" class="primary" data-resume="${job.id}">Continue remaining work</button>
        </div>`
      : "";

  const uploadBlock =
    job.can_upload && !job.running
      ? `<div class="resume-box">
          <label class="field">
            <span>Upload as</span>
            <select data-upload-mode="${job.id}">
              <option value="full" selected>Full video</option>
              <option value="parts">Parts series</option>
            </select>
          </label>
          <button type="button" class="primary" data-upload="${job.id}">Upload to YouTube now</button>
        </div>`
      : "";

  const runningNote = job.running
    ? `<p class="meta">Running… this page refreshes automatically.</p>`
    : "";

  const lengthNote = job.target_minutes
    ? `${job.target_minutes}–${job.target_minutes + 2} min`
    : "—";

  return `
    <article class="card ${selected ? "selected" : ""}" data-id="${job.id}">
      <div class="card-top">
        <div>
          <h3>${escapeHtml(job.display_name)}</h3>
          <p class="meta">${job.input_type} · ${job.language || "english"} · ${lengthNote} · ${escapeHtml(job.voice || "—")}</p>
          <p class="meta">LLM: ${escapeHtml(job.llm_provider || "auto")} / ${escapeHtml(job.llm_model || "default")} · Upload: ${escapeHtml(job.upload_mode || "—")}</p>
          ${progressNote}
          ${localNote}
          ${yt}
          ${partsMeta}
        </div>
        <span class="badge ${job.status}">${job.status}</span>
      </div>
      ${error}
      ${runningNote}
      <ul class="stages">${stages}</ul>
      <div class="actions">${continueBlock}${uploadBlock}</div>
    </article>
  `;
}

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

async function fetchJobs() {
  const res = await fetch("/api/jobs?limit=12");
  const data = await res.json();
  return data.jobs || [];
}

async function fetchJob(id) {
  const res = await fetch(`/api/jobs/${id}`);
  if (!res.ok) throw new Error("Job not found");
  return res.json();
}

async function refresh() {
  const jobs = await fetchJobs();
  if (!selectedJobId && jobs.length) selectedJobId = jobs[0].id;

  if (selectedJobId) {
    try {
      const job = await fetchJob(selectedJobId);
      activeJobEl.innerHTML = renderJobCard(job, { selected: true });
      bindResumeButtons(activeJobEl);
      bindUploadButtons(activeJobEl);
      if (job.running || job.status === "running") startPolling();
      else stopPolling();
    } catch {
      activeJobEl.innerHTML = `<div class="empty">Could not load job.</div>`;
    }
  }

  if (!jobs.length) {
    jobListEl.innerHTML = "";
    return;
  }

  jobListEl.innerHTML = `
    <h3>Recent jobs</h3>
    ${jobs
      .map(
        (j) => `
      <button type="button" class="mini ${j.id === selectedJobId ? "active" : ""}" data-select="${j.id}">
        <span>${escapeHtml(j.display_name)}</span>
        <span class="badge ${j.status}">${j.status}</span>
      </button>`
      )
      .join("")}
  `;

  jobListEl.querySelectorAll("[data-select]").forEach((btn) => {
    btn.addEventListener("click", () => {
      selectedJobId = btn.getAttribute("data-select");
      refresh();
    });
  });
}

function bindResumeButtons(root) {
  root.querySelectorAll("[data-resume-provider]").forEach((sel) => {
    sel.addEventListener("change", () => {
      const id = sel.getAttribute("data-resume-provider");
      const modelSel = root.querySelector(`[data-resume-model="${id}"]`);
      const provider = (optionsCache?.llm_providers || []).find((p) => p.id === sel.value);
      if (!modelSel || !provider) return;
      modelSel.innerHTML = "";
      if (!provider.models.length) {
        modelSel.innerHTML = `<option value="">Auto / default</option>`;
        return;
      }
      for (const m of provider.models) {
        const opt = document.createElement("option");
        opt.value = m.id;
        opt.textContent = m.label;
        if (m.id === provider.default_model) opt.selected = true;
        modelSel.appendChild(opt);
      }
    });
  });

  root.querySelectorAll("[data-resume]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.getAttribute("data-resume");
      const providerSel = root.querySelector(`[data-resume-provider="${id}"]`);
      const modelSel = root.querySelector(`[data-resume-model="${id}"]`);
      btn.disabled = true;
      btn.textContent = "Continuing…";
      const body = new FormData();
      body.set("dry_run", "false");
      if (providerSel?.value) body.set("llm_provider", providerSel.value);
      if (modelSel?.value) body.set("llm_model", modelSel.value);
      const res = await fetch(`/api/jobs/${id}/resume`, { method: "POST", body });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showError(data.detail || "Resume failed");
        btn.disabled = false;
        btn.textContent = "Continue from next step";
        return;
      }
      selectedJobId = id;
      startPolling();
      refresh();
    });
  });
}

function bindUploadButtons(root) {
  root.querySelectorAll("[data-upload]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.getAttribute("data-upload");
      const modeSel = root.querySelector(`[data-upload-mode="${id}"]`);
      btn.disabled = true;
      btn.textContent = "Uploading…";
      const body = new FormData();
      body.set("upload_mode", modeSel?.value || "full");
      const res = await fetch(`/api/jobs/${id}/upload`, { method: "POST", body });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showError(data.detail || "Upload failed");
        btn.disabled = false;
        btn.textContent = "Upload to YouTube now";
        return;
      }
      selectedJobId = id;
      startPolling();
      refresh();
    });
  });
}

function startPolling() {
  if (pollTimer) return;
  pollTimer = setInterval(refresh, 2500);
}

function stopPolling() {
  if (!pollTimer) return;
  clearInterval(pollTimer);
  pollTimer = null;
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  showError("");
  startBtn.disabled = true;
  startBtn.textContent = "Starting…";

  const body = new FormData();
  const type = sourceType();
  body.set("source_type", type);
  body.set("voice", form.voice.value);
  body.set("speed", form.speed.value);
  body.set("language", form.language.value);
  body.set("target_minutes", form.target_minutes.value);
  body.set("llm_provider", form.llm_provider.value);
  if (form.llm_model.value) body.set("llm_model", form.llm_model.value);
  body.set("upload_mode", form.upload_mode?.value || "local");
  body.set("dry_run", "false");

  if (type === "title") {
    body.set("title", form.title.value.trim());
  } else if (form.pdf.files[0]) {
    body.set("pdf", form.pdf.files[0]);
  }

  if (form.background.files[0]) {
    body.set("background", form.background.files[0]);
  }

  try {
    const res = await fetch("/api/jobs", { method: "POST", body });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail = data.detail;
      showError(typeof detail === "string" ? detail : "Could not start job");
      return;
    }
    selectedJobId = data.job.id;
    startPolling();
    await refresh();
  } catch (err) {
    showError(err.message || "Network error");
  } finally {
    startBtn.disabled = false;
    startBtn.textContent = "Start job";
  }
});

document.getElementById("refresh-btn").addEventListener("click", refresh);

loadOptions().then(refresh).catch((err) => showError(err.message));
