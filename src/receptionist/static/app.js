(function () {
  "use strict";

  const API = "/v1/admin";
  const loginEl = document.getElementById("login");
  const appEl = document.getElementById("app");

  let authMode = "apikey";

  function authHeaders() {
    const secret = sessionStorage.getItem("secret");
    const mode = sessionStorage.getItem("authMode") || "apikey";
    if (!secret) return {};
    if (mode === "jwt") return { Authorization: "Bearer " + secret };
    return { "X-Admin-Key": secret };
  }

  function showLogin() {
    loginEl.classList.remove("hidden");
    appEl.classList.add("hidden");
    sessionStorage.removeItem("secret");
  }

  async function api(path, opts) {
    opts = opts || {};
    opts.headers = Object.assign({}, authHeaders(), opts.headers || {});
    const res = await fetch(API + path, opts);
    if (res.status === 401) {
      showLogin();
      throw new Error("unauthorized");
    }
    if (!res.ok) {
      let detail = res.statusText;
      try { detail = (await res.json()).title || detail; } catch (_) {}
      throw new Error(detail);
    }
    return res.json();
  }

  function el(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
    ));
  }

  function fmtIst(iso) {
    if (!iso) return "—";
    return new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" });
  }

  // --- login ---
  document.querySelectorAll('input[name="auth-mode"]').forEach((r) => {
    r.addEventListener("change", () => {
      authMode = r.value;
      el("secret-label").textContent = authMode === "jwt" ? "JWT access token" : "Admin API key";
    });
  });

  el("login-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const secret = el("secret").value.trim();
    if (!secret) return;
    sessionStorage.setItem("secret", secret);
    sessionStorage.setItem("authMode", authMode);
    try {
      await api("/appointments?limit=1");
      loginEl.classList.add("hidden");
      appEl.classList.remove("hidden");
      el("login-error").classList.add("hidden");
      refreshAll();
    } catch (err) {
      sessionStorage.removeItem("secret");
      const e = el("login-error");
      e.textContent = "Sign in failed: " + (err.message || "check credentials");
      e.classList.remove("hidden");
    }
  });

  el("logout").addEventListener("click", showLogin);

  // --- tabs ---
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
      el("tab-" + btn.dataset.tab).classList.remove("hidden");
    });
  });

  // --- appointments ---
  async function loadAppointments() {
    const data = await api("/appointments");
    el("appointments-body").innerHTML = data.items.map((a) => (
      "<tr><td>" + esc(fmtIst(a.start_at)) + "</td>" +
      "<td><span class='pill " + esc(a.status.toLowerCase()) + "'>" + esc(a.status) + "</span></td>" +
      "<td>" + esc(a.confirmation_code || "—") + "</td>" +
      (a.status === "CONFIRMED"
        ? "<td><button class='danger' data-cancel='" + esc(a.id) + "'>Cancel</button></td>"
        : "<td></td>") +
      "</tr>"
    )).join("") || "<tr><td colspan='4'>No appointments</td></tr>";

    el("appointments-body").querySelectorAll("[data-cancel]").forEach((b) => {
      b.addEventListener("click", async () => {
        if (!confirm("Cancel this appointment?")) return;
        await api("/appointments/" + b.dataset.cancel + "/cancel", { method: "POST" });
        loadAppointments();
      });
    });
  }

  // --- calls ---
  async function loadCalls() {
    const data = await api("/calls");
    el("calls-body").innerHTML = data.items.map((c) => (
      "<tr><td>" + esc(c.id.slice(0, 8)) + "</td>" +
      "<td><span class='pill " + esc(c.status.toLowerCase()) + "'>" + esc(c.status) + "</span></td>" +
      "<td><button class='secondary' data-call='" + esc(c.id) + "'>Transcript</button></td></tr>"
    )).join("") || "<tr><td colspan='3'>No calls</td></tr>";

    el("calls-body").querySelectorAll("[data-call]").forEach((b) => {
      b.addEventListener("click", async () => {
        const call = await api("/calls/" + b.dataset.call);
        const t = el("transcript");
        t.textContent = call.transcript || "(no transcript)";
        t.classList.remove("hidden");
      });
    });
  }

  // --- customers ---
  async function loadCustomers(phone) {
    const q = phone ? "?phone=" + encodeURIComponent(phone) : "";
    const data = await api("/customers" + q);
    el("customers-body").innerHTML = data.items.map((c) => (
      "<tr><td>" + esc(c.name) + "</td><td>" + esc(c.phone_e164) + "</td></tr>"
    )).join("") || "<tr><td colspan='2'>No customers</td></tr>";
  }

  el("customer-search").addEventListener("submit", (ev) => {
    ev.preventDefault();
    loadCustomers(el("customer-phone").value.trim());
  });

  // --- usage ---
  async function loadUsage() {
    const data = await api("/usage/summary");
    el("usage-minutes").textContent = data.minutes;
    el("usage-messages").textContent = data.messages;
  }

  // --- tools ---
  async function loadTools() {
    const data = await api("/tool-executions");
    el("tools-body").innerHTML = data.items.map((t) => (
      "<tr><td>" + esc(t.tool_name) + "</td><td>" + esc(t.status) + "</td></tr>"
    )).join("") || "<tr><td colspan='2'>No executions</td></tr>";
  }

  function refreshAll() {
    loadAppointments().catch(() => {});
    loadCalls().catch(() => {});
    loadCustomers().catch(() => {});
    loadUsage().catch(() => {});
    loadTools().catch(() => {});
  }

  el("refresh-appointments").addEventListener("click", loadAppointments);
  el("refresh-calls").addEventListener("click", loadCalls);

  // restore session
  if (sessionStorage.getItem("secret")) {
    appEl.classList.remove("hidden");
    loginEl.classList.add("hidden");
    refreshAll();
  } else {
    showLogin();
  }
})();
