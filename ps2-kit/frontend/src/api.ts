// Thin client for the local backend. Every value shown in the UI comes from these responses.
export async function api<T = any>(path: string, init?: RequestInit): Promise<T> {
  // X-Demo-Client is required by the backend for state-changing requests (see demo_server.py).
  const res = await fetch(path, { headers: { "content-type": "application/json", "x-demo-client": "1" }, ...init });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}: ${await res.text()}`);
  return res.json() as Promise<T>;
}

export const LOCAL = ["localhost", "127.0.0.1"].includes(window.location.hostname);
export const LABEL = LOCAL
  ? "Locally simulated buyer. Not an external model. Local evidence verifier, not TraceWare."
  : "Simulated buyer. Not an external AI model.";

// A short message for people; the raw status stays visible for debugging.
export function friendlyError(e: unknown): string {
  const raw = String(e);
  if (/404 Not Found/.test(raw) && /"Not Found"/.test(raw)) return "The backend does not offer this yet. Restart it with the latest demo_server.py.";
  if (/Failed to fetch|NetworkError|502|504|500 Internal Server Error: *$/.test(raw)) return "Cannot reach the local backend. Is demo_server running?";
  if (/422 Unprocessable/.test(raw)) return "That input was not accepted: a price or quantity is outside the allowed range, or the message is too long.";
  if (/unknown or expired session/.test(raw)) return "The server no longer has this negotiation (it may have restarted). Press New negotiation.";
  return raw.replace(/^Error: /, "");
}
