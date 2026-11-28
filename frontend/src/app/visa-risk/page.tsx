"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle, ChevronRight, ListChecks } from "lucide-react";
import Link from "next/link";
import { apiFetch, isAuthenticated } from "@/lib/auth";
import { SignInPrompt } from "@/components/SignInPrompt";

interface RiskBucket {
    name: string;
    score: number; // 0-20: starts at 20, points come off for each problem found (backend visa_risk.py)
    flag?: string | null;
    fix?: string | null;
    fix_cta?: string | null;
}

interface VisaRiskSummaryData {
    overall_risk: string;
    score: number; // 0-100, the sum of the five areas: higher is a stronger profile, lower risk
    buckets: RiskBucket[];
    red_flags: string[];
    top_concern?: string | null;
}

// Thresholds from the backend (visa_risk.py): 75 and up Low, 50-74 Medium, below 50 High
const LEVEL_STYLE: Record<string, string> = {
    Low: "text-emerald-800 bg-emerald-50 border-emerald-200 dark:text-emerald-300 dark:bg-emerald-500/10 dark:border-emerald-500/30",
    Medium: "text-amber-800 bg-amber-50 border-amber-200 dark:text-amber-300 dark:bg-amber-500/10 dark:border-amber-500/30",
    High: "text-rose-800 bg-rose-50 border-rose-200 dark:text-rose-300 dark:bg-rose-500/10 dark:border-rose-500/30",
};

type State = "loading" | "signed_out" | "no_profile" | "failed" | "ready";

