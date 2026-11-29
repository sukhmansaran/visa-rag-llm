"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ExternalLink } from "lucide-react";
import { isAuthenticated } from "@/lib/auth";
import { api, formatDate } from "@/lib/api";
import { PROVINCES, Readiness, ReadinessItem, STATUS, summaryLine } from "@/lib/readiness";
import { SignInPrompt } from "@/components/SignInPrompt";
import { FieldError, Form } from "@/components/Form";

// Study permit readiness (replaces the "visa risk" score, whose thresholds had no source). Each requirement comes
// from Pendu's verified rules with its official page; the student's own figures decide met / to do / needs a detail.

const LEVELS = [
    { value: "Diploma", label: "College diploma or certificate" },
    { value: "Bachelors", label: "Bachelor's degree" },
    { value: "Masters", label: "Master's degree" },
    { value: "PhD", label: "Doctorate (PhD)" },
];

interface Details {
    education_level: string; school_type: string; study_province: string; has_pal: string; pal_exemption: string; has_loa: string;
    family_members: string; first_year_tuition_cad: string; transport_cad: string; funds_available_cad: string;
    birth_year: string;
}
const EMPTY: Details = {
    education_level: "", school_type: "", study_province: "", has_pal: "", pal_exemption: "", has_loa: "", family_members: "1",
    first_year_tuition_cad: "", transport_cad: "", funds_available_cad: "", birth_year: "",
};

const field = "w-full min-h-10 px-3 py-2 rounded-lg border border-line bg-surface text-sm text-foreground placeholder:text-subtle focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/25";
const labelClass = "block text-sm font-semibold";
const hintClass = "mt-1 text-xs text-subtle";

const text = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const number = (v: string) => (v.trim() === "" ? null : Number(v));

