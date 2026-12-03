/* Multi-track timeline editor: drag & drop, trim/split, crop, text, audio, fades/crossfades, preview, FFmpeg export */
(() => {
const $ = S.$, esc = S.esc;
const TRACKS = [{ id: "T1", label: "Text", types: ["text"] }, { id: "V2", label: "Video 2", types: ["video", "image"] }, { id: "V1", label: "Video 1", types: ["video", "image"] }, { id: "A1", label: "Audio 1", types: ["audio"] }, { id: "A2", label: "Music", types: ["audio"] }];
const LANE_H = 54, HEAD_W = 96;
const E = S.editor = { project: { width: 1280, height: 720, fps: 30, clips: [] }, media: new Map(), sel: null, t: 0, playing: false, pps: 60, snap: true, hist: [], hi: -1 };
const P = () => E.project;
const uid = () => "c" + Math.random().toString(36).slice(2, 9);
const end = c => c.start + c.duration;
const total = () => P().clips.reduce((m, c) => Math.max(m, end(c)), 0);
const byId = id => P().clips.find(c => c.id === id);
const r3 = v => Math.round(v * 1000) / 1000;

/* ---------- history / persistence ---------- */
const snap = () => JSON.stringify(P());
function commit(skip) {
  if (!skip) { E.hist = E.hist.slice(0, E.hi + 1); E.hist.push(snap()); if (E.hist.length > 100) E.hist.shift(); E.hi = E.hist.length - 1; }
  S.store.set("studio.project", snap()); renderAll();
}
function undo(d) { const i = E.hi + d; if (i < 0 || i >= E.hist.length) return; E.hi = i; E.project = JSON.parse(E.hist[i]); if (E.sel && !byId(E.sel)) E.sel = null; S.store.set("studio.project", snap()); $("projSize").value = P().width + "x" + P().height; $("projFps").value = P().fps; renderAll(); }
try { const saved = JSON.parse(S.store.get("studio.project") || "null"); if (saved && Array.isArray(saved.clips)) E.project = saved; } catch {}
E.hist = [snap()]; E.hi = 0;

/* ---------- media library ---------- */
const mediaOf = c => E.media.get(c.src);
S.editor.loadLibrary = async () => {
  const items = await S.api.json("/api/editor/library");
  const keep = new Map(); items.forEach(m => keep.set(m.id, { ...(E.media.get(m.id) || {}), ...m })); E.media = keep;
  const thumbs = items.map(m => m.thumb).filter(Boolean); if (thumbs.length) await S.api.sign(thumbs);
  renderBin(); renderTimeline();
};
function thumbUrl(m) { const c = m && m.thumb && S.api.urlCache[m.thumb]; return c ? c.url : ""; }
function renderBin() {
  const f = $("binFilter").value; const list = [...E.media.values()].filter(m => f === "all" || (f === "generated" ? m.source !== "upload" : m.kind === f));
  $("bin").innerHTML = list.length ? list.map(m => `<div class="mi" draggable="true" data-id="${esc(m.id)}" title="${esc(m.original)}"><div class="th" style="${thumbUrl(m) ? `background-image:url('${esc(thumbUrl(m))}')` : ""}">${m.kind === "audio" ? "♪" : ""}</div>${m.kind !== "image" ? `<span class="dur">${S.fmtTime(m.duration)}</span>` : ""}${m.source !== "upload" ? '<span class="ai">AI</span>' : ""}<button class="add" data-add="${esc(m.id)}" title="Add to timeline">+</button>${m.source === "upload" ? `<button class="del" data-del="${esc(m.id)}" title="Delete upload">×</button>` : ""}<div class="nm">${esc(m.original)}</div></div>`).join("") : '<div class="tiny muted" style="grid-column:1/-1">No media yet. Upload files or generate a video first.</div>';
}
$("binFilter").onchange = renderBin;
$("bin").addEventListener("dragstart", e => { const mi = e.target.closest(".mi"); if (mi) { e.dataTransfer.setData("text/studio-media", mi.dataset.id); e.dataTransfer.effectAllowed = "copy"; } });
$("bin").addEventListener("click", async e => {
  const a = e.target.closest("[data-add]"), d = e.target.closest("[data-del]");
  if (a) addMedia(a.dataset.add);
  if (d && confirm("Delete this uploaded file from the server? Clips using it will stop working.")) { try { await S.api.json("/api/editor/media/" + d.dataset.del, { method: "DELETE" }); E.media.delete(d.dataset.del); renderBin(); renderTimeline(); } catch (err) { S.toast(err.message, "bad"); } }
});
$("uploadBtn").onclick = () => $("uploadInput").click();
$("uploadInput").onchange = () => { uploadFiles([...$("uploadInput").files]); $("uploadInput").value = ""; };
$("binBody").addEventListener("dragover", e => { if ([...e.dataTransfer.types].includes("Files")) e.preventDefault(); });
$("binBody").addEventListener("drop", e => { if (e.dataTransfer.files.length) { e.preventDefault(); uploadFiles([...e.dataTransfer.files]); } });
function uploadOne(file) {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest(); x.open("POST", S.api.base + "/api/editor/upload"); x.setRequestHeader("Authorization", "Bearer " + S.api.token);
    x.upload.onprogress = e => { if (e.lengthComputable) $("upStatus").textContent = `Uploading ${file.name}: ${Math.round(e.loaded / e.total * 100)}%`; };
    x.onload = () => { let j = {}; try { j = JSON.parse(x.responseText); } catch {} x.status === 200 ? resolve(j) : reject(new Error(j.detail || "Upload failed (" + x.status + ")")); };
    x.onerror = () => reject(new Error("Upload failed: cannot reach the backend.")); const d = new FormData(); d.append("file", file); x.send(d);
  });
}
async function uploadFiles(files) {
  for (const f of files) { try { const m = await uploadOne(f); m.localUrl = URL.createObjectURL(f); E.media.set(m.id, m); if (m.thumb) await S.api.sign([m.thumb]); renderBin(); } catch (e) { S.toast(f.name + ": " + e.message, "bad"); } }
  $("upStatus").textContent = "";
}
S.editor.addGenerated = async name => { try { await E.loadLibrary(); if (E.media.has(name)) addMedia(name); } catch (e) { S.toast(e.message, "bad"); } };

