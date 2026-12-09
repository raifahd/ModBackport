import { randomUUID } from "node:crypto";
import type { NextRequest } from "next/server";

const resources = [
  /^auth\/(register|login|logout)$/,
  /^account$/,
  /^modrinth\/projects\/[A-Za-z0-9_-]{1,64}$/,
  /^modrinth\/modpack-files$/,
  /^inspections(?:\/[a-f0-9-]{36}(?:\/(?:events|report|candidate|game-test|recovered-source))?)?$/,
  /^inspections\/[a-f0-9-]{36}\/recovered-source\/analysis$/,
  /^inspections\/[a-f0-9-]{36}\/source(?:\/(?:build|adapt|adapted))?$/,
  /^inspections\/[a-f0-9-]{36}\/dependencies\/[a-z][a-z0-9_]{1,63}$/,
  /^uploads\/[a-f0-9-]{36}$/,
];

async function proxy(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const path = (await context.params).path.join("/");
  if (!resources.some((resource) => resource.test(path))) {
    return Response.json({ code: "not_found", message: "The requested resource was not found.", request_id: randomUUID() }, { status: 404 });
  }
  const headers = new Headers();
  for (const key of ["content-type", "content-length", "cookie", "origin"]) {
    const value = request.headers.get(key);
    if (value) headers.set(key, value);
  }
  const options: RequestInit & { duplex: "half" } = {
    method: request.method,
    headers,
    body: request.body,
    duplex: "half",
    redirect: "manual",
    cache: "no-store",
    signal: AbortSignal.any([request.signal, AbortSignal.timeout(45_000)]),
  };
  try {
    const base = process.env.API_ORIGIN ?? "http://localhost:8000";
    const response = await fetch(new URL(`/v1/${path}${request.nextUrl.search}`, base), options);
    const returned = new Headers({ "Cache-Control": "no-store" });
    for (const key of ["content-type", "content-disposition", "x-content-type-options", "retry-after", "x-request-id"]) {
      const value = response.headers.get(key);
      if (value) returned.set(key, value);
    }
    for (const cookie of response.headers.getSetCookie()) returned.append("Set-Cookie", cookie);
    return new Response(response.body, { status: response.status, headers: returned });
  } catch {
    return Response.json({ code: "api_unavailable", message: "The service is temporarily unavailable.", request_id: randomUUID() }, { status: 503 });
  }
}

export { proxy as GET, proxy as POST, proxy as DELETE };
