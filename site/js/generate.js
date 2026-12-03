/* Dashboard + Create Video: status, model list/library, capability-driven form, jobs, latest output */
S.gen = { models: [], selected: "svd_xt", job: null, file: null, polling: null };
const $ = S.$, esc = S.esc;
const STATUS = { ready: ["Ready", "good"], untested: ["Untested", "warn"], failed: ["Failed last test", "bad"], blocked: ["Not supported", "bad"], api_needed: ["Setup needed", "warn"] };
const cap = () => (S.gen.models.find(m => m.id === S.gen.selected && m.implemented) || {}).capabilities;
const model = () => S.gen.models.find(m => m.id === S.gen.selected);

/* ---------- status ---------- */
S.refreshStatus = async () => {
  try {
    const s = await S.api.json("/api/system");
    S.setConn("good", "Backend connected");
    $("cpu").textContent = s.cpu_percent + "%"; $("loadedModel").textContent = s.loaded_model || "none";
    $("ramTxt").textContent = `${s.ram_used_gb} / ${s.ram_total_gb} GB`; $("ramBar").style.width = Math.min(100, s.ram_used_gb / s.ram_total_gb * 100) + "%";
    const used = s.disk_total_gb - s.disk_free_gb; $("diskTxt").textContent = `${s.disk_free_gb} GB free of ${s.disk_total_gb} GB`; $("diskBar").style.width = Math.min(100, used / s.disk_total_gb * 100) + "%";
    $("gpuList").innerHTML = s.gpus.length ? s.gpus.map((g, i) => `<div class="gpu"><div style="flex:1"><b>GPU ${i} · ${esc(g.name)}</b><div class="small muted">${g.vram_allocated_gb} / ${g.vram_total_gb} GB VRAM in use (cards are separate, not pooled)</div><div class="bar"><i style="width:${Math.min(100, g.vram_allocated_gb / g.vram_total_gb * 100)}%"></i></div></div></div>`).join("") : '<div class="empty">No CUDA GPU detected. In Kaggle choose GPU T4 x2.</div>';
    S.$("sessionInfo").textContent = `Model cache: ${s.model_cache} (${s.model_cache_free_gb} GB free) · FFmpeg: ${s.ffmpeg ? "available" : "MISSING"}`;
  } catch (e) { if (S.api.online && e.status !== 401) S.setConn("bad", "Error: " + e.message.slice(0, 40)); }
};

/* ---------- models ---------- */
S.loadModels = async () => { S.gen.models = await S.api.json("/api/models"); renderModels(); renderLibrary(); applyCaps(false); };
function renderModels() {
  const impl = S.gen.models.filter(m => m.implemented);
  if (!impl.some(m => m.id === S.gen.selected)) { const pick = impl.find(m => m.status === "ready") || impl[0]; S.gen.selected = pick ? pick.id : null; }
  $("modelList").innerHTML = impl.map(m => { const [t, k] = STATUS[m.status] || [m.status, ""];
    return `<label class="mrow ${m.id === S.gen.selected ? "sel" : ""}"><input type="radio" name="model" value="${esc(m.id)}" ${m.id === S.gen.selected ? "checked" : ""}><span class="nm">${esc(m.name)}<small>${m.prompt_supported ? "prompt-guided" : "image only"}${m.loaded ? " · loaded in GPU" : ""}</small></span><span class="pill ${k}">${t}</span></label>`; }).join("");
}
$("modelList").addEventListener("change", e => { if (e.target.name === "model") { S.gen.selected = e.target.value; renderModels(); applyCaps(true); } });

