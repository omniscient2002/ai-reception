import { NextRequest, NextResponse } from "next/server";

import { parseSession } from "@/lib/auth/cookies";

const PUBLIC_PATHS = new Set([
  "/login",
  "/signup",
  "/forgot-password",
  "/reset-password",
]);

const PUBLIC_PREFIXES = ["/api/auth", "/api/bff", "/_next", "/static", "/favicon.ico"];

function isPublic(pathname: string): boolean {
  if (PUBLIC_PATHS.has(pathname)) return true;
  return PUBLIC_PREFIXES.some((p) => pathname.startsWith(p));
}

export function middleware(request: NextRequest) {
  // Auth is only enforced in live mode; mock mode is an explicit dev/demo mode.
  if (process.env.NEXT_PUBLIC_API_MODE !== "live") {
    return NextResponse.next();
  }

  const { pathname } = request.nextUrl;
  if (isPublic(pathname)) return NextResponse.next();

  const session = parseSession(request.cookies.get("receptly_session")?.value);
  if (session) return NextResponse.next();

  const url = new URL("/login", request.url);
  url.searchParams.set("next", pathname);
  return NextResponse.redirect(url);
}

export const config = {
  matcher: [
    "/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp)$).*)",
  ],
};
