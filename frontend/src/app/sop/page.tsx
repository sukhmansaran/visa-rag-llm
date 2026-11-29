"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { FilePlus2, Repeat2, Save, Trash2 } from "lucide-react";
import { isAuthenticated } from "@/lib/auth";
import { api, formatDate } from "@/lib/api";
import { SignInPrompt } from "@/components/SignInPrompt";
import { SopForm } from "@/components/SopForm";
import { SopWriting } from "@/components/SopWriting";
import {
    deleteDraft, EMPTY_SOP_REQUEST, levelFromProfile, listDrafts, loadDraft, saveDraft, SopDocument, SopRequest,
    SopSummary, streamDraft, wordCount,
} from "@/lib/sop";

// SOP drafts (M6.4; several per user, streamed as they are written, 2026-11-29). A draft is written by the local model
// from the details the student enters, kept on the server, and edited and saved here.

const DRAFT_PARAM = "draft";

function setDraftInUrl(id: number | null) {
    const url = new URL(window.location.href);
    if (id) url.searchParams.set(DRAFT_PARAM, String(id));
    else url.searchParams.delete(DRAFT_PARAM);
    window.history.replaceState(null, "", url.pathname + url.search);
}

type Mode = "loading" | "form" | "writing" | "editor";

const draftName = (d: { title: string | null; created_at: string }) => d.title || `Draft from ${formatDate(d.created_at)}`;

