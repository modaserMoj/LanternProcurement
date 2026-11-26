let currentUserId: number | null = (() => {
  try {
    const v = localStorage.getItem("uid");
    return v ? Number(v) : null;
  } catch {
    return null;
  }
})();

export function getUserId() {
  return currentUserId;
}

export function setUserId(id: number) {
  currentUserId = id;
  try {
    localStorage.setItem("uid", String(id));
  } catch {
    /* per-viewer convenience only */
  }
}

function headers(init?: HeadersInit, json = false) {
  const h = new Headers(init);
  if (currentUserId) h.set("X-User-Id", String(currentUserId));
  if (json) h.set("Content-Type", "application/json");
  return h;
}

export async function api<T = any>(path: string, opts: RequestInit = {}): Promise<T> {
  const isForm = opts.body instanceof FormData;
  const res = await fetch("/api" + path, { ...opts, headers: headers(opts.headers, !!opts.body && !isForm) });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* keep status text */
    }
    throw new Error(msg);
  }
  return res.json();
}

export const post = <T = any>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body instanceof FormData ? body : JSON.stringify(body ?? {}) });
export const patch = <T = any>(path: string, body: unknown) => api<T>(path, { method: "PATCH", body: JSON.stringify(body) });
export const put = <T = any>(path: string, body: unknown) => api<T>(path, { method: "PUT", body: JSON.stringify(body) });

export async function download(path: string, fallbackName: string) {
  const res = await fetch("/api" + path, { headers: headers() });
  if (!res.ok) throw new Error(res.statusText);
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") || "";
  const m = cd.match(/filename="?([^"]+)"?/);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = m ? m[1] : fallbackName;
  a.click();
  URL.revokeObjectURL(a.href);
}
