import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

import { authHeadersFor, parseSession } from "@/lib/auth/cookies";

const API_INTERNAL_URL = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

const FORWARDED_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"] as const;

async function proxy(req: NextRequest, path: string[]) {
  const store = await cookies();
  const session = parseSession(store.get("receptly_session")?.value);

  if (!session) {
    return NextResponse.json(
      { code: "UNAUTHORIZED", title: "Not authenticated" },
      { status: 401 },
    );
  }

  const upstreamUrl = `${API_INTERNAL_URL}/${path.join("/")}${req.nextUrl.search}`;
  const requestId = req.headers.get("x-request-id") ?? crypto.randomUUID();

  const headers: Record<string, string> = {
    ...authHeadersFor(session),
    "X-Request-ID": requestId,
    Accept: "application/json",
  };

  const contentType = req.headers.get("content-type");
  if (contentType) headers["Content-Type"] = contentType;

  const body =
    req.method === "GET" || req.method === "HEAD" || req.method === "DELETE"
      ? undefined
      : await req.text();

  const upstream = await fetch(upstreamUrl, {
    method: req.method,
    headers,
    body,
  });

  const responseContentType = upstream.headers.get("content-type") ?? "application/json";
  if (responseContentType.includes("text/event-stream")) {
    return new NextResponse(upstream.body, {
      status: upstream.status,
      headers: {
        "Content-Type": responseContentType,
        "Cache-Control": "no-cache",
        "X-Request-ID": requestId,
      },
    });
  }

  const text = await upstream.text();
  return new NextResponse(text, {
    status: upstream.status,
    headers: {
      "Content-Type": responseContentType,
      "X-Request-ID": requestId,
    },
  });
}

export async function GET(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  return proxy(req, path);
}
export async function POST(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  return proxy(req, path);
}
export async function PUT(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  return proxy(req, path);
}
export async function PATCH(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  return proxy(req, path);
}
export async function DELETE(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  return proxy(req, path);
}

export { FORWARDED_METHODS };
