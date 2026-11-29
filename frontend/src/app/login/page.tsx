"use client";

import { Suspense, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Form, FieldError } from "@/components/Form";
import { login, safeRedirectPath } from "@/lib/auth";
import { ShieldCheck, ArrowRight, Loader2, AlertCircle } from "lucide-react";

const ENDED_NOTICES: Record<string, string> = {
    password: "Your password was changed and every session ended. Sign in with your new password.",
    everywhere: "You were signed out on every device. Sign in again to continue.",
};

function LoginPageForm() {
    const router = useRouter();
    const searchParams = useSearchParams();
    const redirectUrl = safeRedirectPath(searchParams.get("redirect"));
    // Why the user was signed out (the account page sends a code, never text: a link can't put words on this page)
    const ended = ENDED_NOTICES[searchParams.get("ended") ?? ""];

    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setError(null);
        setLoading(true);

        try {
            // The session is kept in httpOnly cookies by /api/auth/login; no token reaches this page
            await login(email, password);
            router.push(redirectUrl);
        } catch (err: any) {
            setError(err.message || "Authentication failed. Please try again.");
        } finally {
            setLoading(false);
        }
    };

    return (
        <div className="flex min-h-full items-center justify-center bg-background px-4 py-12 text-foreground">
            <div className="w-full max-w-md space-y-8 rounded-2xl border border-line bg-surface p-8 shadow-[0_20px_50px_-30px_rgba(59,29,69,0.45)]">
                <div className="text-center">
                    <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-note text-accent">
                        <ShieldCheck className="h-7 w-7" aria-hidden />
                    </div>
                    <h1 className="mt-5 font-display text-[32px] leading-tight font-semibold tracking-tight">Sign in to Pendu</h1>
                    <p className="mt-2 text-sm text-muted">
                        Answers to Canadian study and visa questions, from official IRCC pages
                    </p>
                </div>

                {ended && !error && (
                    <div role="status" className="rounded-lg bg-ok-tint p-3 text-sm text-ok">{ended}</div>
                )}

                {error && (
                    <div role="alert" className="flex items-center gap-2 rounded-lg bg-danger-tint p-3 text-sm text-danger">
                        <AlertCircle className="h-5 w-5 shrink-0" aria-hidden />
                        <span>{error}</span>
                    </div>
                )}

                <Form className="mt-8 space-y-5" onSubmit={handleSubmit}>
                    <div>
                        <label htmlFor="email" className="block text-sm font-semibold">
                            Email address
                        </label>
                        <input
                            id="email"
                            name="email"
                            type="email"
                            autoComplete="email"
                            required
                            value={email}
                            onChange={(e) => setEmail(e.target.value)}
                            placeholder="you@example.com"
                            className="mt-1.5 w-full rounded-xl border border-line bg-surface px-4 py-3 text-[15px] text-foreground placeholder:text-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/25"
                        />
                        <FieldError name="email" />
                    </div>

                    <div>
                        <label htmlFor="password" className="block text-sm font-semibold">
                            Password
                        </label>
                        <input
                            id="password"
                            name="password"
                            type="password"
                            autoComplete="current-password"
                            required
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
                            placeholder="••••••••••••"
                            className="mt-1.5 w-full rounded-xl border border-line bg-surface px-4 py-3 text-[15px] text-foreground placeholder:text-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/25"
                        />
                        <FieldError name="password" />
                    </div>

                    <button
                        type="submit"
                        disabled={loading}
                        className="flex w-full items-center justify-center gap-2 rounded-full bg-accent px-4 py-3.5 text-sm font-bold text-accent-ink transition-colors hover:bg-accent-strong disabled:opacity-50"
                    >
                        {loading ? (
                            <>
                                <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                                Signing in…
                            </>
                        ) : (
                            <>
                                Sign in
                                <ArrowRight className="h-4 w-4" aria-hidden />
                            </>
                        )}
                    </button>
                </Form>

                <div className="text-center text-sm text-muted">
                    Don&apos;t have an account?{" "}
                    <Link
                        href={`/signup?redirect=${encodeURIComponent(redirectUrl)}`}
                        className="font-semibold text-accent underline decoration-accent/30 underline-offset-[3px] hover:decoration-accent"
                    >
                        Create an account
                    </Link>
                </div>
            </div>
        </div>
    );
}

// useSearchParams() requires a Suspense boundary for static prerendering (Next.js 15)
export default function LoginPage() {
    return (
        <Suspense fallback={null}>
            <LoginPageForm />
        </Suspense>
    );
}