/* ---------- clip creation ---------- */
function laneEnd(track) { return P().clips.filter(c => c.track === track).reduce((m, c) => Math.max(m, end(c)), 0); }
function addMedia(id, track, start) {
  const m = E.media.get(id); if (!m) return;
  let type = m.kind === "image" ? "image" : m.kind === "audio" ? "audio" : "video";
  if (!track) track = type === "audio" ? "A1" : "V1";
  const lane = TRACKS.find(t => t.id === track);
  if (type === "video" && lane.types[0] === "audio") { if (!m.has_audio) return S.toast("That video has no audio track.", "bad"); type = "audio"; }
  if (!lane.types.includes(type)) return S.toast(`${m.kind} files cannot go on the ${lane.label} track.`, "bad");
  if (start == null) start = laneEnd(track);
  const c = { id: uid(), type, track, start: r3(start), duration: r3(type === "image" ? 4 : Math.max(0.1, m.duration)), src: id, in_point: 0, speed: 1, volume: 1, fade_in: 0, fade_out: 0, fit: "contain", scale: 1, x: 0, y: 0, opacity: 1, crop: { x: 0, y: 0, w: 1, h: 1 } };
  P().clips.push(c); E.sel = c.id; commit();
}
$("bText").onclick = () => { const c = { id: uid(), type: "text", track: "T1", start: r3(E.t), duration: 3, text: "Your title", font_size: 72, color: "#ffffff", bg_color: null, bold: true, text_x: 0.5, text_y: 0.5, fade_in: 0.3, fade_out: 0.3, in_point: 0, speed: 1, volume: 1 }; P().clips.push(c); E.sel = c.id; commit(); };

