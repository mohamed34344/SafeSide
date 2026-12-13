// Thin client for the SafeSide API. Same-origin (/api is proxied), cookies are httpOnly.
export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method,
      credentials: "include",
      headers: { "Content-Type": "application/json", "X-SafeSide": "1" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "تعذر الاتصال بالخادم. تحقق من الإنترنت وحاول مرة أخرى.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = typeof data?.detail === "string" ? data.detail : "حدث خطأ، حاول مرة أخرى.";
    throw new ApiError(res.status, msg);
  }
  return data as T;
}

export const api = {
  get: <T = any>(p: string) => request<T>("GET", p),
  post: <T = any>(p: string, b?: unknown) => request<T>("POST", p, b ?? {}),
  patch: <T = any>(p: string, b?: unknown) => request<T>("PATCH", p, b ?? {}),
  del: <T = any>(p: string) => request<T>("DELETE", p),
};

export type Option = { value: string; label: string; group?: string; group_label?: string };
export type Question = {
  id: string; kind: "single" | "multi" | "number" | "text"; text: string; help?: string | null;
  options: Option[]; optional?: boolean; min?: number | null; max?: number | null;
  default?: string[]; previous?: any;
};
export type Alert = { id: string; level: "emergency" | "urgent"; symptom_ar: string; message_ar: string; source_name: string; source_url: string };
export type AssessmentView = {
  id: string; status: "in_progress" | "completed"; question?: Question;
  progress: { answered: number; remaining: number; percent: number };
  alerts: Alert[]; active_alerts: Alert[]; can_back: boolean;
};
