import { NextRequest, NextResponse } from "next/server";
import {
    ACCESS_COOKIE,
    backendHeaders,
    callBackend,
    clearSessionCookies,
    isRefusal,
    refreshSession,
    secondsUntilExpiry,
    sessionUnavailable,
    setSessionCookies,
} from "@/lib/server/session";

function signedOut(request: NextRequest): NextResponse {
    const response = NextResponse.json({ user: null }, { status: 401 });
    clearSessionCookies(request, response);
    return response;
}

/**
 * The signed-in user, renewing an expired access token if the refresh cookie allows. 401 (cookies cleared) only
 * when the backend refuses the session; 503 (cookies kept) when it couldn't be asked.
 */
export async function GET(request: NextRequest) {
    let access = request.cookies.get(ACCESS_COOKIE)?.value;
    let renewed = null;
    if (!access || secondsUntilExpiry(access) < 5) {
        const result = await refreshSession(request);
        if (result === "unavailable") return sessionUnavailable();
        renewed = result;
        access = renewed?.access_token;
    }
    if (!access) return signedOut(request);
    const { status, body } = await callBackend("/api/v1/auth/me", {
        method: "GET",
        headers: backendHeaders(request, { Authorization: `Bearer ${access}` }),
    });
    if (isRefusal(status)) return signedOut(request);
    // Refresh tokens are single-use: renewed ones must reach the browser even when the user couldn't be loaded
    const response = status === 200 ? NextResponse.json({ user: body }) : sessionUnavailable();
    if (renewed) setSessionCookies(request, response, renewed);
    return response;
}