export default function SopGeneratorPage() {
    const [signedIn, setSignedIn] = useState<boolean | null>(null);
    const [mode, setMode] = useState<Mode>("loading");
    const [drafts, setDrafts] = useState<SopSummary[]>([]);
    const [doc, setDoc] = useState<SopDocument | null>(null);
    const [text, setText] = useState("");
    const [request, setRequest] = useState<SopRequest>(EMPTY_SOP_REQUEST);
    const [writing, setWriting] = useState<{ text: string; startedAt: number; restarted: boolean } | null>(null);
    const [saving, setSaving] = useState(false);
    const [confirmDelete, setConfirmDelete] = useState<number | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [notice, setNotice] = useState<string | null>(null);
    const abortRef = useRef<AbortController | null>(null);
    const profileLevel = useRef<SopRequest["level"]>("");
    const profileField = useRef("");

    const edited = mode === "editor" && doc !== null && text !== doc.content;

    const openDraft = useCallback(async (id: number) => {
        setError(null);
        try {
            const d = await loadDraft(id);
            setDoc(d);
            setText(d.content);
            setMode("editor");
            setDraftInUrl(d.id);
        } catch (e: any) {
            setError(e?.message ?? "Couldn't open this draft.");
            setDraftInUrl(null);
            setMode("form");
        }
    }, []);

    const newRequest = useCallback((): SopRequest => (
        { ...EMPTY_SOP_REQUEST, level: profileLevel.current, field: profileField.current }
    ), []);

    useEffect(() => {
        const authed = isAuthenticated();
        setSignedIn(authed);
        if (!authed) return;
        (async () => {
            // The profile fills in the level and field of a new draft; the student can change both
            const profile = await api<any>("/api/v1/profile").catch(() => null);
            profileLevel.current = levelFromProfile(profile?.education_level);
            profileField.current = profile?.field_of_study ?? "";
            setRequest(newRequest());
            try {
                const list = await listDrafts();
                setDrafts(list);
                const wanted = Number(new URL(window.location.href).searchParams.get(DRAFT_PARAM));
                const first = list.find(d => d.id === wanted) ?? list[0];
                if (first) await openDraft(first.id);
                else setMode("form");
            } catch (e: any) {
                if (e?.status === 401) setSignedIn(false);
                else {
                    setError(e?.message ?? "Could not load your drafts.");
                    setMode("form");
                }
            }
        })();
    }, [openDraft, newRequest]);

    // Leaving with unsaved edits, or while a draft is being written, asks first (the browser's own prompt)
    useEffect(() => {
        if (!edited && mode !== "writing") return;
        const warn = (event: BeforeUnloadEvent) => {
            event.preventDefault();
            event.returnValue = "";
        };
        window.addEventListener("beforeunload", warn);
        return () => window.removeEventListener("beforeunload", warn);
    }, [edited, mode]);

    const leaveEdits = () => !edited || window.confirm("You have unsaved edits in this draft. Leave them?");

    const startNew = (from?: Partial<SopRequest> | null) => {
        if (mode === "writing" || !leaveEdits()) return;
        setRequest(from ? { ...newRequest(), ...Object.fromEntries(
            Object.entries(from).filter(([k, v]) => k in EMPTY_SOP_REQUEST && typeof v === "string")) } : newRequest());
        setDoc(null);
        setText("");
        setNotice(null);
        setError(null);
        setDraftInUrl(null);
        setMode("form");
        window.scrollTo({ top: 0 });
    };

    const write = async () => {
        const controller = new AbortController();
        abortRef.current = controller;
        setError(null);
        setNotice(null);
        setWriting({ text: "", startedAt: Date.now(), restarted: false });
        setMode("writing");
        let finished = false;
        try {
            await streamDraft(request, (event) => {
                if (event.type === "chunk") setWriting(w => w && { ...w, text: w.text + event.content });
                else if (event.type === "restart") setWriting(w => w && { ...w, text: "", restarted: true });
                else if (event.type === "done") {
                    finished = true;
                    const d = event.document;
                    setDoc(d);
                    setText(d.content);
                    setDrafts(list => [{ id: d.id, title: d.title, created_at: d.created_at, updated_at: d.updated_at },
                        ...list.filter(x => x.id !== d.id)]);
                    setDraftInUrl(d.id);
                    setMode("editor");
                    setNotice("Draft written and saved. Fill in anything [in brackets], check every fact and make it your own.");
                } else if (event.type === "error") {
                    finished = true;
                    setError(event.message);
                    setMode("form");
                }
            }, controller.signal);
            if (!finished) {
                setError("The connection ended before the draft was finished. Nothing was saved; please try again.");
                setMode("form");
            }
        } catch (e: any) {
            if (e?.name === "AbortError") {
                setNotice("Stopped. Nothing was saved; your details are still here.");
            } else {
                setError("Could not reach the server to write the draft. Please try again.");
            }
            setMode("form");
        } finally {
            abortRef.current = null;
            setWriting(null);
        }
    };

    const stop = () => abortRef.current?.abort();
    useEffect(() => () => abortRef.current?.abort(), []);

    const save = async () => {
        if (!doc) return;
        setSaving(true);
        setError(null);
        try {
            const d = await saveDraft(doc.id, text);
            setDoc(d);
            setText(d.content);
            setDrafts(list => list.map(x => x.id === d.id ? { ...x, updated_at: d.updated_at } : x));
            setNotice("Saved.");
        } catch (e: any) {
            setError(e?.message ?? "Could not save the draft.");
        } finally {
            setSaving(false);
        }
    };

    const remove = async (id: number) => {
        setError(null);
        try {
            await deleteDraft(id);
            const rest = drafts.filter(d => d.id !== id);
            setDrafts(rest);
            setConfirmDelete(null);
            if (doc?.id === id) {
                setDoc(null);
                setText("");
                if (rest[0]) await openDraft(rest[0].id);
                else startNew();
            }
            setNotice("Draft deleted.");
        } catch (e: any) {
            setError(e?.message ?? "Could not delete the draft.");
        }
    };

    if (signedIn === false) {
        return <SignInPrompt title="Statement of Purpose" redirect="/sop"
            purpose="Sign in to get first drafts written from your details, then edit and keep them here." />;
    }

    return (
        <div className="p-4 md:p-8 space-y-6 max-w-6xl mx-auto">
            <header className="flex flex-wrap items-end justify-between gap-4">
                <div className="space-y-1">
                    <h1 className="font-display text-[30px] md:text-[36px] leading-tight font-semibold tracking-tight">Statement of Purpose</h1>
                    <p className="text-muted text-sm">First drafts written from your own details, one per school or program, for you to edit.</p>
                </div>
                {mode === "editor" && (
                    <button type="button" onClick={() => startNew()}
                        className="min-h-10 inline-flex items-center gap-2 px-4 rounded-full border border-line text-sm font-semibold hover:border-accent hover:text-accent transition-colors">
                        <FilePlus2 className="h-4 w-4" aria-hidden /> New draft
                    </button>
                )}
            </header>

            {error && <div role="alert" className="p-4 rounded-xl bg-danger-tint text-sm text-danger">{error}</div>}
            {notice && !error && <div role="status" className="p-4 rounded-xl bg-ok-tint text-sm text-ok">{notice}</div>}

            <div className={`grid gap-6 lg:gap-8 ${drafts.length ? "lg:grid-cols-[240px_minmax(0,1fr)]" : ""}`}>
                {drafts.length > 0 && (
                    <nav aria-label="Your drafts" className="space-y-2 lg:sticky lg:top-6 lg:self-start">
                        <h2 className="text-xs font-bold uppercase tracking-[0.08em] text-subtle">Your drafts</h2>
                        <ul className="border-t border-line">
                            {drafts.map(d => {
                                const current = doc?.id === d.id && mode === "editor";
                                return (
                                    <li key={d.id} data-testid="sop-draft-item" className="border-b border-line">
                                        {confirmDelete === d.id ? (
                                            <div className="py-3 space-y-2">
                                                <p className="text-sm">Delete this draft? This can&apos;t be undone.</p>
                                                <div className="flex gap-2">
                                                    <button type="button" onClick={() => remove(d.id)}
                                                        className="min-h-9 px-4 rounded-full bg-danger text-background text-xs font-bold">Delete</button>
                                                    <button type="button" onClick={() => setConfirmDelete(null)}
                                                        className="min-h-9 px-4 rounded-full border border-line text-xs font-semibold hover:bg-surface-muted">Cancel</button>
                                                </div>
                                            </div>
                                        ) : (
                                            <div className="flex items-start gap-1">
                                                <button type="button" disabled={mode === "writing"}
                                                    onClick={() => { if (!current && leaveEdits()) openDraft(d.id); }}
                                                    aria-current={current ? "true" : undefined}
                                                    className="group flex-1 min-w-0 py-3 text-left disabled:opacity-50">
                                                    <span className={`block text-sm font-semibold leading-snug group-hover:text-accent ${current ? "text-accent" : ""}`}>
                                                        {draftName(d)}
                                                    </span>
                                                    <span className="mt-0.5 block text-xs text-subtle">
                                                        {formatDate(d.updated_at || d.created_at)}{current && " · Open"}
                                                    </span>
                                                </button>
                                                <button type="button" onClick={() => setConfirmDelete(d.id)} disabled={mode === "writing"}
                                                    aria-label={`Delete ${draftName(d)}`}
                                                    className="mt-2 h-8 w-8 shrink-0 flex items-center justify-center rounded-full text-subtle hover:text-danger hover:bg-danger-tint disabled:opacity-40">
                                                    <Trash2 className="h-3.5 w-3.5" aria-hidden />
                                                </button>
                                            </div>
                                        )}
                                    </li>
                                );
                            })}
                        </ul>
                    </nav>
                )}

                <div className="min-w-0">
                    {mode === "loading" && <p className="text-sm text-muted">Loading your drafts…</p>}

                    {mode === "form" && (
                        <SopForm value={request} onChange={(patch) => setRequest(r => ({ ...r, ...patch }))}
                            onSubmit={write} disabled={false} />
                    )}

                    {mode === "writing" && writing && (
                        <div className="h-[calc(100dvh-14rem)] min-h-[28rem]">
                            <SopWriting text={writing.text} startedAt={writing.startedAt} restarted={writing.restarted} onStop={stop} />
                        </div>
                    )}

                    {mode === "editor" && doc && (
                        <div className="h-[calc(100dvh-14rem)] min-h-[28rem] rounded-2xl border border-line bg-surface shadow-sm overflow-hidden flex flex-col">
                            <div className="px-4 py-2.5 border-b border-line bg-surface-muted flex flex-wrap gap-x-3 gap-y-2 justify-between items-center">
                                <div className="min-w-0">
                                    <p className="text-sm font-semibold truncate">{draftName(doc)}</p>
                                    <p className="text-xs text-muted">
                                        {`Version ${doc.version}, saved ${formatDate(doc.updated_at)}`}
                                        {edited && <span className="ml-2 font-semibold text-part">Unsaved edits</span>}
                                    </p>
                                </div>
                                <div className="flex items-center gap-2">
                                    <span className="text-xs text-subtle tabular-nums">{wordCount(text)} words</span>
                                    {doc.details && (
                                        <button type="button" onClick={() => startNew(doc.details)}
                                            title="Write a new draft from the details this one used"
                                            className="flex min-h-9 items-center gap-1.5 px-3 rounded-full border border-line bg-surface text-xs font-semibold hover:border-accent hover:text-accent transition-colors">
                                            <Repeat2 className="h-3.5 w-3.5" aria-hidden /> Reuse details
                                        </button>
                                    )}
                                    <button type="button" onClick={save} disabled={!edited || saving}
                                        className="flex min-h-9 items-center gap-1.5 px-3 rounded-full bg-accent text-accent-ink text-xs font-bold hover:bg-accent-strong transition-colors disabled:opacity-40">
                                        <Save className="h-3.5 w-3.5" aria-hidden /> {saving ? "Saving…" : "Save edits"}
                                    </button>
                                </div>
                            </div>
                            <label htmlFor="sop-draft" className="sr-only">Your Statement of Purpose draft</label>
                            <textarea
                                id="sop-draft"
                                className="flex-1 w-full p-5 md:p-8 resize-none bg-surface text-foreground focus:outline-none leading-relaxed font-display text-lg"
                                value={text}
                                onChange={(e) => setText(e.target.value)}
                            />
                        </div>
                    )}
                </div>
            </div>
        </div>
    );
}
