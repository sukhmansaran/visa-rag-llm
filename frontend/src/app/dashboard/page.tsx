"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, CalendarDays, ClipboardList, MessageSquare, ShieldCheck } from "lucide-react";
import { getUser, isAuthenticated } from "@/lib/auth";
import { api, formatDate } from "@/lib/api";
import { TrackedApplication, nextDeadline, stageOf } from "@/lib/applications";
import { SignInPrompt } from "@/components/SignInPrompt";
import { Readiness, STATUS, summaryLine } from "@/lib/readiness";

// Dashboard (M6.4): everything shown is read from the signed-in user's profile, readiness check and tracker.
// A card whose data can't be loaded says so; nothing is filled in with sample values.

export default function DashboardPage() {
    const [signedIn, setSignedIn] = useState<boolean | null>(null);
    const [name, setName] = useState<string | null>(null);
    const [readiness, setReadiness] = useState<Readiness | null>(null);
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

        api<{ first_name?: string | null }>("/api/v1/profile")
            .then((profile) => { if (profile?.first_name) setName(profile.first_name); })
            .catch((e) => { if (e?.status === 401) setSignedIn(false); });
        api<Readiness>("/api/v1/readiness")
            .then(setReadiness)
            .catch((e) => (e?.status === 401 ? setSignedIn(false) : setError(e?.message ?? "Could not load your readiness check.")));
    }, []);

    if (signedIn === false) {
        return <SignInPrompt title="Your dashboard" redirect="/dashboard"
            purpose="Sign in to see your study permit readiness, your applications and the next deadline in one place." />;
    }

    const upcoming = applications ? nextDeadline(applications) : null;
    const loadingText = "Loading…";
    const stats = [
        { label: "Readiness", value: readiness ? `${readiness.summary.met} of ${readiness.summary.checked} met` : loadingText,
            href: "/readiness", icon: ShieldCheck },
        { label: "Applications", value: applications ? String(applications.length) : loadingText, href: "/applications", icon: ClipboardList },
        { label: "Next deadline", value: applications ? (upcoming ? formatDate(upcoming.deadline) : "None set") : loadingText,
            href: "/applications", icon: CalendarDays },
    ];

    return (
        <div className="p-4 md:p-8 space-y-8 max-w-6xl mx-auto">
            <header>
                <h1 className="font-display text-[30px] md:text-[36px] leading-tight font-semibold tracking-tight">Welcome back{name ? `, ${name}` : ""}</h1>
                <p className="text-muted">Your Canada study plans at a glance.</p>
            </header>

            {error && <div role="alert" className="p-4 rounded-xl border border-danger-tint bg-danger-tint text-sm text-danger">{error}</div>}

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 md:gap-6">
                {stats.map((stat) => (
                    <Link key={stat.label} href={stat.href}
                        className="p-5 rounded-2xl border border-line bg-surface shadow-sm flex items-center justify-between hover:border-accent transition-colors">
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
                    <section aria-labelledby="readiness" className="p-6 md:p-8 rounded-2xl border border-line bg-surface shadow-sm space-y-5">
                        <div className="space-y-1">
                            <h2 id="readiness" className="font-display text-[22px] font-semibold">Study permit readiness</h2>
                            <p className="text-sm text-muted">Your figures against IRCC&apos;s requirements, from Pendu&apos;s checked rules. Not an IRCC decision.</p>
                        </div>
                        {readiness ? (
                            <>
                                <p className="text-sm font-semibold">{summaryLine(readiness)}</p>
                                <ul className="space-y-2">
                                    {readiness.items.filter(item => item.status !== "info").map(item => (
                                        <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-xl border border-line bg-surface-muted">
                                            <span className="text-sm font-semibold">{item.title}</span>
                                            <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold ${STATUS[item.status].className}`}>
                                                <span aria-hidden>{STATUS[item.status].mark}</span>{STATUS[item.status].label}
                                            </span>
                                        </li>
                                    ))}
                                </ul>
                                <Link href="/readiness" className="inline-flex items-center text-sm font-semibold text-accent hover:underline underline-offset-2">
                                    {readiness.has_details ? "See the details" : "Add your details"} <ArrowRight className="ml-1.5 h-4 w-4" aria-hidden />
                                </Link>
                            </>
                        ) : (
                            <p className="text-sm text-muted">{error ? "The check couldn't be loaded." : "Loading your readiness check…"}</p>
                        )}
                    </section>

                    <section aria-labelledby="apps" className="space-y-4">
                        <div className="flex justify-between items-center">
                            <h2 id="apps" className="font-display text-[22px] font-semibold">Your applications</h2>
                            <Link href="/applications" className="text-sm font-semibold text-accent hover:underline underline-offset-2">View all</Link>
                        </div>
                        {applications === null && !error && <p className="text-sm text-muted">Loading…</p>}
                        {applications?.length === 0 && (
                            <p className="p-4 rounded-xl border border-dashed border-line bg-surface text-sm text-muted">
                                No applications yet. <Link href="/applications" className="font-semibold text-accent hover:underline">Add one in the tracker.</Link>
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
                    <div className="p-6 rounded-2xl border border-note-line bg-note space-y-3">
                        <h2 className="font-bold text-foreground flex items-center gap-2">
                            <MessageSquare className="h-5 w-5 text-accent" aria-hidden /> Have a question?
                        </h2>
                        <p className="text-sm text-muted leading-relaxed">
                            Ask Pendu about study permits, work while studying and visas. Answers come from official IRCC
                            pages, with sources. Information, not legal advice.
                        </p>
                        <Link href="/chat" className="flex min-h-11 w-full items-center justify-center bg-accent text-accent-ink rounded-lg text-sm font-semibold hover:bg-accent-strong transition-colors">
                            Ask a question
                        </Link>
                    </div>
                </aside>
            </div>
        </div>
    );
}
