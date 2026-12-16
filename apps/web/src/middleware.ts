import { NextResponse, type NextRequest } from "next/server";
import { sessionCookieName } from "@/lib/auth/cookies";

/**
 * Coarse gate only: redirects unauthenticated page requests to /login based on cookie *presence*.
 * It does not validate the token — the API is the real authority and answers 401 when it is invalid/expired.
 */
export function middleware(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  const hasSession = Boolean(req.cookies.get(sessionCookieName())?.value);

  if (pathname === "/login") {
    return hasSession && !req.nextUrl.searchParams.has("error") && !req.nextUrl.searchParams.has("expired") ? NextResponse.redirect(new URL("/", req.url)) : NextResponse.next();
  }
  if (hasSession) return NextResponse.next();

  const target = new URL("/login", req.url);
  if (pathname !== "/") target.searchParams.set("next", `${pathname}${search}`);
  return NextResponse.redirect(target);
}

export const config = {
  // Everything except Next internals, static assets and the auth/proxy route handlers (which answer 401/404 themselves).
  matcher: ["/((?!api/|_next/|favicon.ico|icon.svg|robots.txt).*)"],
};