function applyCaps(reset) {
  const m = model(), c = cap(); if (!m || !c) return;
  const keep = { res: $("resolution").value, asp: $("aspect").value, fr: $("frames").value };
  $("resolution").innerHTML = c.resolutions.map(r => `<option value="${r.id}">${esc(r.label)}${r.note ? " – " + esc(r.note) : ""}</option>`).join("");
  $("aspect").innerHTML = c.aspect_ratios.map(a => `<option>${a}</option>`).join("");
  const f = c.frames, list = []; for (let v = f.min; v <= f.max; v += f.step) list.push(v);
  $("frames").innerHTML = list.map(v => `<option value="${v}">${v}</option>`).join("");
  if (!reset) { if ([...$("resolution").options].some(o => o.value === keep.res)) $("resolution").value = keep.res; if (c.aspect_ratios.includes(keep.asp)) $("aspect").value = keep.asp; if (list.includes(Number(keep.fr))) $("frames").value = keep.fr; else $("frames").value = f.default; }
  if (reset || !$("fps").value) { $("fps").value = c.fps.default; $("steps").value = c.steps.default; $("frames").value = f.default; if (c.guidance) $("guidance").value = c.guidance.default; if (c.motion) { $("motion").value = c.motion.default; } }
  $("fps").min = c.fps.min; $("fps").max = c.fps.max; $("steps").min = c.steps.min; $("steps").max = c.steps.max;
  $("prompt").disabled = !c.prompt; $("prompt").placeholder = c.prompt ? "Describe the camera movement and what should stay the same." : "This model does not read text prompts (image + motion only).";
  $("negWrap").classList.toggle("hidden", !c.negative_prompt); $("guideWrap").classList.toggle("hidden", !c.guidance);
  $("motionWrap").classList.toggle("hidden", !c.motion); $("lowWrap").classList.toggle("hidden", !c.low_vram_option);
  if (c.low_vram_option && reset) $("lowvram").checked = true;
  if (c.motion) $("motionVal").textContent = "(" + $("motion").value + ")";
  $("promptHint").textContent = c.prompt ? "" : "Prompt is ignored by this model.";
  $("modelNote").textContent = m.note || "";
  const l = m.license || {}; $("licenseLine").innerHTML = `Licence: <b>${esc(l.name || "—")}</b>. ${esc(l.note || "")} · Needs about ${m.requirements.approx_download_gb} GB download on first use.`;
  updateDur();
}
function updateDur() { const fr = Number($("frames").value), fps = Number($("fps").value); $("durLine").textContent = fr && fps ? `Native length: ${fr} frames ÷ ${fps} fps ≈ ${(fr / fps).toFixed(2)} s` : ""; }
["frames", "fps"].forEach(id => $(id).addEventListener("input", updateDur));
$("motion").oninput = () => $("motionVal").textContent = "(" + $("motion").value + ")";
$("dice").onclick = () => $("seed").value = Math.floor(Math.random() * 2147483647);
$("assistBtn").onclick = () => { const a = $("assist"); if (a.classList.contains("hidden")) { S.prompts.mount(a, r => { if (cap().prompt) { $("prompt").value = r.prompt; $("negprompt").value = r.negative; } if (cap().motion) { $("motion").value = r.svdMotion; $("motionVal").textContent = "(" + r.svdMotion + ")"; S.toast("SVD ignores text; I set the motion strength from your camera choice."); } a.classList.add("hidden"); }); a.classList.remove("hidden"); } else a.classList.add("hidden"); };

/* ---------- image picker ---------- */
const setImage = f => {
  if (!f) return; if (!/^image\/(png|jpeg|webp)$/.test(f.type)) return S.toast("Use a PNG, JPG or WebP image.", "bad");
  if (f.size > 20 * 1024 * 1024) return S.toast("Image must be 20 MB or smaller.", "bad");
  S.gen.file = f; const im = $("imgPrev"); im.onload = () => $("imgDim").textContent = `${im.naturalWidth} × ${im.naturalHeight}`; im.src = URL.createObjectURL(f);
  $("drop").classList.add("has"); $("imgState").innerHTML = '<span class="ok">✓ Image ready</span>'; $("imgName").textContent = f.name; $("pick").textContent = "Change image";
};
$("pick").onclick = () => $("image").click(); $("image").onchange = () => setImage($("image").files[0]);
$("drop").addEventListener("dragover", e => { e.preventDefault(); $("drop").classList.add("over"); });
$("drop").addEventListener("dragleave", () => $("drop").classList.remove("over"));
$("drop").addEventListener("drop", e => { e.preventDefault(); $("drop").classList.remove("over"); setImage(e.dataTransfer.files[0]); });

