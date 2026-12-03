/* core: namespace, helpers, API client, auth, navigation, toasts */
window.S = window.S || {};
S.$ = id => document.getElementById(id);
S.esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
S.store = {
  get(k, session) { try { return (session ? sessionStorage : localStorage).getItem(k) || ""; } catch { return ""; } },
  set(k, v, session) { try { (session ? sessionStorage : localStorage).setItem(k, v); } catch {} },
  del(k, session) { try { (session ? sessionStorage : localStorage).removeItem(k); } catch {} }
};
S.fmtTime = t => { t = Math.max(0, t); const m = Math.floor(t / 60), s = t - m * 60; return String(m).padStart(2, "0") + ":" + s.toFixed(1).padStart(4, "0"); };
S.toast = (msg, kind) => { const t = S.$("toast"); t.textContent = msg; t.className = kind || ""; t.style.display = "block"; clearTimeout(S.toast.h); S.toast.h = setTimeout(() => t.style.display = "none", 5500); };

S.api = {
  base: S.store.get("studio.url"),
  token: S.store.get("studio.token", true),
  online: true,
  urlCache: {},
  async raw(path, opts = {}) {
    if (!this.base) throw new Error("Enter the backend URL first.");
    const headers = { ...(opts.headers || {}) };
    if (this.token) headers.Authorization = "Bearer " + this.token;
    let r;
    try { r = await fetch(this.base + path, { ...opts, headers }); }
    catch (e) { this.setOnline(false); throw new Error("Cannot reach the backend. The Kaggle session or tunnel may have stopped."); }
    this.setOnline(true);
    return r;
  },
  async json(path, opts = {}) {
    const r = await this.raw(path, opts);
    const j = await r.json().catch(() => ({}));
    if (r.status === 401 && this.token) { S.auth.expired(); }
    if (!r.ok) { const e = new Error(typeof j.detail === "string" ? j.detail : (Array.isArray(j.detail) ? j.detail.map(d => d.msg).join("; ") : r.statusText)); e.status = r.status; e.code = j.code; e.retry = r.headers.get("retry-after"); throw e; }
    return j;
  },
  post(path, body) { return this.json(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }); },
  setOnline(v) {
    if (v === this.online) return; this.online = v;
    S.$("netbanner").classList.toggle("show", !v);
    S.$("netmsg").textContent = v ? "" : "Cannot reach the backend. If you restarted Kaggle, the tunnel URL changed.";
    if (!v) S.setConn("bad", "Backend unreachable");
  },
  /* signed URLs for <video>/<img>/<a download>, cached until close to expiry */
  async sign(names) {
    const now = Date.now() / 1000, need = names.filter(n => n && !(this.urlCache[n] && this.urlCache[n].exp - 120 > now));
    if (need.length) {
      const r = await this.post("/api/media/sign", { names: need.slice(0, 120) });
      for (const [n, u] of Object.entries(r.urls)) this.urlCache[n] = { url: this.base + u, exp: Number(/exp=(\d+)/.exec(u)[1]) };
    }
    return names.map(n => this.urlCache[n] ? this.urlCache[n].url : null);
  },
  async url(name) { return (await this.sign([name]))[0]; },
  async downloadUrl(name) { const u = await this.url(name); return u ? u + "&dl=1" : null; }
};

S.setConn = (kind, text) => { const c = S.$("connection"); c.textContent = text; c.className = "badge " + (kind || ""); const s = S.$("sysbadge"); s.textContent = kind === "good" ? "Online" : "Offline"; s.className = "badge plain " + (kind || ""); };

/* ---- auth ---- */
S.auth = {
  showLogin(msg, kind) { S.$("login").classList.remove("hidden"); S.$("loginUrl").value = S.api.base || S.$("loginUrl").value; S.$("loginMsg").innerHTML = msg ? `<span class="${kind === "ok" ? "ok" : ""}" style="${kind === "ok" ? "" : "color:var(--bad)"}">${S.esc(msg)}</span>` : ""; setTimeout(() => S.$("loginPw").focus(), 50); },
  hideLogin() { S.$("login").classList.add("hidden"); S.$("loginPw").value = ""; },
  expired() { S.api.token = ""; S.store.del("studio.token", true); S.stopPolling && S.stopPolling(); S.setConn("bad", "Signed out"); this.showLogin("Your session expired. Please sign in again."); },
  async login(url, password) {
    url = url.trim().replace(/\/+$/, "");
    if (!/^https?:\/\//i.test(url)) throw new Error("The backend URL must start with https://");
    const prev = S.api.base; S.api.base = url;
    try { const r = await S.api.json("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password }) }); S.api.token = r.token; }
    catch (e) { S.api.base = prev; if (e.status === 429) e.message = `Too many attempts. Try again in ${e.retry || 300} seconds.`; throw e; }
    S.store.set("studio.url", url); S.store.set("studio.token", S.api.token, true);
  },
  async logout() { try { await S.api.post("/api/auth/logout"); } catch {} S.api.token = ""; S.store.del("studio.token", true); S.stopPolling && S.stopPolling(); S.setConn("", "Signed out"); this.showLogin(""); }
};
S.fetchTunnelUrl = async () => { try { const r = await fetch("tunnel-config.json?t=" + Date.now(), { cache: "no-store" }); const j = r.ok ? await r.json() : {}; return (j.api_url || "").replace(/\/+$/, ""); } catch { return ""; } };

/* ---- navigation / theme ---- */
S.TITLES = { dashboard: "Dashboard", create: "Create video", editor: "Video editor", models: "Model library", jobs: "Jobs", settings: "Settings" };
S.go = view => {
  if (!S.TITLES[view]) view = "dashboard";
  document.body.dataset.view = view; S.$("title").textContent = S.TITLES[view];
  document.querySelectorAll("#nav button").forEach(b => b.classList.toggle("on", b.dataset.go === view));
  (view === "create" ? S.$("createMount") : S.$("slotCreate")).appendChild(S.$("createCard"));
  S.$("advanced").open = view === "create";
  history.replaceState(null, "", "#" + view); window.scrollTo(0, 0);
  S.onView && S.onView(view);
};
document.addEventListener("click", e => { const t = e.target.closest("[data-go]"); if (t) { e.preventDefault(); S.go(t.dataset.go); } });
S.setTheme = t => { document.documentElement.dataset.theme = t; S.store.set("studio.theme", t); };
S.setTheme(S.store.get("studio.theme") || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"));
S.$("theme").onclick = () => S.setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
