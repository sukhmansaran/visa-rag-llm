"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { isAuthenticated } from "@/lib/auth";

/**
 * The landing page's account links. Signed in: the way back into Pendu, not "Sign in". Nothing is shown until this
 * device's sign-in is read, so neither version flashes.
 */
export function LandingAccountNav() {
    const [signedIn, setSignedIn] = useState<boolean | null>(null);
    useEffect(() => setSignedIn(isAuthenticated()), []);

    return (
        <nav aria-label="Account" className="flex items-center gap-2 text-sm font-semibold min-h-10">
            {signedIn === true && (
                <Link href="/dashboard" className="min-h-10 inline-flex items-center px-4 rounded-full border border-white/30 hover:border-hi">
                    Go to your dashboard
                </Link>
            )}
            {signedIn === false && (
                <>
                    <Link href="/login" className="min-h-10 inline-flex items-center px-3 rounded-full hover:bg-white/10">Sign in</Link>
                    <Link href="/signup" className="min-h-10 inline-flex items-center px-4 rounded-full border border-white/30 hover:border-hi">
                        Create account
                    </Link>
                </>
            )}
        </nav>
    );
}
