/**
 * CardFlow API client — cookie session, same-origin /api/v1
 */
const CF = (() => {
  const API = "/api/v1";

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function inr(amount) {
    const n = Number(amount || 0);
    return "₹" + n.toLocaleString("en-IN", { maximumFractionDigits: 2 });
  }

  async function request(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (options.body && !(options.body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
    }
    const res = await fetch(API + path, {
      credentials: "include",
      ...options,
      headers,
      body: options.body && !(options.body instanceof FormData)
        ? JSON.stringify(options.body)
        : options.body,
    });
    if (res.status === 204) return null;
    let data = null;
    const text = await res.text();
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = { detail: text };
      }
    }
    if (!res.ok) {
      const detail = data && data.detail;
      const message = Array.isArray(detail)
        ? detail.map((d) => d.msg || JSON.stringify(d)).join("; ")
        : detail || res.statusText;
      const err = new Error(message);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  async function me() {
    try {
      return await request("/auth/me");
    } catch (err) {
      if (err.status === 401) {
        try {
          return await request("/auth/refresh", { method: "POST" });
        } catch {
          return null;
        }
      }
      throw err;
    }
  }

  async function requireAuth() {
    const user = await me();
    if (!user) {
      window.location.replace("form.html");
      return null;
    }
    return user;
  }

  function connectLive(onEvent) {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/api/v1/ws/live`);
    ws.onmessage = (evt) => {
      try {
        onEvent(JSON.parse(evt.data));
      } catch {
        /* ignore malformed frames */
      }
    };
    return ws;
  }

  return {
    escapeHtml,
    inr,
    request,
    me,
    requireAuth,
    connectLive,
    register: (body) => request("/auth/register", { method: "POST", body }),
    login: (body) => request("/auth/login", { method: "POST", body }),
    logout: () => request("/auth/logout", { method: "POST" }),
    dashboard: () => request("/dashboard/summary"),
    analytics: () => request("/dashboard/analytics"),
    cards: () => request("/cards"),
    addCard: (body) => request("/cards", { method: "POST", body }),
    freezeCard: (id) => request(`/cards/${id}/freeze`, { method: "POST" }),
    transactions: (cardId) => request("/transactions" + (cardId ? `?card_id=${cardId}` : "")),
    addTransaction: (body) => request("/transactions", { method: "POST", body }),
    pay: (body) => request("/payments", { method: "POST", body }),
    receipt: (id) => request(`/payments/${id}`),
    notifications: () => request("/notifications"),
    updateProfile: (body) => request("/users/me", { method: "PATCH", body }),
  };
})();
