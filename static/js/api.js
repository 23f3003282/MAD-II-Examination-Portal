// Global store + a tiny fetch wrapper that attaches the auth token.
const store = Vue.reactive({
  token: localStorage.getItem("emp_token"),
  user: JSON.parse(localStorage.getItem("emp_user") || "null"),
  toasts: [],
});

function setSession(token, user) {
  store.token = token;
  store.user = user;
  if (token) {
    localStorage.setItem("emp_token", token);
    localStorage.setItem("emp_user", JSON.stringify(user));
  } else {
    localStorage.removeItem("emp_token");
    localStorage.removeItem("emp_user");
  }
}

function toast(message, type = "success") {
  const id = Date.now() + Math.random();
  store.toasts.push({ id, message, type });
  setTimeout(() => { store.toasts = store.toasts.filter(t => t.id !== id); }, 3500);
}

class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

async function api(path, { method = "GET", body } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (store.token) headers["Authorization"] = "Bearer " + store.token;  // JWT
  const res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && store.token) {
    setSession(null, null);
    window.location.hash = "#/login";
  }
  if (!res.ok) throw new ApiError(data.error || "Something went wrong", res.status);
  return data;
}

// Download a protected file (CSV export) using the token header.
async function downloadFile(path, filename) {
  const res = await fetch(path, { headers: { Authorization: "Bearer " + store.token } });
  if (!res.ok) return toast("Download failed", "danger");
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}

// Date helpers. Backend uses "YYYY-MM-DDTHH:MM" strings (same as <input type="datetime-local">).
const fmt = {
  dt(s) {
    if (!s) return "-";
    const d = new Date(s);
    return d.toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
  },
  time(s) { return s ? new Date(s).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "-"; },
  day(s) { return s ? new Date(s).toLocaleDateString("en-IN", { weekday: "short", day: "2-digit", month: "short" }) : "-"; },
  local(d) { // Date -> "YYYY-MM-DDTHH:MM"
    const p = n => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
  },
};