/* ---------- timeline rendering ---------- */
function renderTimeline() {
  const W = Math.max(total() + 20, ($("scroll").clientWidth / E.pps) || 30) * E.pps; const content = $("content"); content.style.width = W + "px";
  let html = `<div class="ruler" id="ruler">`; const step = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300].find(s => s * E.pps >= 70) || 300;
  for (let t = 0; t * E.pps < W; t += step) html += `<div class="tick" style="left:${t * E.pps}px">${S.fmtTime(t).replace(/\.0$/, "")}</div>`;
  html += `</div>`;
  for (const tr of TRACKS) html += `<div class="lane" data-track="${tr.id}">${P().clips.filter(c => c.track === tr.id).map(clipHtml).join("")}</div>`;
  html += `<div class="snapline" id="snapline"></div><div class="playhead" id="playhead"></div>`; content.innerHTML = html;
  $("heads").innerHTML = `<div class="rulerh"></div>` + TRACKS.map(t => `<div>${t.label}</div>`).join(""); positionPlayhead();
}
function clipHtml(c) {
  const m = mediaOf(c), th = m && thumbUrl(m), missing = c.type !== "text" && !m;
  const label = c.type === "text" ? c.text.split("\n")[0] : (m ? m.original : "(missing file)");
  const style = `left:${c.start * E.pps}px;width:${Math.max(6, c.duration * E.pps)}px;${th && c.type !== "audio" ? `background-image:url('${esc(th)}')` : ""}${missing ? ";background:#7a1d2b" : ""}`;
  return `<div class="clip ${c.type} ${c.id === E.sel ? "sel" : ""}" data-id="${c.id}" style="${style}"><div class="hd l"></div>${c.fade_in ? `<div class="fade fi" style="width:${c.fade_in * E.pps}px"></div>` : ""}${c.fade_out ? `<div class="fade fo" style="width:${c.fade_out * E.pps}px"></div>` : ""}${c.type === "audio" ? '<div class="wave"></div>' : ""}<span class="lbl">${c.type === "text" ? "T " : c.type === "audio" ? "♪ " : ""}${esc(label)}</span><div class="hd r"></div></div>`;
}
function positionPlayhead() { const p = $("playhead"); if (p) p.style.left = E.t * E.pps + "px"; $("tc").textContent = S.fmtTime(E.t) + " / " + S.fmtTime(total()); }

/* ---------- drag & drop on the timeline ---------- */
const laneAt = (x, y) => { const el = document.elementsFromPoint(x, y).find(e => e.classList && e.classList.contains("lane")); return el; };
const timeAt = x => Math.max(0, (x - $("content").getBoundingClientRect().left) / E.pps);
function snapTo(v, exclude, edges) {
  if (!E.snap) return v; const pts = [0, E.t]; P().clips.forEach(c => { if (c.id !== exclude) pts.push(c.start, end(c)); }); const tol = 8 / E.pps; let best = v, d = tol;
  for (const p of pts) { for (const cand of edges ? edges.map(e => [p - e, p]) : [[p, p]]) { const dist = Math.abs(v - cand[0]); if (dist < d) { d = dist; best = cand[0]; showSnap(cand[1]); } } }
  return best;
}
function showSnap(x) { const s = $("snapline"); if (s) { s.style.left = x * E.pps + "px"; s.style.display = "block"; } }
const hideSnap = () => { const s = $("snapline"); if (s) s.style.display = "none"; };
$("content").addEventListener("dragover", e => { if (e.dataTransfer.types.includes("text/studio-media")) { e.preventDefault(); document.querySelectorAll(".lane").forEach(l => l.classList.remove("dropok")); const l = laneAt(e.clientX, e.clientY); if (l) l.classList.add("dropok"); } });
$("content").addEventListener("dragleave", () => document.querySelectorAll(".lane").forEach(l => l.classList.remove("dropok")));
$("content").addEventListener("drop", e => { const id = e.dataTransfer.getData("text/studio-media"); document.querySelectorAll(".lane").forEach(l => l.classList.remove("dropok")); if (!id) return; e.preventDefault(); const l = laneAt(e.clientX, e.clientY); addMedia(id, l ? l.dataset.track : null, snapTo(timeAt(e.clientX), null)); hideSnap(); });

