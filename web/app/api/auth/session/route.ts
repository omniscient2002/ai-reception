import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { defaultRoleFor, parseSession } from "@/lib/auth/cookies";

export async function GET() {
  const store = await cookies();
  const raw = store.get("receptly_session")?.value;
  const session = parseSession(raw);

  if (!session) {
    return NextResponse.json({ authenticated: false, role: null });
  }

  return NextResponse.json({
    authenticated: true,
    authType: session.type,
    role: defaultRoleFor(session.type),
  });
}
