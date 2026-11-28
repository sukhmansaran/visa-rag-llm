import { NextRequest, NextResponse } from "next/server";
import {
    clearSessionCookies,
    refreshSession,
    rejectCrossSite,
    sessionResponse,
    sessionUnavailable,
} from "@/lib/server/session";

/** Exchange the refresh cookie for new tokens (rotation: the old refresh token stops working). */
export async function POST(request: NextRequest) {
    const refused = rejectCrossSite(request);
    if (refused) return refused;
    const tokens = await refreshSession(request);
    // The backend couldn't answer: the session isn't over, so its cookies stay
    if (tokens === "unavailable") return sessionUnavailable();
    if (!tokens) {
        const response = NextResponse.json({ detail: "Session expired." }, { status: 401 });
        clearSessionCookies(request, response);
        return response;
    }
    return sessionResponse(request, tokens);
}