let drag = null;
$("content").addEventListener("pointerdown", e => {
  const el = e.target.closest(".clip"), ruler = e.target.closest("#ruler");
  if (ruler) { seekFromEvent(e); const mv = ev => seekFromEvent(ev), up = () => { removeEventListener("pointermove", mv); removeEventListener("pointerup", up); }; addEventListener("pointermove", mv); addEventListener("pointerup", up); return; }
  if (!el) { E.sel = null; if (e.target.closest(".lane")) { E.t = Math.max(0, timeAt(e.clientX)); seek(E.t); } renderAll(); return; }
  const c = byId(el.dataset.id); E.sel = c.id; const mode = e.target.classList.contains("l") ? "trimL" : e.target.classList.contains("r") ? "trimR" : "move";
  drag = { id: c.id, mode, x0: e.clientX, orig: JSON.parse(JSON.stringify(c)), moved: false }; renderAll();
  const mv = ev => dragMove(ev), up = () => { removeEventListener("pointermove", mv); removeEventListener("pointerup", up); hideSnap(); if (drag && drag.moved) commit(); drag = null; };
  addEventListener("pointermove", mv); addEventListener("pointerup", up);
});
function dragMove(e) {
  if (!drag) return; const c = byId(drag.id), o = drag.orig, dt = (e.clientX - drag.x0) / E.pps; if (Math.abs(e.clientX - drag.x0) > 2) drag.moved = true; if (!drag.moved) return;
  const m = mediaOf(c), srcLen = m && m.kind !== "image" && c.type !== "text" ? m.duration : Infinity;
  if (drag.mode === "move") {
    c.start = r3(Math.max(0, snapTo(o.start + dt, c.id, [0, o.duration])));
    if (Math.abs(c.start + c.duration - 0) && E.snap) { const s2 = snapTo(c.start + c.duration, c.id); if (Math.abs(s2 - (c.start + c.duration)) > 0) c.start = r3(Math.max(0, s2 - c.duration)); }
    const l = laneAt(e.clientX, e.clientY); if (l && l.dataset.track !== c.track) { const lane = TRACKS.find(t => t.id === l.dataset.track); const targetType = c.type; if (lane.types.includes(targetType)) c.track = lane.id; else if (c.type === "video" && lane.types[0] === "audio" && m && m.has_audio) { c.type = "audio"; c.track = lane.id; } }
  } else if (drag.mode === "trimL") {
    let d = snapTo(o.start + dt, c.id) - o.start; d = Math.min(d, o.duration - 0.1); d = Math.max(d, -o.start); if (c.type === "video" || c.type === "audio") d = Math.max(d, -o.in_point / o.speed);
    c.start = r3(o.start + d); c.duration = r3(o.duration - d); if (c.type === "video" || c.type === "audio") c.in_point = r3(o.in_point + d * o.speed);
  } else {
    let newEnd = snapTo(end(o) + dt, c.id); let dur = Math.max(0.1, newEnd - o.start); if (isFinite(srcLen)) dur = Math.min(dur, (srcLen - o.in_point) / o.speed); c.duration = r3(dur);
  }
  renderTimeline(); renderInspector();
}
function seekFromEvent(e) { E.t = Math.max(0, timeAt(e.clientX)); seek(E.t); }

