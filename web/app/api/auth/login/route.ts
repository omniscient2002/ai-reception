import { NextResponse } from "next/server";

import { SESSION_COOKIE, serializeSession } from "@/lib/auth/cookies";

export async function POST(request: Request) {
  const body = (await request.json().catch(() => null)) as {
    type?: string;
    credential?: string;
  } | null;

  if (!body || (body.type !== "apikey" && body.type !== "bearer") || !body.credential?.trim()) {
    return NextResponse.json(
      { code: "VALIDATION_ERROR", title: "A valid credential is required" },
      { status: 422 },
    );
  }

  const session = serializeSession({
    type: body.type,
    credential: body.credential.trim(),
  });

  const isProd = process.env.NEXT_PUBLIC_ENV === "production";
  const response = NextResponse.json({ ok: true });
  response.cookies.set(SESSION_COOKIE, session, {
    httpOnly: true,
    secure: isProd,
    sameSite: "lax",
    path: "/",
    maxAge: 60 * 60 * 24 * 30,
  });
  return response;
}