function StatusChip({ status }: { status: ReadinessItem["status"] }) {
    const s = STATUS[status];
    return (
        <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold ${s.className}`}>
            <span aria-hidden>{s.mark}</span>{s.label}
        </span>
    );
}

function ItemCard({ item }: { item: ReadinessItem }) {
    return (
        <li data-testid="readiness-item" data-status={item.status} className="p-5 rounded-2xl border border-line bg-surface space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold">{item.title}</h3>
                <StatusChip status={item.status} />
            </div>
            <p className="text-sm leading-relaxed">{item.detail}</p>
            {item.source_url && (
                <p className="text-xs text-subtle">
                    <a href={item.source_url} target="_blank" rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-accent hover:underline underline-offset-2">
                        Official page <ExternalLink className="h-3 w-3" aria-hidden />
                    </a>
                    {item.last_verified && <> · rule checked {formatDate(item.last_verified)}</>}
                </p>
            )}
        </li>
    );
}

export default function ReadinessPage() {
    const [signedIn, setSignedIn] = useState<boolean | null>(null);
    const [result, setResult] = useState<Readiness | null>(null);
    const [details, setDetails] = useState<Details>(EMPTY);
    const [error, setError] = useState<string | null>(null);
    const [saving, setSaving] = useState(false);
    const [saved, setSaved] = useState(false);
    // Open at first when details are missing; after that only the student opens or closes it (saving used to close
    // it, hiding the "Saved" message and the fields just filled in)
    const [formOpen, setFormOpen] = useState<boolean | null>(null);

    const load = useCallback(async () => {
        try {
            const [check, profile] = await Promise.all([api<Readiness>("/api/v1/readiness"), api<Record<string, unknown>>("/api/v1/profile")]);
            setResult(check);
            setFormOpen(open => (open === null ? !check.has_details : open));
            const level = LEVELS.find(l => l.value.toLowerCase() === text(profile.education_level).toLowerCase())?.value ?? "";
            setDetails({
                education_level: level, school_type: text(profile.school_type), study_province: text(profile.study_province),
                has_pal: profile.has_pal === true ? "yes" : profile.has_pal === false ? "no" : "",
                has_loa: profile.has_loa === true ? "yes" : profile.has_loa === false ? "no" : "",
                pal_exemption: text(profile.pal_exemption), family_members: text(profile.family_members) || "1",
                first_year_tuition_cad: text(profile.first_year_tuition_cad), transport_cad: text(profile.transport_cad),
                funds_available_cad: text(profile.funds_available_cad), birth_year: text(profile.birth_year),
            });
        } catch (e: unknown) {
            const status = (e as { status?: number })?.status;
            if (status === 401) setSignedIn(false);
            else setError("The check couldn't be loaded. Is the server running? Try again in a moment.");
        }
    }, []);

    useEffect(() => {
        const authed = isAuthenticated();
        setSignedIn(authed);
        if (authed) load();
    }, [load]);

    const set = (key: keyof Details) => (e: { target: { value: string } }) => {
        setSaved(false);
        setDetails(d => ({ ...d, [key]: e.target.value }));
    };

    const save = async (e: FormEvent) => {
        e.preventDefault();
        setSaving(true);
        setError(null);
        try {
            await api("/api/v1/profile", {
                method: "PUT",
                json: {
                    education_level: details.education_level || null,
                    school_type: details.school_type || null,
                    study_province: details.study_province || null,
                    has_pal: details.has_pal === "" ? null : details.has_pal === "yes",
                    has_loa: details.has_loa === "" ? null : details.has_loa === "yes",
                    pal_exemption: details.pal_exemption || null,
                    family_members: number(details.family_members),
                    first_year_tuition_cad: number(details.first_year_tuition_cad),
                    transport_cad: number(details.transport_cad),
                    funds_available_cad: number(details.funds_available_cad),
                    birth_year: number(details.birth_year),
                },
            });
            await load();
            setSaved(true);
        } catch (e: unknown) {
            setError((e as Error)?.message || "Your details couldn't be saved.");
        } finally {
            setSaving(false);
        }
    };

    if (signedIn === false) {
        return <SignInPrompt title="Study permit readiness" redirect="/readiness"
            purpose="Sign in to check your figures against IRCC's requirements: proof of funds, the provincial attestation letter and biometrics." />;
    }

    const counted = result?.items.filter(i => i.status !== "info") ?? [];
    const info = result?.items.filter(i => i.status === "info") ?? [];

    return (
        <div className="p-4 md:p-8 max-w-4xl mx-auto space-y-8">
            <header className="space-y-2">
                <h1 className="font-display text-[30px] md:text-[36px] leading-tight font-semibold tracking-tight">Study permit readiness</h1>
                <p className="text-muted">
                    Your figures against IRCC&apos;s requirements, as Pendu&apos;s checked rules state them, each with its official page.
                    A checklist, not an IRCC decision: the officer decides.
                </p>
            </header>

            {error && <div role="alert" className="p-4 rounded-xl border border-danger-tint bg-danger-tint text-sm text-danger">{error}</div>}

            {!result ? (
                !error && <div className="space-y-3" aria-busy="true"><div className="skeleton-line h-5 w-48" /><div className="skeleton-line h-24 w-full" /></div>
            ) : (
                <>
                    <section aria-labelledby="checklist" className="space-y-4">
                        <div className="flex flex-wrap items-baseline justify-between gap-2">
                            <h2 id="checklist" className="font-display text-[22px] font-semibold">Requirements</h2>
                            <p className="text-sm font-semibold" data-testid="readiness-summary">{summaryLine(result)}</p>
                        </div>
                        <ul className="space-y-3">{counted.map(item => <ItemCard key={item.id} item={item} />)}</ul>
                    </section>

                    <section aria-labelledby="good-to-know" className="space-y-3">
                        <h2 id="good-to-know" className="font-display text-[22px] font-semibold">Good to know</h2>
                        <ul className="space-y-3">{info.map(item => <ItemCard key={item.id} item={item} />)}</ul>
                        <p className="text-sm">
                            <Link href="/sop" className="font-semibold text-accent hover:underline underline-offset-2">Write your Statement of Purpose</Link>
                            {" "}to explain your study plan.
                        </p>
                    </section>

                    <details open={formOpen ?? false} onToggle={e => setFormOpen(e.currentTarget.open)}
                        className="group rounded-2xl border border-line bg-surface">
                        <summary className="cursor-pointer select-none list-none px-5 py-4 flex items-center justify-between gap-3">
                            <span className="font-display text-xl font-semibold">Your details for the check</span>
                            <span aria-hidden className="text-accent transition-transform group-open:rotate-90 motion-reduce:transition-none">›</span>
                        </summary>
                        <Form onSubmit={save} className="px-5 pb-5 space-y-5">
                            <p className="text-sm text-muted">Only what the rules need. Leave a field empty if you don&apos;t know it yet: that item will say so.</p>
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                                <div>
                                    <label htmlFor="r-level" className={labelClass}>Program you&apos;re applying to</label>
                                    <select id="r-level" name="education_level" value={details.education_level} onChange={set("education_level")} className={`${field} mt-1.5`}>
                                        <option value="">Not chosen yet</option>
                                        {LEVELS.map(l => <option key={l.value} value={l.value}>{l.label}</option>)}
                                    </select>
                                </div>
                                <div>
                                    <label htmlFor="r-school" className={labelClass}>Your school is</label>
                                    <select id="r-school" name="school_type" value={details.school_type} onChange={set("school_type")} className={`${field} mt-1.5`}>
                                        <option value="">Not sure</option>
                                        <option value="public">Public</option>
                                        <option value="private">Private</option>
                                    </select>
                                </div>
                                <div>
                                    <label htmlFor="r-province" className={labelClass}>Province or territory</label>
                                    <select id="r-province" name="study_province" value={details.study_province} onChange={set("study_province")} className={`${field} mt-1.5`}>
                                        <option value="">Not chosen yet</option>
                                        {PROVINCES.map(p => <option key={p.code} value={p.code}>{p.name}</option>)}
                                    </select>
                                </div>
                                <div>
                                    <label htmlFor="r-birth" className={labelClass}>Birth year</label>
                                    <input id="r-birth" name="birth_year" type="number" inputMode="numeric" min={1900} max={new Date().getFullYear()}
                                        value={details.birth_year} onChange={set("birth_year")} aria-describedby="r-birth-hint" className={`${field} mt-1.5`} />
                                    <p id="r-birth-hint" className={hintClass}>For biometrics, which depend on age.</p>
                                    <FieldError name="birth_year" />
                                </div>
                            </div>

                            {result.items.some(i => i.id === "loa") && (
                                <div className="sm:w-1/2 sm:pr-2">
                                    <label htmlFor="r-loa" className={labelClass}>Do you have your letter of acceptance?</label>
                                    <select id="r-loa" name="has_loa" value={details.has_loa} onChange={set("has_loa")} className={`${field} mt-1.5`}>
                                        <option value="">Not yet</option>
                                        <option value="yes">Yes</option>
                                        <option value="no">No</option>
                                    </select>
                                </div>
                            )}

                            <fieldset className="space-y-4">
                                <legend className="text-sm font-semibold">Money</legend>
                                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                                    <div>
                                        <label htmlFor="r-family" className={labelClass}>People coming to Canada, you included</label>
                                        <input id="r-family" name="family_members" type="number" inputMode="numeric" min={1} max={20}
                                            value={details.family_members} onChange={set("family_members")} className={`${field} mt-1.5`} />
                                        <FieldError name="family_members" />
                                    </div>
                                    <div>
                                        <label htmlFor="r-tuition" className={labelClass}>First-year tuition (CAD)</label>
                                        <input id="r-tuition" name="first_year_tuition_cad" type="number" inputMode="decimal" min={0} step="any"
                                            value={details.first_year_tuition_cad} onChange={set("first_year_tuition_cad")} aria-describedby="r-tuition-hint" className={`${field} mt-1.5`} />
                                        <p id="r-tuition-hint" className={hintClass}>As your letter of acceptance states it.</p>
                                        <FieldError name="first_year_tuition_cad" />
                                    </div>
                                    <div>
                                        <label htmlFor="r-travel" className={labelClass}>Travel to Canada (CAD, optional)</label>
                                        <input id="r-travel" name="transport_cad" type="number" inputMode="decimal" min={0} step="any"
                                            value={details.transport_cad} onChange={set("transport_cad")} className={`${field} mt-1.5`} />
                                        <FieldError name="transport_cad" />
                                    </div>
                                    <div>
                                        <label htmlFor="r-funds" className={labelClass}>Money you can show (CAD)</label>
                                        <input id="r-funds" name="funds_available_cad" type="number" inputMode="decimal" min={0} step="any"
                                            value={details.funds_available_cad} onChange={set("funds_available_cad")} aria-describedby="r-funds-hint" className={`${field} mt-1.5`} />
                                        <p id="r-funds-hint" className={hintClass}>Savings, a loan or a sponsor&apos;s money you can prove.</p>
                                        <FieldError name="funds_available_cad" />
                                    </div>
                                </div>
                            </fieldset>

                            <fieldset className="space-y-4">
                                <legend className="text-sm font-semibold">Provincial attestation letter</legend>
                                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                                    <div>
                                        <label htmlFor="r-pal" className={labelClass}>Do you have one already?</label>
                                        <select id="r-pal" name="has_pal" value={details.has_pal} onChange={set("has_pal")} className={`${field} mt-1.5`}>
                                            <option value="">Not yet</option>
                                            <option value="yes">Yes</option>
                                            <option value="no">No</option>
                                        </select>
                                    </div>
                                    <div>
                                        <label htmlFor="r-exempt" className={labelClass}>Does one of these apply to you?</label>
                                        <select id="r-exempt" name="pal_exemption" value={details.pal_exemption} onChange={set("pal_exemption")} className={`${field} mt-1.5`}>
                                            <option value="">None of these</option>
                                            {Object.entries(result.pal_exemptions).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                                        </select>
                                    </div>
                                </div>
                            </fieldset>

                            <div className="flex flex-wrap items-center gap-3">
                                <button type="submit" disabled={saving}
                                    className="inline-flex min-h-11 items-center rounded-lg bg-accent px-5 text-sm font-semibold text-accent-ink hover:bg-accent-strong disabled:opacity-60">
                                    {saving ? "Checking…" : "Save and check again"}
                                </button>
                                <p role="status" className="text-sm text-ok">{saved ? "Saved. The checklist above is updated." : ""}</p>
                            </div>
                        </Form>
                    </details>
                </>
            )}
        </div>
    );
}