/* ---------- editing commands ---------- */
function split() {
  const c = byId(E.sel); if (!c) return S.toast("Select a clip first.");
  const t = E.t; if (t <= c.start + 0.05 || t >= end(c) - 0.05) return S.toast("Move the playhead inside the selected clip to split it.");
  const left = t - c.start, b = JSON.parse(JSON.stringify(c)); b.id = uid(); b.start = r3(t); b.duration = r3(c.duration - left);
  if (c.type === "video" || c.type === "audio") b.in_point = r3(c.in_point + left * c.speed);
  b.fade_in = 0; c.duration = r3(left); c.fade_out = 0; P().clips.push(b); E.sel = b.id; commit();
}
function del() { if (!E.sel) return; P().clips = P().clips.filter(c => c.id !== E.sel); players.delete(E.sel); E.sel = null; commit(); }
function dup() { const c = byId(E.sel); if (!c) return; const b = JSON.parse(JSON.stringify(c)); b.id = uid(); b.start = r3(end(c)); P().clips.push(b); E.sel = b.id; commit(); }
function xfade() {
  const c = byId(E.sel); if (!c || !(c.type === "video" || c.type === "image")) return S.toast("Select a video or image clip.");
  const prev = P().clips.filter(p => p.track === c.track && p.id !== c.id && p.start < c.start).sort((a, b) => b.start - a.start)[0];
  if (!prev) return S.toast("There is no earlier clip on this track.");
  const d = Math.min(1, prev.duration * 0.5, c.duration * 0.5); c.start = r3(end(prev) - d); c.fade_in = r3(d); prev.fade_out = r3(d); commit(); S.toast("Crossfade added: the clips now overlap by " + d + " s.", "good");
}
$("bUndo").onclick = () => undo(-1); $("bRedo").onclick = () => undo(1); $("bSplit").onclick = split; $("bDel").onclick = del; $("bDup").onclick = dup; $("bXfade").onclick = xfade;
$("bSnap").onclick = () => { E.snap = !E.snap; $("bSnap").classList.toggle("on", E.snap); };
const setZoom = v => { E.pps = Math.max(10, Math.min(240, v)); $("zoom").value = E.pps; renderTimeline(); };
$("zoom").oninput = () => setZoom(Number($("zoom").value)); $("zIn").onclick = () => setZoom(E.pps * 1.3); $("zOut").onclick = () => setZoom(E.pps / 1.3);
$("projSize").onchange = () => { const [w, h] = $("projSize").value.split("x").map(Number); P().width = w; P().height = h; commit(); };
$("projFps").onchange = () => { P().fps = Number($("projFps").value); commit(); };
addEventListener("keydown", e => {
  if (document.body.dataset.view !== "editor" || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
  const k = e.key.toLowerCase();
  if (k === " ") { e.preventDefault(); togglePlay(); } else if (k === "s" && !e.ctrlKey) split(); else if (k === "delete" || k === "backspace") { e.preventDefault(); del(); }
  else if ((e.ctrlKey || e.metaKey) && k === "z") { e.preventDefault(); undo(e.shiftKey ? 1 : -1); } else if ((e.ctrlKey || e.metaKey) && k === "y") { e.preventDefault(); undo(1); }
  else if ((e.ctrlKey || e.metaKey) && k === "d") { e.preventDefault(); dup(); }
  else if (k === "arrowleft") seek(E.t - (e.shiftKey ? 1 : 1 / P().fps)); else if (k === "arrowright") seek(E.t + (e.shiftKey ? 1 : 1 / P().fps)); else if (k === "home") seek(0); else if (k === "end") seek(total());
});

/* ---------- inspector ---------- */
const num = (id, label, val, step, min, max) => `<label>${label}</label><input type="number" data-f="${id}" value="${val}" step="${step || "any"}" ${min != null ? `min="${min}"` : ""} ${max != null ? `max="${max}"` : ""}>`;
function renderInspector() {
  const c = byId(E.sel), box = $("insp");
  if (!c) { box.innerHTML = `<div class="small muted">Select a clip on the timeline to edit it.</div>${toolsHtml()}`; return; }
  const av = c.type === "video" || c.type === "audio", vis = c.type === "video" || c.type === "image";
  let h = `<div style="font-weight:700">${c.type.toUpperCase()} clip</div><div class="row">${num("start", "Start (s)", c.start, 0.1, 0)}${num("duration", "Duration (s)", c.duration, 0.1, 0.1)}</div>`;
  if (av) h += `<div class="row">${num("in_point", "Source start (s)", c.in_point, 0.1, 0)}${num("speed", "Speed (0.5–2×)", c.speed, 0.05, 0.5, 2)}</div>`;
  if (c.type !== "image" && c.type !== "text") h += `<label>Volume <span id="volv">${Math.round(c.volume * 100)}%</span></label><input type="range" data-f="volume" min="0" max="2" step="0.05" value="${c.volume}"><div class="tiny muted">Preview plays up to 100%; export applies the full value.</div>`;
  h += `<div class="row">${num("fade_in", "Fade in (s)", c.fade_in, 0.1, 0, 30)}${num("fade_out", "Fade out (s)", c.fade_out, 0.1, 0, 30)}</div>`;
  if (vis) {
    h += `<div class="grp"><h4>Size & position</h4><label>Fit</label><select data-f="fit"><option value="contain" ${c.fit === "contain" ? "selected" : ""}>Contain (no crop)</option><option value="cover" ${c.fit === "cover" ? "selected" : ""}>Cover (fill, crop edges)</option></select>
      <div class="row">${num("scale", "Scale %", Math.round(c.scale * 100), 5, 10, 400)}${num("opacity", "Opacity %", Math.round(c.opacity * 100), 5, 0, 100)}</div>
      <div class="row">${num("x", "Offset X %", Math.round(c.x * 100), 1, -100, 100)}${num("y", "Offset Y %", Math.round(c.y * 100), 1, -100, 100)}</div>
      <div class="chips"><span class="chip" data-pip="full">Full</span><span class="chip" data-pip="tl">↖ PiP</span><span class="chip" data-pip="tr">↗ PiP</span><span class="chip" data-pip="bl">↙ PiP</span><span class="chip" data-pip="br">↘ PiP</span></div></div>
      <div class="grp"><h4>Crop (% of source)</h4><div class="row4">${["x", "y", "w", "h"].map(k => `<div><label>${k.toUpperCase()}</label><input type="number" data-crop="${k}" value="${Math.round(c.crop[k] * 100)}" min="${k === "w" || k === "h" ? 5 : 0}" max="100" step="1"></div>`).join("")}</div><div class="chips"><span class="chip" data-pip="uncrop">Reset crop</span></div></div>`;
  }
  if (c.type === "text") h += `<div class="grp"><h4>Text</h4><label>Text</label><textarea data-f="text">${esc(c.text)}</textarea><div class="row">${num("font_size", "Size (px @1080p)", c.font_size, 2, 8, 400)}<div><label>Colour</label><input type="color" data-f="color" value="${c.color}" style="height:34px;padding:2px"></div></div>
    <div class="row"><div><label>Background box</label><select data-f="bgmode"><option value="no" ${c.bg_color ? "" : "selected"}>None</option><option value="yes" ${c.bg_color ? "selected" : ""}>Box</option></select></div><div><label>Box colour</label><input type="color" data-f="bg_color" value="${c.bg_color || "#000000"}" style="height:34px;padding:2px"></div></div>
    <label style="display:flex;gap:6px;align-items:center"><input type="checkbox" data-f="bold" ${c.bold ? "checked" : ""} style="width:auto"> Bold</label><div class="row">${num("text_x", "Position X %", Math.round(c.text_x * 100), 1, 0, 100)}${num("text_y", "Position Y %", Math.round(c.text_y * 100), 1, 0, 100)}</div></div>`;
  box.innerHTML = h + toolsHtml();
}
function toolsHtml() { return `<div class="grp"><h4>Editor tools</h4><div class="tiny"><b style="color:var(--good)">Working:</b><ul class="tools-list" style="margin:4px 0 8px 16px;padding:0"><li>Drag &amp; drop multi-track timeline</li><li>Trim (drag edges), split, duplicate, delete, undo/redo</li><li>Join &amp; reorder clips, snapping, zoom</li><li>Crop, fit/scale/position, picture-in-picture</li><li>Text titles with colour, box, fades</li><li>Audio tracks, music, volume, fades</li><li>Fade in/out and crossfade (overlap)</li><li>Speed 0.5–2×, MP4 export (FFmpeg)</li></ul><b style="color:var(--warn)">Planned (not built):</b><ul class="tools-list" style="margin:4px 0 0 16px;padding:0"><li>Audio waveforms &amp; frame thumbnails strip</li><li>Wipe/slide transitions, keyframes</li><li>Multi-select, ripple edit, captions import</li></ul></div></div>`; }
$("insp").addEventListener("change", e => {
  const c = byId(E.sel); if (!c) return; const t = e.target;
  if (t.dataset.crop) { c.crop[t.dataset.crop] = Math.min(1, Math.max(0, Number(t.value) / 100)); const cr = c.crop; cr.x = Math.min(cr.x, 0.95); cr.y = Math.min(cr.y, 0.95); cr.w = Math.min(cr.w, 1 - cr.x); cr.h = Math.min(cr.h, 1 - cr.y); commit(); return; }
  const f = t.dataset.f; if (!f) return; let v = t.type === "checkbox" ? t.checked : t.value;
  if (["scale", "opacity", "x", "y", "text_x", "text_y"].includes(f)) v = Number(v) / 100; else if (["start", "duration", "in_point", "speed", "volume", "fade_in", "fade_out", "font_size"].includes(f)) v = Number(v);
  if (f === "bgmode") { c.bg_color = v === "yes" ? (c.bg_color || "#000000") : null; } else if (f === "bg_color") { c.bg_color = v; } else c[f] = v;
  c.start = Math.max(0, c.start || 0); c.duration = Math.max(0.1, c.duration || 0.1); const m = mediaOf(c);
  if (m && (c.type === "video" || c.type === "audio") && c.in_point + c.duration * c.speed > m.duration + 0.05) c.duration = r3(Math.max(0.1, (m.duration - c.in_point) / c.speed));
  commit();
});
$("insp").addEventListener("input", e => { if (e.target.dataset.f === "volume") { const c = byId(E.sel); c.volume = Number(e.target.value); $("volv").textContent = Math.round(c.volume * 100) + "%"; } });
$("insp").addEventListener("click", e => { const p = e.target.closest("[data-pip]"), c = byId(E.sel); if (!p || !c) return; const k = p.dataset.pip;
  if (k === "uncrop") c.crop = { x: 0, y: 0, w: 1, h: 1 }; else if (k === "full") { c.scale = 1; c.x = 0; c.y = 0; } else { c.scale = 0.3; c.x = k.includes("l") ? -0.33 : 0.33; c.y = k.includes("t") ? -0.33 : 0.33; if (c.track === "V1") { c.track = "V2"; } } commit(); });

/* ---------- preview engine ---------- */
const players = new Map(), images = new Map(); const cv = $("canvas"), ctx = cv.getContext("2d");
async function mediaUrl(m) { return m.localUrl || (await S.api.url(m.id)); }
function ensurePlayer(c) {
  let p = players.get(c.id); if (p) return p; const m = mediaOf(c); if (!m) return null;
  p = { el: null, ready: false }; players.set(c.id, p);
  mediaUrl(m).then(url => { if (!url) return; const el = document.createElement(c.type === "audio" || !m.has_video ? "audio" : "video"); el.preload = "auto"; el.playsInline = true; el.src = url; el.onloadeddata = () => { p.ready = true; if (!E.playing) drawSoon(); }; el.onseeked = () => { if (!E.playing) drawSoon(); }; p.el = el; });
  return p;
}
function ensureImage(c) { let im = images.get(c.src); if (im) return im; const m = mediaOf(c); if (!m) return null; im = new Image(); images.set(c.src, im); mediaUrl(m).then(u => { if (u) { im.onload = () => drawSoon(); im.src = u; } }); return im; }
const fadeAlpha = (c, lt) => { let a = 1; if (c.fade_in > 0 && lt < c.fade_in) a = Math.min(a, lt / c.fade_in); if (c.fade_out > 0 && lt > c.duration - c.fade_out) a = Math.min(a, (c.duration - lt) / c.fade_out); return Math.max(0, a); };
function geo(sw, sh, c, W, H) {
  const cr = c.crop || { x: 0, y: 0, w: 1, h: 1 }; let sx = sw * cr.x, sy = sh * cr.y, cw = sw * cr.w, ch = sh * cr.h; const bw = W * c.scale, bh = H * c.scale; let dw, dh;
  if (c.fit === "cover") { const sr = cw / ch, br = bw / bh; if (sr > br) { const nw = ch * br; sx += (cw - nw) / 2; cw = nw; } else { const nh = cw / br; sy += (ch - nh) / 2; ch = nh; } dw = bw; dh = bh; } else { const k = Math.min(bw / cw, bh / ch); dw = cw * k; dh = ch * k; }
  return { sx, sy, cw, ch, dx: (W - dw) / 2 + c.x * W, dy: (H - dh) / 2 + c.y * H, dw, dh };
}
function draw() {
  const W = P().width, H = P().height; if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
  ctx.globalAlpha = 1; ctx.fillStyle = "#000"; ctx.fillRect(0, 0, W, H); const t = E.t;
  const vis = P().clips.filter(c => (c.type === "video" || c.type === "image") && t >= c.start && t < end(c)).sort((a, b) => a.track === b.track ? a.start - b.start : (a.track < b.track ? 1 : -1));
  for (const c of vis) {
    const a = fadeAlpha(c, t - c.start) * (c.opacity ?? 1); let src, sw, sh;
    if (c.type === "image") { src = ensureImage(c); if (!src || !src.complete || !src.naturalWidth) continue; sw = src.naturalWidth; sh = src.naturalHeight; }
    else { const p = players.get(c.id); if (!p || !p.ready || p.el.readyState < 2) continue; src = p.el; sw = src.videoWidth; sh = src.videoHeight; if (!sw) continue; }
    const g = geo(sw, sh, c, W, H); ctx.globalAlpha = a; ctx.drawImage(src, g.sx, g.sy, g.cw, g.ch, g.dx, g.dy, g.dw, g.dh);
  }
  ctx.globalAlpha = 1;
  for (const c of P().clips.filter(c => c.type === "text" && t >= c.start && t < end(c))) {
    const px = Math.max(8, c.font_size * H / 1080), lines = c.text.split("\n"); ctx.font = `${c.bold ? "bold " : ""}${px}px "DejaVu Sans", Verdana, sans-serif`; ctx.textBaseline = "top";
    const wMax = Math.max(...lines.map(l => ctx.measureText(l).width)), hh = lines.length * px * 1.17, x = (W - wMax) * c.text_x, y = (H - hh) * c.text_y, a = fadeAlpha(c, t - c.start);
    ctx.globalAlpha = a; if (c.bg_color) { ctx.fillStyle = c.bg_color + "A6"; const b = Math.max(4, H * 0.012); ctx.fillRect(x - b, y - b, wMax + 2 * b, hh + 2 * b); } ctx.fillStyle = c.color; lines.forEach((l, i) => ctx.fillText(l, x, y + i * px * 1.17));
  }
  ctx.globalAlpha = 1;
}
let drawQueued = false; function drawSoon() { if (drawQueued) return; drawQueued = true; requestAnimationFrame(() => { drawQueued = false; draw(); }); }
function syncMedia() {
  for (const c of P().clips) {
    if (c.type !== "video" && c.type !== "audio") continue;
    const near = E.t >= c.start - 2 && E.t < end(c), active = E.t >= c.start && E.t < end(c);
    if (!near) { const p = players.get(c.id); if (p && p.el && !p.el.paused) p.el.pause(); continue; }
    const p = ensurePlayer(c); if (!p || !p.el) continue;
    const target = c.in_point + (E.t - c.start) * c.speed;
    if (active) {
      p.el.playbackRate = c.speed; p.el.volume = Math.max(0, Math.min(1, c.volume * fadeAlpha(c, E.t - c.start))); p.el.muted = false;
      if (Math.abs(p.el.currentTime - target) > (E.playing ? 0.35 : 0.04)) { try { p.el.currentTime = target; } catch {} }
      if (E.playing && p.el.paused) p.el.play().catch(() => {}); if (!E.playing && !p.el.paused) p.el.pause();
    } else if (!p.el.paused) p.el.pause();
  }
  for (const c of P().clips) if (c.type === "image" && E.t >= c.start - 2 && E.t < end(c)) ensureImage(c);
}
function seek(t) { E.t = Math.max(0, Math.min(t, Math.max(total(), 0))); const was = E.playing; syncMedia(); positionPlayhead(); drawSoon(); if (!was) setTimeout(drawSoon, 120); }
let last = 0;
function tick(ts) { if (!E.playing) return; const dt = (ts - last) / 1000; last = ts; E.t += dt; if (E.t >= total()) { E.t = total(); stopPlay(); seekEnd(); return; } syncMedia(); positionPlayhead(); draw(); autoScroll(); requestAnimationFrame(tick); }
function seekEnd() { syncMedia(); positionPlayhead(); draw(); }
function autoScroll() { const sc = $("scroll"), x = E.t * E.pps; if (x > sc.scrollLeft + sc.clientWidth - 40 || x < sc.scrollLeft) sc.scrollLeft = Math.max(0, x - 80); }
function togglePlay() { E.playing ? stopPlay() : startPlay(); }
function startPlay() { if (!total()) return S.toast("Add a clip to the timeline first."); if (E.t >= total() - 0.05) E.t = 0; E.playing = true; $("tPlay").textContent = "⏸"; last = performance.now(); requestAnimationFrame(tick); }
function stopPlay() { E.playing = false; $("tPlay").textContent = "▶"; players.forEach(p => p.el && !p.el.paused && p.el.pause()); }
$("tPlay").onclick = togglePlay; $("tStart").onclick = () => seek(0);

/* ---------- export ---------- */
function exportPayload() { return { width: P().width, height: P().height, fps: P().fps, background: "#000000", clips: P().clips.map(c => ({ ...c, crop: c.crop || { x: 0, y: 0, w: 1, h: 1 } })) }; }
$("bExport").onclick = () => {
  if (!P().clips.length) return S.toast("The timeline is empty.", "bad");
  $("exportInfo").textContent = `${P().width}×${P().height} at ${P().fps} fps · ${S.fmtTime(total())} · ${P().clips.length} clips. Text boxes and fades are rendered by FFmpeg, so the result can differ slightly from the preview.`;
  $("exportBody").innerHTML = ""; $("exportGo").disabled = false; $("exportModal").classList.add("show");
};
$("exportClose").onclick = () => $("exportModal").classList.remove("show");
$("exportGo").onclick = async () => {
  $("exportGo").disabled = true; $("exportBody").innerHTML = '<progress id="exProg" value="0" max="100"></progress><div id="exMsg" class="small muted" style="margin-top:6px">Starting…</div>';
  try {
    const r = await S.api.post("/api/editor/export", { project: exportPayload() });
    for (;;) { await new Promise(s => setTimeout(s, 800)); const j = await S.api.json("/api/jobs/" + r.job_id); $("exProg").value = j.progress || 0; $("exMsg").textContent = j.message;
      if (j.status === "completed") { const [v, dl] = await Promise.all([S.api.url(j.output), S.api.downloadUrl(j.output)]); $("exportBody").innerHTML = `<video class="player" controls playsinline src="${esc(v)}" style="margin-top:10px"></video><div style="margin-top:10px"><a class="btn" href="${esc(dl)}">Download MP4</a></div>`; E.loadLibrary().catch(() => {}); return; }
      if (j.status === "failed") throw new Error(j.error || j.message); }
  } catch (e) { $("exportBody").innerHTML = `<div class="notice bad">${esc(e.message)}</div>`; $("exportGo").disabled = false; }
};

/* ---------- glue ---------- */
function renderAll() { renderTimeline(); renderInspector(); seek(E.t); }
S.editor.init = async () => { $("projSize").value = P().width + "x" + P().height; $("projFps").value = P().fps; try { await E.loadLibrary(); } catch (e) { S.toast(e.message, "bad"); } renderAll(); };
addEventListener("resize", () => renderTimeline());
renderAll();
})();
