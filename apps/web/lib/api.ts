import type { components } from "./generated";

export type Account = components["schemas"]["Account"];
export type Job = components["schemas"]["JobView"];
export type JobPage = components["schemas"]["JobPage"];
export type JobCreated = components["schemas"]["JobCreated"];
export type JobEvent = components["schemas"]["EventView"];
export type JarReport = components["schemas"]["CompatibilityReport"];
export type SourceReport = components["schemas"]["SourceCompatibilityReport"];
export type Report = JarReport | SourceReport;
export type Lookup = components["schemas"]["Lookup"];
export type DependencyLookup = components["schemas"]["DependencyLookup"];

export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, { ...init, cache: "no-store", credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "The connection was interrupted. Try again.");
  }
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new ApiError(response.status, error?.message ?? "The request could not be completed.", error?.code);
  }
  return response.status === 204 || response.headers.get("content-length") === "0" ? undefined as T : await response.json();
}

export function message(error: unknown) {
  return error instanceof Error ? error.message : "The request could not be completed.";
}
