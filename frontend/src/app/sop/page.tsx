"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { Info, Save, Wand2 } from "lucide-react";
import { isAuthenticated } from "@/lib/auth";
import { api, formatDate } from "@/lib/api";
import { SignInPrompt } from "@/components/SignInPrompt";
import { Form, FieldError } from "@/components/Form";

// SOP drafts (M6.4): written by the local model from the user's saved profile (POST /documents/sop/generate),
// kept on the server, and edited and saved here. No sample text: an empty editor means there is no draft yet.

interface SopDocument {
    id: number;
    content: string;
    version: number;
    updated_at: string;
}

async function latestDraft(): Promise<SopDocument | null> {
    const list = await api<{ id: number }[]>("/api/v1/documents?document_type=sop"); // newest first
    return list.length ? api<SopDocument>(`/api/v1/documents/sop/${list[0].id}`) : null;
}

const words = (text: string) => (text.trim() ? text.trim().split(/\s+/).length : 0);

export default function SopGeneratorPage() {
    const [signedIn, setSignedIn] = useState<boolean | null>(null);
    const [doc, setDoc] = useState<SopDocument | null>(null);
    const [draft, setDraft] = useState("");
    const [university, setUniversity] = useState("");
    const [program, setProgram] = useState("");
    const [extra, setExtra] = useState("");
    const [busy, setBusy] = useState<"loading" | "generating" | "saving" | null>("loading");
    const [error, setError] = useState<string | null>(null);
    const [notice, setNotice] = useState<string | null>(null);

    const show = useCallback((document: SopDocument | null) => {
        setDoc(document);
        setDraft(document?.content ?? "");
    }, []);

    useEffect(() => {
        const authed = isAuthenticated();
        setSignedIn(authed);
        if (!authed) {
            setBusy(null);
            return;
        }
        latestDraft()
            .then(show)
            .catch((e) => (e?.status === 401 ? setSignedIn(false) : setError(e?.message ?? "Could not load your draft.")))
            .finally(() => setBusy(null));
    }, [show]);

    const edited = doc !== null && draft !== doc.content;

    // Leaving with unsaved edits asks first (the browser's own prompt)
    useEffect(() => {
        if (!edited) return;
        const warn = (event: BeforeUnloadEvent) => {
            event.preventDefault();
            event.returnValue = "";
        };
        window.addEventListener("beforeunload", warn);
        return () => window.removeEventListener("beforeunload", warn);
    }, [edited]);

    const generate = async (event: FormEvent) => {
        event.preventDefault();
        if (edited && !window.confirm("Your unsaved edits will be replaced by the new draft. Continue?")) return;
        setBusy("generating");
        setError(null);
        setNotice(null);
        const before = doc?.id ?? null;
        try {
            show(await api<SopDocument>("/api/v1/documents/sop/generate", {
                method: "POST",
                json: { university: university.trim(), program: program.trim(), additional_info: extra.trim() || null },
            }));
            setNotice("Draft written and saved. Read it carefully and make it your own before using it.");
        } catch (e: any) {
            // A long draft can outlast the connection while the server still finishes and stores it
            const stored = e?.status === 0 || e?.status >= 504 ? await latestDraft().catch(() => null) : null;
            if (stored && stored.id !== before) {
                show(stored);
                setNotice("Draft written and saved.");
            } else {
                setError(e?.message ?? "The draft could not be written.");
            }
        } finally {
            setBusy(null);
        }
    };

    const save = async () => {
        if (!doc) return;
        setBusy("saving");
        setError(null);
        try {
            show(await api<SopDocument>(`/api/v1/documents/sop/${doc.id}`, { method: "PUT", json: { content: draft } }));
            setNotice("Saved.");
        } catch (e: any) {
            setError(e?.message ?? "Could not save the draft.");
        } finally {
            setBusy(null);
        }
    };

    if (signedIn === false) {
        return <SignInPrompt title="Statement of Purpose" redirect="/sop"
            purpose="Sign in to get a first draft written from your profile, then edit and keep it here." />;
    }

    const field = "w-full min-h-10 px-3 py-2 rounded-lg border border-line bg-surface text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-accent/30";
    const label = "block space-y-1.5 text-sm font-semibold";

    return (
        <div className="p-4 md:p-8 space-y-6 max-w-6xl mx-auto">
            <header className="space-y-1">
                <h1 className="font-display text-[30px] md:text-[36px] leading-tight font-semibold tracking-tight">Statement of Purpose</h1>
                <p className="text-muted text-sm">A first draft written from your saved profile, for you to edit.</p>
            </header>

            {error && <div role="alert" className="p-4 rounded-xl border border-danger-tint bg-danger-tint text-sm text-danger">{error}</div>}
            {notice && !error && <div role="status" className="p-4 rounded-xl border border-ok-tint bg-ok-tint text-sm text-ok">{notice}</div>}

            <div className="grid grid-cols-1 lg:grid-cols-4 gap-6 lg:gap-8">
                {/* On a phone the form comes first: it is the next step when there is no draft */}
                <div className="space-y-6 lg:order-2">
                    <Form onSubmit={generate} className="p-5 rounded-2xl border border-line bg-surface shadow-sm space-y-4">
                        <div>
                            <label className={label}>
                                <span>University or school</span>
                                <input name="university" required maxLength={200} className={field} value={university} onChange={(e) => setUniversity(e.target.value)} />
                            </label>
                            <FieldError name="university" />
                        </div>
                        <div>
                            <label className={label}>
                                <span>Program</span>
                                <input name="program" required maxLength={200} className={field} value={program} onChange={(e) => setProgram(e.target.value)} />
                            </label>
                            <FieldError name="program" />
                        </div>
                        <label className={label}>
                            <span>Anything to include <span className="font-normal text-subtle">(optional)</span></span>
                            <textarea maxLength={2000} rows={3} className={field} value={extra} onChange={(e) => setExtra(e.target.value)} />
                        </label>
                        <button
                            type="submit"
                            disabled={busy !== null}
                            className="w-full min-h-11 flex items-center justify-center gap-2 px-4 bg-accent text-accent-ink rounded-lg hover:bg-accent-strong transition-colors font-semibold text-sm disabled:opacity-50"
                        >
                            <Wand2 className="h-4 w-4" aria-hidden /> {busy === "generating" ? "Writing (several minutes)…" : doc ? "Write a new draft" : "Write a draft"}
                        </button>
                    </Form>

                    <aside className="p-5 rounded-2xl border border-line bg-surface-muted space-y-2">
                        <h2 className="font-semibold flex items-center gap-2 text-sm">
                            <Info className="h-4 w-4 text-accent" aria-hidden /> Before you use it
                        </h2>
                        <ul className="space-y-2 text-sm text-muted leading-relaxed list-disc pl-5">
                            <li>The draft is built from your <Link href="/onboarding" className="font-semibold text-accent hover:underline underline-offset-2">profile</Link>; details you haven&apos;t entered are not in it.</li>
                            <li>It is a starting point written by an AI model. It is not checked against official sources and may contain mistakes.</li>
                            <li>Check every fact about you and the program, and rewrite it in your own words.</li>
                        </ul>
                    </aside>
                </div>

                <div className="lg:col-span-3 lg:order-1 min-h-[28rem] lg:h-[calc(100dvh-14rem)]">
                    <div className="h-full min-h-[28rem] rounded-2xl border border-line bg-surface shadow-sm overflow-hidden flex flex-col">
                        <div className="px-4 py-2.5 border-b border-line bg-surface-muted flex flex-wrap gap-2 justify-between items-center">
                            <span className="text-sm text-muted">
                                {doc ? `Version ${doc.version}, saved ${formatDate(doc.updated_at)}` : "No draft yet"}
                                {edited && <span className="ml-2 font-semibold text-part">Unsaved edits</span>}
                            </span>
                            <div className="flex items-center gap-3">
                                {doc && <span className="text-sm text-subtle tabular-nums">{words(draft)} words</span>}
                                <button
                                    type="button"
                                    onClick={save}
                                    disabled={!edited || busy !== null}
                                    className="flex min-h-9 items-center gap-2 px-3 rounded-lg border border-line bg-surface text-sm font-semibold hover:border-accent transition-colors disabled:opacity-50"
                                >
                                    <Save className="h-4 w-4" aria-hidden /> {busy === "saving" ? "Saving…" : "Save edits"}
                                </button>
                            </div>
                        </div>
                        <label htmlFor="sop-draft" className="sr-only">Your Statement of Purpose draft</label>
                        <textarea
                            id="sop-draft"
                            className="flex-1 w-full p-5 md:p-8 resize-none bg-surface text-foreground focus:outline-none leading-relaxed font-serif text-lg placeholder:text-subtle disabled:bg-surface-muted"
                            placeholder={busy === "loading" ? "Loading your draft…" : busy === "generating"
                                ? "Writing your draft. This runs on a local model and can take several minutes; keep this page open."
                                : "No draft yet. Enter the university and program, then choose Write a draft."}
                            value={draft}
                            disabled={!doc || busy === "generating"}
                            onChange={(e) => setDraft(e.target.value)}
                        />
                    </div>
                </div>
            </div>
        </div>
    );
}
