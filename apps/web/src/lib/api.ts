import "server-only";

// Appel serveur → API. Le navigateur ne contacte jamais l'API directement à ce stade.
const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

export type Health = { status: "ok"; sim_core_version: string };

export async function getHealth(): Promise<Health | null> {
  try {
    const response = await fetch(`${API_URL}/api/health`, {
      signal: AbortSignal.timeout(3000),
    });
    if (!response.ok) return null;
    return (await response.json()) as Health;
  } catch {
    return null;
  }
}
