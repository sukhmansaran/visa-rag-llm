"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { CalendarDays, ClipboardList, Plus, Trash2 } from "lucide-react";
import { isAuthenticated } from "@/lib/auth";
import { api, formatDate } from "@/lib/api";
import { STAGES, TrackedApplication, stageOf } from "@/lib/applications";
import { SignInPrompt } from "@/components/SignInPrompt";
import { Form, FieldError } from "@/components/Form";

// Application tracker (M6.4): the signed-in user's own rows from /api/v1/applications; nothing is made up.

const EMPTY = { university_name: "", program_name: "", deadline: "", notes: "" };

export default function ApplicationsPage() {
    const [signedIn, setSignedIn] = useState<boolean | null>(null);
    const [applications, setApplications] = useState<TrackedApplication[] | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [showForm, setShowForm] = useState(false);
    const [form, setForm] = useState(EMPTY);
    const [saving, setSaving] = useState(false);

    const load = useCallback(async () => {
        try {
            setApplications(await api<TrackedApplication[]>("/api/v1/applications"));
            setError(null);
        } catch (e: any) {
            if (e?.status === 401) setSignedIn(false);
            else setError(e?.message ?? "Could not load your applications.");
        }
    }, []);

    useEffect(() => {
        const authed = isAuthenticated();
        setSignedIn(authed);
        if (authed) load();
    }, [load]);

    const add = async (event: FormEvent) => {
        event.preventDefault();
        setSaving(true);
        try {
            await api("/api/v1/applications", {
                method: "POST",
                json: {
                    university_name: form.university_name.trim(),
                    program_name: form.program_name.trim(),
                    deadline: form.deadline ? `${form.deadline}T00:00:00` : null,
                    notes: form.notes.trim() || null,
                },
            });
            setForm(EMPTY);
            setShowForm(false);
            await load();
        } catch (e: any) {
            setError(e?.message ?? "Could not save the application.");
        } finally {
            setSaving(false);
        }
    };

    const setStage = async (id: number, status: string) => {
        try {
            await api(`/api/v1/applications/${id}`, { method: "PATCH", json: { status } });
            await load();
        } catch (e: any) {
            setError(e?.message ?? "Could not update the application.");
        }
    };

    const remove = async (application: TrackedApplication) => {
        if (!window.confirm(`Remove ${application.university_name} (${application.program_name}) from your tracker?`)) return;
        try {
            await api(`/api/v1/applications/${application.id}`, { method: "DELETE" });
            await load();
        } catch (e: any) {
            setError(e?.message ?? "Could not remove the application.");
        }
    };

    const input = "w-full min-h-10 px-3 py-2 rounded-lg border border-line bg-surface text-sm font-normal text-foreground focus:outline-none focus:ring-2 focus:ring-accent/30";

    if (signedIn === false) {
        return <SignInPrompt title="Track your applications" redirect="/applications"
            purpose="Sign in to keep each school's program, stage and deadline in one list. The next deadline shows on your dashboard." />;
    }

    return (
        <div className="p-4 md:p-8 space-y-8 max-w-5xl mx-auto">
            <header className="flex flex-wrap gap-4 justify-between items-center">
                <div className="space-y-1">
                    <h1 className="font-display text-[30px] md:text-[36px] leading-tight font-semibold tracking-tight">Application tracker</h1>
                    <p className="text-muted text-sm">The applications you add here, with their stage and deadline.</p>
                </div>
                {signedIn && (
                    <button
                        onClick={() => setShowForm((open) => !open)}
                        aria-expanded={showForm}
                        className="flex min-h-11 items-center gap-2 px-4 bg-accent text-accent-ink rounded-xl hover:bg-accent-strong transition-colors font-semibold text-sm"
                    >
                        <Plus className="h-4 w-4" aria-hidden /> Add an application
                    </button>
                )}
            </header>

            {error && (
                <div role="alert" className="p-4 rounded-xl border border-danger-tint bg-danger-tint text-sm text-danger">{error}</div>
            )}

            {signedIn && showForm && (
                <Form onSubmit={add} className="p-6 rounded-2xl border border-line bg-surface shadow-sm grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div>
                        <label className="block space-y-1 text-sm font-semibold text-muted">
                            University or school
                            <input name="university_name" required maxLength={200} className={input} value={form.university_name}
                                onChange={(e) => setForm({ ...form, university_name: e.target.value })} />
                        </label>
                        <FieldError name="university_name" />
                    </div>
                    <div>
                        <label className="block space-y-1 text-sm font-semibold text-muted">
                            Program
                            <input name="program_name" required maxLength={200} className={input} value={form.program_name}
                                onChange={(e) => setForm({ ...form, program_name: e.target.value })} />
                        </label>
                        <FieldError name="program_name" />
                    </div>
                    <label className="space-y-1 text-sm font-semibold text-muted">
                        Deadline (optional)
                        <input type="date" className={input} value={form.deadline}
                            onChange={(e) => setForm({ ...form, deadline: e.target.value })} />
                    </label>
                    <label className="space-y-1 text-sm font-semibold text-muted">
                        Notes (optional)
                        <input maxLength={2000} className={input} value={form.notes}
                            onChange={(e) => setForm({ ...form, notes: e.target.value })} />
                    </label>
                    <div className="md:col-span-2 flex justify-end gap-3">
                        <button type="button" onClick={() => setShowForm(false)} className="min-h-10 px-4 text-sm font-semibold text-muted hover:text-foreground">Cancel</button>
                        <button type="submit" disabled={saving} className="min-h-10 px-5 bg-accent text-accent-ink rounded-lg text-sm font-semibold hover:bg-accent-strong disabled:opacity-50">
                            {saving ? "Saving…" : "Add application"}
                        </button>
                    </div>
                </Form>
            )}

            {signedIn && applications === null && !error && <p role="status" className="text-sm text-muted">Loading your applications…</p>}

            {signedIn && applications?.length === 0 && (
                <div className="p-8 rounded-2xl border border-dashed border-line bg-surface text-center text-sm text-muted">
                    You haven&apos;t added any applications yet. Use &ldquo;Add an application&rdquo; to track your first one: its stage and deadline then show on your dashboard.
                </div>
            )}

            <div className="space-y-4">
                {(applications ?? []).map((application) => {
                    const stage = stageOf(application.status);
                    return (
                        <div key={application.id} className="p-5 md:p-6 rounded-2xl border border-line bg-surface shadow-sm flex flex-wrap items-center gap-4 md:gap-6">
                            <div className={`p-4 rounded-xl ${stage.style}`}>
                                <ClipboardList className="h-6 w-6" aria-hidden />
                            </div>
                            <div className="flex-1 min-w-48 space-y-1">
                                <h3 className="text-lg font-bold">{application.university_name}</h3>
                                <p className="text-sm text-muted">{application.program_name}</p>
                                {application.notes && <p className="text-sm text-subtle">{application.notes}</p>}
                            </div>
                            {/* Dates, then the stage and remove controls as one group: on a phone the group moves to
                                its own line as a pair instead of leaving the remove button alone on a line */}
                            <div className="flex flex-wrap items-center gap-x-6 gap-y-3 w-full sm:w-auto">
                                <div className="sm:text-right space-y-1">
                                    <p className="flex items-center gap-1 sm:justify-end text-sm text-muted">
                                        <CalendarDays className="h-3.5 w-3.5" aria-hidden />
                                        {application.deadline ? `Deadline ${formatDate(application.deadline)}` : "No deadline set"}
                                    </p>
                                    <p className="text-xs text-subtle">Updated {formatDate(application.updated_at)}</p>
                                </div>
                                <div className="flex items-center gap-2 ml-auto sm:ml-0">
                                    <select
                                        aria-label={`Stage of ${application.university_name}`}
                                        value={application.status}
                                        onChange={(e) => setStage(application.id, e.target.value)}
                                        className={`min-h-10 px-3 rounded-lg text-sm font-semibold border-0 ${stage.style}`}
                                    >
                                        {!STAGES.some((s) => s.value === application.status) && <option value={application.status}>{application.status}</option>}
                                        {STAGES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
                                    </select>
                                    <button onClick={() => remove(application)} aria-label={`Remove ${application.university_name}`}
                                        className="h-10 w-10 flex items-center justify-center rounded-lg text-subtle hover:text-danger hover:bg-danger-tint transition-colors">
                                        <Trash2 className="h-4 w-4" aria-hidden />
                                    </button>
                                </div>
                            </div>
                        </div>
                    );
                })}
            </div>
        </div>
    );
}
