/* Boot, polling, login wiring */
(() => {
const $ = S.$;
let timer = null;
S.stopPolling = () => { clearInterval(timer); timer = null; };
function startPolling() { S.stopPolling(); const tick = () => S.refreshStatus().catch(() => {}); tick(); timer = setInterval(tick, 5000); }
S.onView = v => {
  if (v === "jobs") S.loadJobs().catch(() => {});
  if (v === "models" || v === "create" || v === "dashboard") S.loadModels && S.loadModels().catch(() => {});
  if (v === "editor") S.editor.init();
  if (v === "settings") { $("setUrl").value = S.api.base; $("sessionInfo").textContent = S.api.token ? "Signed in. Sessions last 12 hours." : "Not signed in."; }
};
async function enter() {
  S.auth.hideLogin(); S.setConn("good", "Connected"); startPolling();
  try { await S.loadModels(); } catch (e) { S.toast(e.message, "bad"); }
  S.go((location.hash || "#dashboard").slice(1));
}
$("loginForm").onsubmit = async e => {
  e.preventDefault(); const b = $("loginForm").querySelector("button[type=submit]"); if (b) b.disabled = true; $("loginMsg").textContent = "Signing in…";
  try { await S.auth.login($("loginUrl").value, $("loginPw").value); await enter(); }
  catch (err) { S.auth.showLogin(err.message || "Sign-in failed."); }
  finally { if (b) b.disabled = false; }
};
$("refreshUrl").onclick = async e => { e.preventDefault(); const u = await S.fetchTunnelUrl(); if (u) { $("loginUrl").value = u; $("loginMsg").textContent = "Found the latest URL."; } else $("loginMsg").textContent = "No URL published yet. Paste the one printed by the Kaggle notebook."; };
async function latest() { const u = await S.fetchTunnelUrl(); if (!u) return S.toast("No URL published yet."); $("setUrl").value = u; $("loginUrl").value = u; S.toast("Latest URL loaded. Click Apply to sign in.", "good"); }
$("setLatest").onclick = latest;
$("netfix").onclick = async () => { const u = await S.fetchTunnelUrl(); if (u && u !== S.api.base) { S.api.base = u; S.store.set("studio.url", u); S.auth.showLogin("The backend moved to a new URL. Please sign in again.", "ok"); } else S.toast("No new URL found. Is the Kaggle notebook still running?"); };
$("setApply").onclick = () => { S.api.token = ""; S.auth.showLogin("Sign in to the new URL.", "ok"); $("loginUrl").value = $("setUrl").value; };
$("setLogout").onclick = $("logout").onclick = () => S.auth.logout();
addEventListener("hashchange", () => S.api.token && S.go(location.hash.slice(1)));

(async function boot() {
  let url = S.store.get("studio.url") || ""; const fresh = await S.fetchTunnelUrl();
  if (fresh && fresh !== url) { url = fresh; S.store.set("studio.url", url); }
  S.api.base = url; $("loginUrl").value = url;
  const tok = S.store.get("studio.token", true);
  if (tok && url) { S.api.token = tok; try { const r = await S.api.raw("/api/auth/session"); if (r.ok) return enter(); } catch {} S.api.token = ""; S.store.del("studio.token", true); }
  S.setConn("", "Signed out"); S.auth.showLogin(url ? "" : "Paste the backend URL from the Kaggle notebook, then enter your password.");
})();
})();