export default function VisaRiskPage() {
    const [riskData, setRiskData] = useState<VisaRiskSummaryData | null>(null);
    const [state, setState] = useState<State>("loading");

    useEffect(() => {
        async function fetchRiskAnalysis() {
            if (!isAuthenticated()) {
                setState("signed_out");
                return;
            }
            try {
                let profileId = sessionStorage.getItem("user_profile_id");
                if (!profileId) {
                    const profRes = await apiFetch("/api/v1/profile");
                    if (profRes.status === 401) return setState("signed_out");
                    if (profRes.ok) {
                        const profData = await profRes.json();
                        if (profData?.id && profData?.education_level) {
                            profileId = String(profData.id);
                            sessionStorage.setItem("user_profile_id", profileId);
                        }
                    }
                }
                if (!profileId) return setState("no_profile");
                const riskRes = await apiFetch(`/api/v1/visa-risk/${profileId}`);
                if (riskRes.ok) {
                    setRiskData(await riskRes.json());
                    return setState("ready");
                }
                setState(riskRes.status === 404 ? "no_profile" : "failed");
            } catch (err) {
                console.warn("Could not fetch visa risk from backend:", err);
                setState("failed");
            }
        }
        fetchRiskAnalysis();
    }, []);

    if (state === "loading") {
        return <p role="status" className="p-12 text-center text-sm text-muted">Calculating your risk estimate…</p>;
    }
    if (state === "signed_out") {
        return <SignInPrompt title="Check your visa risk" redirect="/visa-risk"
            purpose="Sign in and fill in your profile to see where your study permit application looks strong and what to fix first." />;
    }
    if (state !== "ready" || !riskData) {
        return (
            <div className="p-6 md:p-8 max-w-xl mx-auto">
                <div className="mt-6 md:mt-12 rounded-2xl border border-line bg-surface p-8 text-center shadow-sm">
                    <h1 className="text-xl font-bold">{state === "no_profile" ? "Fill in your profile first" : "Couldn't calculate your estimate"}</h1>
                    <p className="mt-2 text-sm text-muted">
                        {state === "no_profile"
                            ? "Your risk estimate is worked out from your education, gap years, funds and plans. It takes about two minutes."
                            : "Something went wrong on our side. Please try again in a few minutes."}
                    </p>
                    {state === "no_profile" && (
                        <Link href="/onboarding"
                            className="mt-6 inline-flex min-h-11 items-center justify-center rounded-lg bg-blue-600 px-5 text-sm font-semibold text-white hover:bg-blue-700">
                            Fill in your profile
                        </Link>
                    )}
                </div>
            </div>
        );
    }

    const fixList = riskData.buckets.map(b => b.fix).filter(Boolean) as string[];

    return (
        <div className="max-w-4xl mx-auto py-8 md:py-12 px-4 space-y-8">
            <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between border-b border-line pb-6">
                <div className="space-y-1">
                    <h1 className="text-2xl md:text-3xl font-bold tracking-tight">Your visa risk estimate</h1>
                    <p className="text-sm text-muted">
                        Worked out by fixed rules from your saved profile. An estimate, not an IRCC decision.
                    </p>
                </div>
                <div className={`self-start sm:self-auto rounded-xl border px-4 py-2 ${LEVEL_STYLE[riskData.overall_risk] ?? LEVEL_STYLE.Medium}`}>
                    <p className="text-sm font-bold">{riskData.overall_risk} risk</p>
                    <p className="text-xs">Profile strength {riskData.score} / 100</p>
                </div>
            </header>

            <p className="text-sm text-muted">
                Higher is stronger. 75 or more is low risk, 50 to 74 medium, below 50 high. Each area below is out of 20.
            </p>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                <section className="space-y-4" aria-labelledby="areas">
                    <h2 id="areas" className="text-lg font-bold">Strength by area</h2>
                    <div className="space-y-4">
                        {riskData.buckets.map((bucket) => <ScoreRow key={bucket.name} label={bucket.name} score={bucket.score} />)}
                    </div>
                </section>

                <section className="space-y-4" aria-labelledby="concerns">
                    <h2 id="concerns" className="text-lg font-bold">What an officer may question</h2>
                    <div className="rounded-xl border border-line bg-surface-muted p-5">
                        {riskData.red_flags.length > 0 ? (
                            <ul className="space-y-3">
                                {riskData.red_flags.map((flag, idx) => (
                                    <li key={idx} className="flex gap-3 text-sm">
                                        <AlertTriangle className="h-4 w-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" aria-hidden />
                                        <span>{flag}</span>
                                    </li>
                                ))}
                            </ul>
                        ) : (
                            <p className="text-sm text-emerald-800 dark:text-emerald-300 flex items-center gap-2">
                                <CheckCircle className="h-4 w-4" aria-hidden /> Nothing in your profile stands out as a concern.
                            </p>
                        )}
                    </div>
                </section>
            </div>

            {fixList.length > 0 && (
                <section aria-labelledby="fixes" className="rounded-2xl border border-blue-200 bg-blue-50 p-6 md:p-8 dark:border-blue-500/30 dark:bg-blue-500/10">
                    <h2 id="fixes" className="text-xl font-bold flex items-center gap-2 text-blue-950 dark:text-blue-100">
                        <ListChecks className="h-5 w-5" aria-hidden /> What to work on next
                    </h2>
                    <ol className="mt-4 space-y-3 text-sm text-blue-950 dark:text-blue-100">
                        {fixList.slice(0, 4).map((fix, idx) => (
                            <li key={idx} className="flex items-start gap-3">
                                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-blue-600 text-[11px] font-bold text-white">{idx + 1}</span>
                                <span>{fix}</span>
                            </li>
                        ))}
                    </ol>
                </section>
            )}

            <div className="flex flex-col sm:flex-row sm:justify-end gap-3">
                <Link href="/onboarding"
                    className="inline-flex min-h-11 items-center justify-center rounded-lg border border-line px-5 text-sm font-semibold hover:border-blue-600">
                    Update your profile
                </Link>
                <Link href="/chat"
                    className="inline-flex min-h-11 items-center justify-center rounded-lg bg-blue-600 px-5 text-sm font-semibold text-white hover:bg-blue-700">
                    Ask Pendu how to fix these <ChevronRight className="ml-1 h-4 w-4" aria-hidden />
                </Link>
            </div>
        </div>
    );
}

function ScoreRow({ label, score }: { label: string; score: number }) {
    const percent = Math.min(100, Math.max(0, (score / 20) * 100));
    // The bar's colour says the same as its number: weak areas stand out without relying on colour alone
    const bar = score >= 15 ? "bg-emerald-600" : score >= 10 ? "bg-amber-500" : "bg-rose-600";
    return (
        <div className="space-y-1.5">
            <div className="flex justify-between text-sm">
                <span className="font-medium">{label}</span>
                <span className="text-muted tabular-nums">{score} / 20{score < 10 ? " · weak" : ""}</span>
            </div>
            <div className="h-2 bg-surface-muted rounded-full overflow-hidden border border-line"
                role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={20} aria-valuenow={score}>
                <div className={`h-full ${bar} transition-[width] duration-500 motion-reduce:transition-none`} style={{ width: `${percent}%` }} />
            </div>
        </div>
    );
}
