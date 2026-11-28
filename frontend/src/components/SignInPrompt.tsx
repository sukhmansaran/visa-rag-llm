import Link from "next/link";
import { Lock } from "lucide-react";

/**
 * What a signed-out visitor sees on a page that needs an account: what the page is for, and both ways in.
 * One component, so the dashboard, tracker, risk and account pages say it the same way.
 */
export function SignInPrompt({ title, purpose, redirect }: { title: string; purpose: string; redirect: string }) {
    const back = encodeURIComponent(redirect);
    return (
        <div className="p-6 md:p-8 max-w-xl mx-auto">
            <div className="mt-6 md:mt-12 rounded-2xl border border-line bg-surface p-8 text-center shadow-sm">
                <div className="mx-auto mb-4 flex h-11 w-11 items-center justify-center rounded-full bg-note text-accent">
                    <Lock className="h-5 w-5" aria-hidden />
                </div>
                <h1 className="font-display text-2xl font-semibold">{title}</h1>
                <p className="mt-2 text-sm text-muted">{purpose}</p>
                <div className="mt-6 flex flex-col sm:flex-row justify-center gap-3">
                    <Link href={`/login?redirect=${back}`}
                        className="inline-flex min-h-11 items-center justify-center rounded-lg bg-accent px-5 text-sm font-semibold text-accent-ink hover:bg-accent-strong">
                        Sign in
                    </Link>
                    <Link href={`/signup?redirect=${back}`}
                        className="inline-flex min-h-11 items-center justify-center rounded-lg border border-line px-5 text-sm font-semibold hover:border-accent hover:text-accent">
                        Create a free account
                    </Link>
                </div>
            </div>
        </div>
    );
}
