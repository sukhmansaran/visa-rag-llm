"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, CalendarDays, ClipboardList, MessageSquare, ShieldAlert } from "lucide-react";
import { getUser, isAuthenticated } from "@/lib/auth";
import { api, formatDate } from "@/lib/api";
import { TrackedApplication, nextDeadline, stageOf } from "@/lib/applications";
import { SignInPrompt } from "@/components/SignInPrompt";

// Dashboard (M6.4): everything shown is read from the signed-in user's profile, risk assessment and tracker.
// A card whose data can't be loaded says so; nothing is filled in with sample values.

interface Risk {
    overall_risk: string;
    score: number; // 0-100, higher is a stronger profile
    top_concern?: string | null;
    buckets: { name: string; score: number }[];
}

const RISK_STYLE: Record<string, string> = {
    Low: "bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-500/10 dark:text-emerald-300 dark:border-emerald-500/30",
    Medium: "bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-500/10 dark:text-amber-300 dark:border-amber-500/30",
    High: "bg-rose-50 text-rose-800 border-rose-200 dark:bg-rose-500/10 dark:text-rose-300 dark:border-rose-500/30",
};

export default function DashboardPage() {
    const [signedIn, setSignedIn] = useState<boolean | null>(null);
    const [name, setName] = useState<string | null>(null);
    const [hasProfile, setHasProfile] = useState<boolean | null>(null);
    const [risk, setRisk] = useState<Risk | null>(null);
    const [applications, setApplications] = useState<TrackedApplication[] | null>(null);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        const authed = isAuthenticated();
        setSignedIn(authed);
        if (!authed) return;
        setName(getUser()?.full_name ?? null);

        api<TrackedApplication[]>("/api/v1/applications")
            .then(setApplications)
            .catch((e) => (e?.status === 401 ? setSignedIn(false) : setError(e?.message ?? "Could not load your applications.")));

        api<{ id?: number | null; first_name?: string | null; education_level?: string | null }>("/api/v1/profile")
            .then(async (profile) => {
                if (profile?.first_name) setName(profile.first_name);
                const filled = Boolean(profile?.id && profile.education_level); // an empty profile has nothing to assess
                setHasProfile(filled);
                if (filled) setRisk(await api<Risk>(`/api/v1/visa-risk/${profile.id}`));
            })
            .catch((e) => {
                if (e?.status === 401) setSignedIn(false);
                else if (e?.status === 404) setHasProfile(false);
                else setError(e?.message ?? "Could not load your profile.");
            });
    }, []);

    if (signedIn === false) {
        return <SignInPrompt title="Your dashboard" redirect="/dashboard"
            purpose="Sign in to see your visa risk estimate, your applications and the next deadline in one place." />;
    }

    const upcoming = applications ? nextDeadline(applications) : null;
    const loadingText = "Loading…";
    const stats = [
        { label: "Visa risk", value: risk ? `${risk.overall_risk}` : hasProfile === false ? "Not assessed yet" : loadingText,
            href: "/visa-risk", icon: ShieldAlert },
        { label: "Applications", value: applications ? String(applications.length) : loadingText, href: "/applications", icon: ClipboardList },
        { label: "Next deadline", value: applications ? (upcoming ? formatDate(upcoming.deadline) : "None set") : loadingText,
            href: "/applications", icon: CalendarDays },
    ];

    return (
        <div className="p-4 md:p-8 space-y-8 max-w-6xl mx-auto">
            <header>
                <h1 className="text-2xl md:text-3xl font-bold tracking-tight">Welcome back{name ? `, ${name}` : ""}</h1>
                <p className="text-muted">Your Canada study plans at a glance.</p>
            </header>

            {error && <div role="alert" className="p-4 rounded-xl border border-red-200 bg-red-50 text-sm text-red-800 dark:border-red-500/30 dark:bg-red-500/10 dark:text-red-300">{error}</div>}

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 md:gap-6">
                {stats.map((stat) => (
                    <Link key={stat.label} href={stat.href}
                        className="p-5 rounded-2xl border border-line bg-surface shadow-sm flex items-center justify-between hover:border-blue-600 transition-colors">
                        <div className="space-y-1">
                            <p className="text-sm text-muted">{stat.label}</p>
                            <p className="text-xl font-bold">{stat.value}</p>
                        </div>
                        <div className="p-3 rounded-xl bg-surface-muted text-subtle">
                            <stat.icon className="h-5 w-5" aria-hidden />
                        </div>
                    </Link>
                ))}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
                <div className="lg:col-span-2 space-y-8">
                    <section aria-labelledby="risk" className="p-6 md:p-8 rounded-2xl border border-line bg-surface shadow-sm space-y-5">
                        <div className="flex flex-wrap justify-between items-start gap-3">
                            <div className="space-y-1">
                                <h2 id="risk" className="text-xl font-bold">Visa risk estimate</h2>
                                <p className="text-sm text-muted">From fixed rules and your saved profile. An estimate, not an IRCC decision.</p>
                            </div>
                            {risk && (
                                <div className={`px-3 py-1 rounded-full text-sm font-semibold border ${RISK_STYLE[risk.overall_risk] ?? ""}`}>
                                    {risk.overall_risk} risk
                                </div>
                            )}
                        </div>

                        {risk ? (
                            <>
                                <p className="text-sm">
                                    Profile strength <span className="font-bold tabular-nums">{risk.score} / 100</span>
                                    <span className="text-muted"> (higher is stronger)</span>
                                </p>
                                <ul className="grid grid-cols-2 md:grid-cols-3 gap-3">
                                    {risk.buckets.map((bucket) => (
                                        <li key={bucket.name} className="p-3 rounded-xl border border-line bg-surface-muted">
                                            <p className="text-xs text-muted">{bucket.name}</p>
                                            <p className="text-sm font-semibold tabular-nums">{bucket.score} / 20</p>
                                        </li>
                                    ))}
                                </ul>
                                {risk.top_concern && <p className="text-sm"><span className="font-semibold">Biggest concern:</span> {risk.top_concern}</p>}
                                <Link href="/visa-risk" className="inline-flex items-center text-sm font-semibold text-blue-700 hover:underline underline-offset-2 dark:text-blue-300">
                                    See what to fix <ArrowRight className="ml-1.5 h-4 w-4" aria-hidden />
                                </Link>
                            </>
                        ) : hasProfile === false ? (
                            <div className="space-y-3">
                                <p className="text-sm text-muted">Fill in your profile to get an estimate. It takes about two minutes.</p>
                                <Link href="/onboarding"
                                    className="inline-flex min-h-11 items-center rounded-lg bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700">
                                    Fill in your profile
                                </Link>
                            </div>
                        ) : (
                            <p className="text-sm text-muted">{error ? "The estimate couldn't be loaded." : "Loading your estimate…"}</p>
                        )}
                    </section>

                    <section aria-labelledby="apps" className="space-y-4">
                        <div className="flex justify-between items-center">
                            <h2 id="apps" className="text-lg font-bold">Your applications</h2>
                            <Link href="/applications" className="text-sm font-semibold text-blue-700 hover:underline underline-offset-2 dark:text-blue-300">View all</Link>
                        </div>
                        {applications === null && !error && <p className="text-sm text-muted">Loading…</p>}
                        {applications?.length === 0 && (
                            <p className="p-4 rounded-xl border border-dashed border-line bg-surface text-sm text-muted">
                                No applications yet. <Link href="/applications" className="font-semibold text-blue-700 hover:underline dark:text-blue-300">Add one in the tracker.</Link>
                            </p>
                        )}
                        <ul className="space-y-3">
                            {(applications ?? []).slice(0, 3).map((application) => {
                                const stage = stageOf(application.status);
                                return (
                                    <li key={application.id} className="p-4 rounded-xl border border-line bg-surface flex flex-wrap items-center justify-between gap-3">
                                        <div className="flex items-center gap-4 min-w-0">
                                            <div className="p-2 bg-surface-muted rounded-lg">
                                                <ClipboardList className="h-5 w-5 text-subtle" aria-hidden />
                                            </div>
                                            <div className="min-w-0">
                                                <p className="text-sm font-semibold">{application.university_name}</p>
                                                <p className="text-sm text-muted">{application.program_name}</p>
                                            </div>
                                        </div>
                                        <div className="text-right space-y-1">
                                            <span className={`inline-block px-2 py-0.5 rounded text-xs font-semibold ${stage.style}`}>{stage.label}</span>
                                            <p className="text-xs text-subtle">
                                                {application.deadline ? `Deadline ${formatDate(application.deadline)}` : "No deadline set"}
                                            </p>
                                        </div>
                                    </li>
                                );
                            })}
                        </ul>
                    </section>
                </div>

                <aside className="space-y-6">
                    <div className="p-6 rounded-2xl border border-blue-200 bg-blue-50 space-y-3 dark:border-blue-500/30 dark:bg-blue-500/10">
                        <h2 className="font-bold text-blue-950 dark:text-blue-100 flex items-center gap-2">
                            <MessageSquare className="h-5 w-5 text-blue-700 dark:text-blue-300" aria-hidden /> Have a question?
                        </h2>
                        <p className="text-sm text-blue-950/80 dark:text-blue-100/80 leading-relaxed">
                            Ask Pendu about study permits, work while studying and visas. Answers come from official IRCC
                            pages, with sources. Information, not legal advice.
                        </p>
                        <Link href="/chat" className="flex min-h-11 w-full items-center justify-center bg-blue-600 text-white rounded-lg text-sm font-semibold hover:bg-blue-700 transition-colors">
                            Ask a question
                        </Link>
                    </div>
                </aside>
            </div>
        </div>
    );
}