/* ---------- generate + job polling ---------- */
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function followJob(id, onUpdate) {
  for (;;) { const j = await S.api.json("/api/jobs/" + id); onUpdate(j); if (["completed", "failed", "cancelled"].includes(j.status)) return j; await sleep(2000); }
}
$("generate").onclick = async () => {
  const m = model(), c = cap();
  try {
    if (!m) throw new Error("Choose a model first.");
    if (!S.gen.file) throw new Error("Choose an image first.");
    $("generate").disabled = true; $("jobBox").classList.remove("hidden"); $("progress").value = 0; $("jobmsg").textContent = "Uploading image…";
    const d = new FormData(); d.append("image", S.gen.file);
    const set = { model_id: m.id, prompt: $("prompt").value, negative_prompt: $("negprompt").value, resolution: $("resolution").value, aspect_ratio: $("aspect").value, num_frames: $("frames").value, fps: $("fps").value, steps: $("steps").value, guidance: $("guidance").value || 1, seed: $("seed").value, motion: $("motion").value, low_vram: $("lowvram").checked, post_scale: $("postScale").value, post_seconds: $("postSeconds").value };
    Object.entries(set).forEach(([k, v]) => d.append(k, v));
    const r = await S.api.json("/api/generate", { method: "POST", body: d });
    if (r.notice) S.toast(r.notice); S.gen.job = r.job_id;
    const j = await followJob(r.job_id, j => { $("progress").value = j.progress || 0; $("jobmsg").textContent = j.status === "queued" ? `Queued (position ${j.queue_position})…` : j.message; });
    if (j.status === "completed") { S.toast("Video ready", "good"); await showLatest(j.output); S.loadModels(); } else throw new Error(j.status === "cancelled" ? "Cancelled" : (j.error || j.message));
  } catch (e) { $("jobmsg").textContent = "Failed: " + e.message; S.toast(e.message, "bad"); S.loadModels().catch(() => {}); }
  finally { $("generate").disabled = false; S.gen.job = null; }
};
$("cancelJob").onclick = async () => { if (S.gen.job) { await S.api.post(`/api/jobs/${S.gen.job}/cancel`); $("jobmsg").textContent = "Cancelling…"; } };

async function showLatest(file) {
  const [v, dl] = await Promise.all([S.api.url(file), S.api.downloadUrl(file)]); if (!v) return;
  const html = `<video class="player" controls playsinline preload="metadata" src="${esc(v)}"></video><div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap"><a class="btn" href="${esc(dl)}">Download MP4</a><button class="btn sec" data-edit="${esc(file)}">Edit in timeline</button></div>`;
  $("latest").innerHTML = html; $("latest2").innerHTML = html;
}
document.addEventListener("click", e => { const b = e.target.closest("[data-edit]"); if (b && S.editor) { S.go("editor"); S.editor.addGenerated(b.dataset.edit); } });

