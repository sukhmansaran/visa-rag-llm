/**
 * Server-side session helpers for the /api/auth route handlers (M0.7). Never imported by page code.
 *
 * Tokens live only in httpOnly cookies, so page JavaScript cannot read them:
 *   pendu_at  access token, sent with every request (path /), injected as Authorization by middleware.ts
 *   pendu_rt  refresh token, sent only to /api/auth (path /api/auth)
 */

import { NextRequest, NextResponse } from "next/server";
import { ACCESS_COOKIE, CSRF_HEADER, CSRF_VALUE, REFRESH_COOKIE } from "@/lib/sessionCookies";

export { ACCESS_COOKIE, REFRESH_COOKIE };
const REFRESH_PATH = "/api/auth";

export const BACKEND_URL = (process.env.BACKEND_URL || "http://localhost:8000").replace(/\/$/, "");

export interface BackendTokens {
    access_token: string;
    refresh_token: string;
    user: Record<string, unknown>;
}

/** Seconds until the JWT's `exp` (no signature check: the backend verifies; this only sizes the cookie). */
export function secondsUntilExpiry(token: string): number {
    try {
        const payload = JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString("utf8"));
        return Math.max(0, Math.floor(payload.exp - Date.now() / 1000));
    } catch {
        return 0;
    }
}

/**
 * Secure (HTTPS-only) cookies when the request really arrived over HTTPS (directly or via a proxy's
 * x-forwarded-proto). A production build served over plain http (a local `next start`) would otherwise set
 * cookies the browser refuses to store. COOKIE_SECURE=true/false overrides.
 */
function isSecureRequest(request: NextRequest): boolean {
    if (process.env.COOKIE_SECURE) return process.env.COOKIE_SECURE === "true";
    const forwarded = request.headers.get("x-forwarded-proto")?.split(",")[0].trim();
    return (forwarded || request.nextUrl.protocol.replace(":", "")) === "https";
}

function cookieOptions(request: NextRequest, path: string, maxAge: number) {
    return {
        httpOnly: true,
        secure: isSecureRequest(request),
        sameSite: "lax" as const,
        path,
        maxAge,
    };
}

export function setSessionCookies(request: NextRequest, response: NextResponse, tokens: BackendTokens): void {
    response.cookies.set(ACCESS_COOKIE, tokens.access_token, cookieOptions(request, "/", secondsUntilExpiry(tokens.access_token)));
    response.cookies.set(REFRESH_COOKIE, tokens.refresh_token,
        cookieOptions(request, REFRESH_PATH, secondsUntilExpiry(tokens.refresh_token)));
}

export function clearSessionCookies(request: NextRequest, response: NextResponse): void {
    response.cookies.set(ACCESS_COOKIE, "", cookieOptions(request, "/", 0));
    response.cookies.set(REFRESH_COOKIE, "", cookieOptions(request, REFRESH_PATH, 0));
}

/**
 * CSRF guard for the state-changing /api/auth handlers (login, signup, refresh, logout).
 * A cross-site page can auto-submit a form here, and a `text/plain` form body can be shaped like JSON, so
 * without this check another site could log a visitor into the attacker's account (login CSRF; found in
 * the 2026-10-15 review). Our pages send the custom header and a JSON body; a cross-site form can send
 * neither without a CORS preflight. Returns a 403 response to send back, or null when the request is ok.
 */
export function rejectCrossSite(request: NextRequest, options: { jsonBody?: boolean } = {}): NextResponse | null {
    const csrfOk = request.headers.get(CSRF_HEADER) === CSRF_VALUE;
    // Handlers that read a body also require JSON, so a text/plain body is never parsed as credentials
    const jsonOk = !options.jsonBody || (request.headers.get("content-type") || "").toLowerCase().startsWith("application/json");
    if (csrfOk && jsonOk) return null;
    return NextResponse.json({ detail: "Request refused." }, { status: 403 });
}

/** Headers for calling the backend on the user's behalf, keeping the client address for rate limiting. */
export function backendHeaders(request: NextRequest, extra: Record<string, string> = {}): Record<string, string> {
    const headers: Record<string, string> = { "Content-Type": "application/json", ...extra };
    const forwarded = request.headers.get("x-forwarded-for");
    if (forwarded) headers["X-Forwarded-For"] = forwarded;
    return headers;
}

/** Call a backend auth endpoint and pass its JSON (minus tokens) and status through. */
/** The backend's status and JSON body; 503 when it can't be reached (stopped, restarting), never a throw. */
export async function callBackend(path: string, init: RequestInit): Promise<{ status: number; body: any }> {
    let response: Response;
    try {
        response = await fetch(`${BACKEND_URL}${path}`, { ...init, cache: "no-store" });
    } catch {
        return { status: 503, body: { detail: "Pendu's server isn't reachable right now. Please try again in a minute." } };
    }
    let body: any = null;
    try {
        body = await response.json();
    } catch {
        body = null;
    }
    return { status: response.status, body };
}

/**
 * Whether a backend answer means "this session is over": the backend judged the request itself (a refused token
 * 401, an inactive account 403, a deleted one 404...). A server error, a timeout (408), a rate limit (429) or the
 * backend restarting says nothing about the session, which must survive it: clearing the cookies then signed people
 * out because the backend was briefly busy.
 */
export function isRefusal(status: number): boolean {
    return status >= 400 && status < 500 && status !== 408 && status !== 429;
}

/**
 * New tokens from the refresh cookie; null if there is no cookie or the backend refuses it; "unavailable" if the
 * backend couldn't answer (the session may still be good: keep its cookies).
 */
export async function refreshSession(request: NextRequest): Promise<BackendTokens | null | "unavailable"> {
    const refresh = request.cookies.get(REFRESH_COOKIE)?.value;
    if (!refresh) return null;
    const { status, body } = await callBackend("/api/v1/auth/refresh", {
        method: "POST",
        headers: backendHeaders(request),
        body: JSON.stringify({ refresh_token: refresh }),
    });
    if (status === 200 && body?.access_token) return body;
    return isRefusal(status) ? null : "unavailable";
}

/** The answer when the backend couldn't confirm the session: try again later, and the cookies stay. */
export function sessionUnavailable(): NextResponse {
    return NextResponse.json({ user: null, unavailable: true }, { status: 503 });
}

/** A response for the browser: the user, never the tokens. */
export function sessionResponse(request: NextRequest, tokens: BackendTokens, status = 200): NextResponse {
    const response = NextResponse.json({ user: tokens.user }, { status });
    setSessionCookies(request, response, tokens);
    return response;
}
