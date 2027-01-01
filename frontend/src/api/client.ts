export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

const TOKEN_KEY = "returnsense_token";
const USER_KEY = "returnsense_user";

export type UserRole = "analyst" | "approver" | string;

export interface AuthUser {
  email: string;
  full_name: string;
  role: UserRole;
}

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function getStoredUser(): AuthUser | null {
  try {
    const raw = localStorage.getItem(USER_KEY);
    if (!raw) return null;
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export function saveSession(token: string, user: AuthUser): void {
  try {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  } catch {
    /* ignore storage errors in restricted contexts */
  }
}

export function clearSession(): void {
  try {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  } catch {
    /* ignore */
  }
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getToken();
  const isFormEncoded =
    typeof options.body === "string" &&
    options.headers &&
    (options.headers as Record<string, string>)["Content-Type"] ===
      "application/x-www-form-urlencoded";

  const headers: Record<string, string> = {
    ...(isFormEncoded ? {} : { "Content-Type": "application/json" }),
    ...(options.headers as Record<string, string> | undefined),
  };

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers,
    });
  } catch {
    throw new ApiError("Could not reach the server. Check your connection.", 0);
  }

  const isAuthEndpoint = path === "/auth/token" || path === "/auth/login";
  if (res.status === 401 && !isAuthEndpoint) {
    clearSession();
    if (window.location.pathname !== "/login") {
      window.location.href = "/login";
    }
    throw new ApiError("Your session has expired. Please sign in again.", 401);
  }

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      detail = data.detail || data.error || detail;
    } catch {
      /* ignore non-JSON body */
    }
    throw new ApiError(String(detail), res.status);
  }

  return res.json() as Promise<T>;
}

/** OAuth2 password login via POST /auth/token (application/x-www-form-urlencoded). */
export async function loginWithToken(
  email: string,
  password: string
): Promise<{ access_token: string; user: AuthUser }> {
  const body = new URLSearchParams({
    username: email.trim(),
    password,
  }).toString();

  const tokenRes = await apiFetch<{
    access_token: string;
    token_type: string;
    role: string;
    email: string;
    full_name: string;
  }>("/auth/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body,
  });

  const initialUser: AuthUser = {
    email: tokenRes.email || email.trim(),
    full_name: tokenRes.full_name || tokenRes.email || email.trim(),
    role: tokenRes.role,
  };
  saveSession(tokenRes.access_token, initialUser);

  // Confirm active role & identity against GET /auth/me
  try {
    const me = await apiFetch<{
      email: string;
      role: string;
      full_name?: string | null;
    }>("/auth/me");
    const verifiedUser: AuthUser = {
      email: me.email || initialUser.email,
      full_name: me.full_name || initialUser.full_name,
      role: me.role || initialUser.role,
    };
    saveSession(tokenRes.access_token, verifiedUser);
    return { access_token: tokenRes.access_token, user: verifiedUser };
  } catch {
    return { access_token: tokenRes.access_token, user: initialUser };
  }
}

export function fmtPct(val: number | null | undefined, digits = 1): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `${(val * 100).toFixed(digits)}%`;
}

export function fmtNum(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return val.toLocaleString();
}

export function fmtLabel(slug: string | null | undefined): string {
  if (!slug) return "Unknown";
  return slug
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function fmtDateTimeMono(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(
    d.getHours()
  )}:${pad(d.getMinutes())}`;
}