/* ---------- model library ---------- */
function renderLibrary() {
  $("modelGrid").innerHTML = S.gen.models.map(m => {
    const [t, k] = STATUS[m.status] || [m.status, ""];
    if (!m.implemented) return `<div class="card"><h2>${esc(m.name)} <span class="sp"></span><span class="pill ${k}">${t}</span></h2><p class="small muted">${esc(m.note)}</p></div>`;
    const c = m.capabilities, v = m.verified, l = m.license || {}, ls = m.load_state || {};
    return `<div class="card"><h2>${esc(m.name)} <span class="sp"></span><span class="pill ${k}">${t}</span></h2>
      <p class="small muted">${esc(m.note)}</p>
      <div class="small"><b>Prompt:</b> ${c.prompt ? "yes" : "no"} · <b>Negative prompt:</b> ${c.negative_prompt ? "yes" : "no"} · <b>Sizes:</b> ${c.resolutions.map(r => esc(r.id)).join(", ")} · <b>Frames:</b> ${esc(c.frames.rule)} · <b>FPS:</b> ${c.fps.min}-${c.fps.max}</div>
      <div class="small" style="margin-top:6px"><b>Licence:</b> ${esc(l.name)} — ${esc(l.note)}</div>
      <div class="small" style="margin-top:6px"><b>Hardware:</b> ~${m.requirements.min_vram_gb} GB VRAM with CPU offload · ~${m.requirements.approx_download_gb} GB download · ${esc(m.requirements.dtype)}</div>
      <div class="small" style="margin-top:6px">${v ? (v.ok ? `✔ Last real test passed ${new Date(v.at).toLocaleString()} (${v.seconds}s${v.peak_vram_gb ? ", peak " + v.peak_vram_gb + " GB VRAM" : ""})` : `✖ Last test failed: ${esc(v.error || "")}`) : "No real generation has been run yet."}</div>
      <div class="small muted" style="margin-top:4px">State: ${esc(ls.state || "idle")} ${esc(ls.message || "")}</div>
      <div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap"><button class="btn sm" data-selftest="${esc(m.id)}">Run self-test</button><button class="btn sec sm" data-load="${esc(m.id)}">Load</button><button class="btn sec sm" data-unload="${esc(m.id)}" ${m.loaded ? "" : "disabled"}>Unload</button><button class="btn sec sm" data-use="${esc(m.id)}">Use in Create</button></div></div>`; }).join("");
}
$("modelGrid").addEventListener("click", async e => {
  const b = e.target.closest("button"); if (!b) return;
  try {
    if (b.dataset.use) { S.gen.selected = b.dataset.use; renderModels(); applyCaps(true); S.go("create"); return; }
    if (b.dataset.unload) { await S.api.post(`/api/models/${b.dataset.unload}/unload`); S.toast("Unloaded"); return S.loadModels(); }
    const id = b.dataset.selftest || b.dataset.load; if (!id) return;
    const r = await S.api.post(b.dataset.selftest ? `/api/models/${id}/selftest` : `/api/models/${id}/load`);
    S.toast("Started – the first run may download many GB. Follow progress on the Jobs page."); S.go("jobs");
  } catch (err) { S.toast(err.message, "bad"); }
});

/* ---------- jobs ---------- */
S.loadJobs = async () => {
  const jobs = await S.api.json("/api/jobs?limit=50");
  $("jobRows").innerHTML = jobs.length ? jobs.map(j => { const k = j.status === "completed" ? "good" : j.status === "failed" ? "bad" : j.status === "cancelled" ? "" : "warn";
    return `<tr><td>${esc(new Date(j.created_at).toLocaleString())}</td><td>${esc(j.kind)}<div class="tiny muted">${esc(j.label || "")}</div></td><td><span class="pill ${k}">${esc(j.status)}</span></td><td>${j.progress || 0}%</td><td class="small muted" style="max-width:340px">${esc((j.error || j.message || "").slice(0, 160))}</td><td style="white-space:nowrap">${j.output ? `<button class="btn sec sm" data-dl="${esc(j.output)}">Download</button> <button class="btn sec sm" data-edit="${esc(j.output)}">Edit</button>` : ""}${["queued", "running"].includes(j.status) ? ` <button class="btn danger sm" data-cancel="${j.job_id}">Cancel</button>` : ""}</td></tr>`; }).join("") : '<tr><td colspan="6" class="muted">No jobs yet. Jobs reset when the backend restarts.</td></tr>';
};
$("refreshJobs").onclick = () => S.loadJobs().catch(e => S.toast(e.message, "bad"));
$("jobRows").addEventListener("click", async e => {
  const d = e.target.closest("[data-dl]"), c = e.target.closest("[data-cancel]");
  try { if (d) location.href = await S.api.downloadUrl(d.dataset.dl); if (c) { await S.api.post(`/api/jobs/${c.dataset.cancel}/cancel`); S.loadJobs(); } } catch (err) { S.toast(err.message, "bad"); }
});
S.gen.latestFromJobs = async () => { const jobs = await S.api.json("/api/jobs?limit=20&kind=generate"); const j = jobs.find(x => x.status === "completed" && x.output); if (j) showLatest(j.output); };
