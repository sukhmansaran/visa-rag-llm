"use client";

import { Suspense, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Form, FieldError } from "@/components/Form";
import { safeRedirectPath, signup } from "@/lib/auth";
import { UserPlus, ArrowRight, Loader2, AlertCircle } from "lucide-react";

function SignupPageForm() {
    const router = useRouter();
    const searchParams = useSearchParams();
    const redirectUrl = safeRedirectPath(searchParams.get("redirect"));

    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [confirmPassword, setConfirmPassword] = useState("");
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setError(null);

        if (password.length < 10 || !/[A-Za-z]/.test(password) || !/\d/.test(password)) {
            setError("Password must be at least 10 characters and include a letter and a number.");
            return;
        }

        if (password !== confirmPassword) {
            setError("Passwords do not match.");
            return;
        }

        setLoading(true);

        try {
            // The session is kept in httpOnly cookies by /api/auth/signup; no token reaches this page
            await signup(email, password);
            router.push(redirectUrl);
        } catch (err: any) {
            setError(err.message || "An error occurred while creating your account.");
        } finally {
            setLoading(false);
        }
    };

    return (
        <div className="flex min-h-full items-center justify-center bg-background px-4 py-12 text-foreground">
            <div className="w-full max-w-md space-y-8 rounded-2xl border border-line bg-surface p-8 shadow-[0_20px_50px_-30px_rgba(59,29,69,0.45)]">
                <div className="text-center">
                    <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-note text-accent">
                        <UserPlus className="h-7 w-7" aria-hidden />
                    </div>
                    <h1 className="mt-5 font-display text-[32px] leading-tight font-semibold tracking-tight">Create an account</h1>
                    <p className="mt-2 text-sm text-muted">
                        Free. Ask questions, check your study permit readiness and track your applications.
                    </p>
                </div>

                {error && (
                    <div role="alert" className="flex items-center gap-2 rounded-lg bg-danger-tint p-3 text-sm text-danger">
                        <AlertCircle className="h-5 w-5 shrink-0" aria-hidden />
                        <span>{error}</span>
                    </div>
                )}

                <Form className="mt-8 space-y-4" onSubmit={handleSubmit}>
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
                        <label htmlFor="new-password" className="block text-sm font-semibold">
                            Password
                        </label>
                        <input
                            id="new-password"
                            name="password"
                            type="password"
                            autoComplete="new-password"
                            aria-describedby="password-rule"
                            required
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
                            placeholder="••••••••••••"
                            className="mt-1.5 w-full rounded-xl border border-line bg-surface px-4 py-3 text-[15px] text-foreground placeholder:text-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/25"
                        />
                        <FieldError name="password" />
                        <p id="password-rule" className="mt-1.5 text-xs text-subtle">At least 10 characters, with a letter and a number.</p>
                    </div>

                    <div>
                        <label htmlFor="confirm-password" className="block text-sm font-semibold">
                            Confirm password
                        </label>
                        <input
                            id="confirm-password"
                            name="confirm"
                            type="password"
                            autoComplete="new-password"
                            required
                            value={confirmPassword}
                            onChange={(e) => setConfirmPassword(e.target.value)}
                            placeholder="••••••••••••"
                            className="mt-1.5 w-full rounded-xl border border-line bg-surface px-4 py-3 text-[15px] text-foreground placeholder:text-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/25"
                        />
                        <FieldError name="confirm" />
                    </div>

                    <button
                        type="submit"
                        disabled={loading}
                        className="flex w-full items-center justify-center gap-2 rounded-full bg-accent px-4 py-3.5 text-sm font-bold text-accent-ink transition-colors hover:bg-accent-strong disabled:opacity-50 mt-2"
                    >
                        {loading ? (
                            <>
                                <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                                Creating your account…
                            </>
                        ) : (
                            <>
                                Create account
                                <ArrowRight className="h-4 w-4" aria-hidden />
                            </>
                        )}
                    </button>
                </Form>

                <p className="text-center text-xs text-subtle">
                    By signing up you agree to the{" "}
                    <Link href="/terms" className="text-accent underline underline-offset-2">terms of use</Link> and have read the{" "}
                    <Link href="/privacy" className="text-accent underline underline-offset-2">privacy page</Link>. Pendu gives
                    information, not legal advice.
                </p>

                <div className="text-center text-sm text-muted">
                    Already have an account?{" "}
                    <Link
                        href={`/login?redirect=${encodeURIComponent(redirectUrl)}`}
                        className="font-semibold text-accent underline decoration-accent/30 underline-offset-[3px] hover:decoration-accent"
                    >
                        Sign in
                    </Link>
                </div>
            </div>
        </div>
    );
}

// useSearchParams() requires a Suspense boundary for static prerendering (Next.js 15)
export default function SignupPage() {
    return (
        <Suspense fallback={null}>
            <SignupPageForm />
        </Suspense>
    );
}
