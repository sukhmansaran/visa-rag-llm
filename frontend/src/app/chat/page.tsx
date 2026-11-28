"use client";

import { useState, useEffect, useRef } from "react";
import {
    Send, BookOpen, ChevronDown, ChevronUp, Database, Zap, Clock, ExternalLink, ShieldCheck, ShieldAlert, FileText,
    Lock, AlertTriangle, Square,
} from "lucide-react";
import Link from "next/link";
import { MarkdownMessage, SourceRef } from "@/components/MarkdownMessage";
import { getUser, isAuthenticated } from "@/lib/auth";
import {
    cancelJob, describeQueue, describeStep, followJob, JobEvent, JobRequestError, JobsUnavailableError, startAnswerJob,
    streamDirectAnswer,
} from "@/lib/jobStream";


interface Message {
    role: "user" | "assistant";
    content: string;
    metrics?: Record<string, any>;
    sources?: SourceRef[];
    streaming?: boolean;
    guardrail_blocked?: boolean;
    progress?: string;          // current step label while the answer job runs
    steps?: number[];           // step numbers received (diagnostic jobs), for end-to-end checks
    status?: "running" | "done" | "error" | "cancelled";
    awaitingReply?: boolean;    // M5.4: a clarifying question; the next message answers it
    trail?: { id: string; label: string }[];  // M6.1: what each finished step did ("how this answer was made")
    verification?: CheckedPart[];  // M6.2: what the check found for each part of the question
}

/** One part of the question after the evidence check (backend: evidence.verification). */
interface CheckedPart {
    part: string;
    status: "verified" | "partially_verified" | "not_covered" | "unverified" | "not_reached";
    answer?: string;
    quote?: string;
    retried?: boolean;
    source?: { title: string; url: string | null; number?: number };
}

const UNCHECKED_TEXT: Record<string, string> = {
    not_covered: "The official sources I have don't cover this.",
    unverified: "I couldn't check an answer to this against the official sources.",
};

// Asked as written when clicked: the button shows exactly what will be sent
const SUGGESTED_QUESTIONS = [
    "How much money do I need to show for a study permit?",
    "How many hours can I work off campus while studying?",
    "Do I need to give biometrics for a study permit?",
    "How long is a post-graduation work permit valid?",
];

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/**
 * M6.2: a badge per checked part with its source, and a separate list of what couldn't be verified.
 * M6.3: parts the time budget didn't reach are listed with a button that asks them next (`onAsk`).
 */
function VerificationPanel({ parts, onAsk }: { parts: CheckedPart[]; onAsk?: (question: string) => void }) {
    const checked = parts.filter(p => p.status === "verified" || p.status === "partially_verified");
    const unchecked = parts.filter(p => p.status === "not_covered" || p.status === "unverified");
    const notReached = parts.filter(p => p.status === "not_reached");
    return (
        <div data-testid="verification" className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800 space-y-3 text-xs">
            {checked.length > 0 && (
                <div className="space-y-2.5">
                    <p className="font-semibold text-slate-500 dark:text-slate-400">Checked against official sources</p>
                    {checked.map((p, n) => (
                        <div key={n} data-testid="checked-part" className="space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                                <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-semibold border ${p.status === "verified"
                                    ? "bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-500/10 dark:text-emerald-300 dark:border-emerald-500/20"
                                    : "bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-500/10 dark:text-amber-300 dark:border-amber-500/20"}`}>
                                    <ShieldCheck className="h-3 w-3" aria-hidden />
                                    {p.status === "verified" ? "Verified" : "Partially verified"}
                                </span>
                                {p.source && (p.source.url ? (
                                    <a href={p.source.url} target="_blank" rel="noopener noreferrer"
                                        className="inline-flex items-center gap-1 text-blue-700 dark:text-blue-400 hover:underline underline-offset-2">
                                        <ExternalLink className="h-3 w-3" aria-hidden />{p.source.title}
                                    </a>
                                ) : <span className="text-slate-500">{p.source.title}</span>)}
                                {p.retried && <span className="text-slate-500">found on a second attempt</span>}
                            </div>
                            {parts.length > 1 && <p className="text-slate-600 dark:text-slate-400">{p.part}</p>}
                            {p.quote && (
                                <blockquote className="border-l-2 border-slate-200 dark:border-slate-700 pl-2 italic text-slate-600 dark:text-slate-400">
                                    “{p.quote}”
                                </blockquote>
                            )}
                        </div>
                    ))}
                </div>
            )}
            {unchecked.length > 0 && (
                <div data-testid="could-not-verify" className="space-y-1">
                    <p className="font-semibold text-amber-800 dark:text-amber-300">Couldn&apos;t verify</p>
                    <ul className="space-y-1 text-slate-600 dark:text-slate-400">
                        {unchecked.map((p, n) => (
                            <li key={n}><span className="text-slate-800 dark:text-slate-200">{p.part}</span> {UNCHECKED_TEXT[p.status]}</li>
                        ))}
                    </ul>
                </div>
            )}
            {notReached.length > 0 && (
                <div data-testid="not-reached" className="space-y-1.5">
                    <p className="font-semibold text-amber-800 dark:text-amber-300">Ran out of time</p>
                    <ul className="space-y-1 text-slate-800 dark:text-slate-200">
                        {notReached.map((p, n) => <li key={n}>{p.part}</li>)}
                    </ul>
                    {onAsk && (
                        <button type="button" data-testid="check-the-rest" onClick={() => onAsk(notReached.map(p => p.part).join(" "))}
                            className="mt-1 min-h-9 rounded-full border border-slate-300 dark:border-slate-700 px-3.5 py-1.5 font-medium text-slate-800 dark:text-slate-200 hover:border-primary hover:text-primary transition-colors">
                            Check {notReached.length === 1 ? "this part" : "these parts"} now
                        </button>
                    )}
                </div>
            )}
        </div>
    );
}

const JOB_PARAM = "job";

function setJobInUrl(jobId: string | null) {
    const url = new URL(window.location.href);
    if (jobId) url.searchParams.set(JOB_PARAM, jobId);
    else url.searchParams.delete(JOB_PARAM);
    window.history.replaceState(null, "", url.pathname + url.search);
}

function errorText(reason: string | undefined): string {
    if (reason === "time_budget") return "\n\nThe answer took longer than the 5-minute limit and was stopped.";
    if (reason === "not_started") return "\n\nThe answer service isn't running right now. Please try again in a few minutes.";
    return "\n\nThe answer could not be completed. Please try again.";
}

// Within this distance of the bottom, new text keeps the view at the bottom; further up, the reader stays put
const STICK_TO_BOTTOM_PX = 120;

export default function ChatPage() {
    const [query, setQuery] = useState("");
    const [loading, setLoading] = useState(false);
    const [openTrace, setOpenTrace] = useState<Set<number>>(new Set());
    const [isAdmin, setIsAdmin] = useState(false);
    const [messages, setMessages] = useState<Message[]>([]);
    const [profile, setProfile] = useState<any>(null);
    const [sessionId, setSessionId] = useState<string | null>(null);
    const [isAuth, setIsAuth] = useState(true);
    const [announcement, setAnnouncement] = useState("");
    const scrollRef = useRef<HTMLDivElement>(null);
    const stickToBottom = useRef(true);
    const inputRef = useRef<HTMLTextAreaElement>(null);
    const abortControllerRef = useRef<AbortController | null>(null);

    useEffect(() => {
        setIsAuth(isAuthenticated());
        setIsAdmin(Boolean(getUser()?.is_admin));
        const data = localStorage.getItem("user_profile");
        if (data) setProfile(JSON.parse(data));
    }, []);

    // Follow new text only while the reader is at the bottom; scrolling up to reread is left alone
    useEffect(() => {
        const box = scrollRef.current;
        if (box && stickToBottom.current) box.scrollTop = box.scrollHeight;
    }, [messages]);

    const onScroll = () => {
        const box = scrollRef.current;
        if (box) stickToBottom.current = box.scrollHeight - box.scrollTop - box.clientHeight < STICK_TO_BOTTOM_PX;
    };

    // The question box grows with its text, up to about six lines
    useEffect(() => {
        const box = inputRef.current;
        if (!box) return;
        box.style.height = "auto";
        box.style.height = `${Math.min(box.scrollHeight, 168)}px`;
    }, [query]);

    const jobIdRef = useRef<string | null>(null);
    const [connection, setConnection] = useState<"connected" | "reconnecting">("connected");

    const updateLastAssistant = (update: (message: Message) => Message) => {
        setMessages(prev => {
            const updated = [...prev];
            const last = updated[updated.length - 1];
            if (last?.role === "assistant") updated[updated.length - 1] = update(last);
            return updated;
        });
    };

    const handleJobEvent = (event: JobEvent) => {
        const data = event.data || {};
        switch (event.type) {
            case "step":
                updateLastAssistant(m => ({
                    ...m,
                    progress: describeStep(data),
                    steps: typeof data.n === "number" ? [...(m.steps || []), data.n] : m.steps,
                    // M6.1: what each finished step did, in the backend's words; an event seen twice is kept once
                    trail: typeof data.label === "string" && !(m.trail || []).some(t => t.id === event.id)
                        ? [...(m.trail || []), { id: event.id, label: data.label }]
                        : m.trail,
                }));
                break;
            case "queue":
                updateLastAssistant(m => ({ ...m, progress: describeQueue(data) }));
                break;
            case "status":
                if (data.status === "waiting") updateLastAssistant(m => ({ ...m, progress: "Waiting for the answer service" }));
                break;
            case "chunk":
                updateLastAssistant(m => ({ ...m, content: m.content + (data.content || ""), streaming: true }));
                break;
            case "guardrail_blocked":
                // The English-only reply (M1.3) is a polite notice, not a blocked request: no "declined" label
                if (data.violation !== "UNSUPPORTED_LANGUAGE") updateLastAssistant(m => ({ ...m, guardrail_blocked: true }));
                break;
            case "ask":
                updateLastAssistant(m => ({ ...m, awaitingReply: true }));
                setAnnouncement("Pendu asked a question. Reply in the box below.");
                break;
            case "done":
                updateLastAssistant(m => ({
                    ...m,
                    content: data.full_response || m.content,
                    sources: data.sources || [],
                    metrics: data.metrics || {},
                    verification: Array.isArray(data.verification) ? data.verification : undefined,
                    streaming: false,
                    progress: undefined,
                    status: "done",
                }));
                setAnnouncement("Answer ready.");
                break;
            case "error":
                updateLastAssistant(m => ({
                    ...m,
                    content: (data.partial || m.content) + errorText(data.reason),
                    streaming: false,
                    progress: undefined,
                    status: "error",
                }));
                setAnnouncement("The answer could not be completed.");
                break;
            case "cancelled":
                updateLastAssistant(m => ({
                    ...m,
                    content: (data.partial || m.content) || "Stopped.",
                    streaming: false,
                    progress: undefined,
                    status: "cancelled",
                }));
                setAnnouncement("Answer stopped.");
                break;
        }
    };

    /** Follow a job until it ends; reconnects automatically. Used for new questions and after a reload. */
    const runJob = async (jobId: string) => {
        abortControllerRef.current?.abort();
        const controller = new AbortController();
        abortControllerRef.current = controller;
        jobIdRef.current = jobId;
        setLoading(true);
        try {
            await followJob(jobId, handleJobEvent, { signal: controller.signal, onConnection: setConnection });
        } catch (error: any) {
            if (error?.name === "AbortError") return;
            const message = error instanceof JobRequestError && (error.status === 401 || error.status === 403)
                ? "Your session has expired. Please [sign in again](/login?redirect=/chat)."
                : error?.message || "The answer could not be loaded.";
            updateLastAssistant(m => ({ ...m, content: message, streaming: false, progress: undefined, status: "error" }));
        } finally {
            if (jobIdRef.current === jobId) {
                jobIdRef.current = null;
                setLoading(false);
                setConnection("connected");
                setJobInUrl(null);
            }
        }
    };

    /** Jobs unavailable (Redis down, M4.7): answer over the direct stream, without a queue or progress steps. */
    const runDirect = async (body: Parameters<typeof streamDirectAnswer>[0]) => {
        const controller = new AbortController();
        abortControllerRef.current = controller;
        updateLastAssistant(m => ({ ...m, progress: "Answering directly (progress updates are unavailable)" }));
        try {
            const session = await streamDirectAnswer(body, handleJobEvent, controller.signal);
            if (session) setSessionId(session);
            updateLastAssistant(m => m.status === "running"
                ? { ...m, content: m.content + errorText(undefined), streaming: false, progress: undefined, status: "error" }
                : m);
        } catch (error: any) {
            if (error?.name === "AbortError") return;
            updateLastAssistant(m => ({ ...m, content: `Could not get an answer: ${error?.message || "Failed to fetch"}.`,
                streaming: false, progress: undefined, status: "error" }));
        } finally {
            setLoading(false);
        }
    };

    // After a reload, re-attach to the answer that was running (its id is kept in the URL)
    useEffect(() => {
        const jobId = new URL(window.location.href).searchParams.get(JOB_PARAM);
        if (!jobId || !isAuthenticated()) return;
        setMessages(prev => [...prev, { role: "assistant", content: "", streaming: true, status: "running" }]);
        runJob(jobId);
        return () => abortControllerRef.current?.abort();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const handleStop = async () => {
        const jobId = jobIdRef.current;
        if (jobId) {
            await cancelJob(jobId); // the job stops on the server; the "cancelled" event ends the stream
            updateLastAssistant(m => ({ ...m, progress: "Stopping" }));
        } else {
            abortControllerRef.current?.abort();
            setLoading(false);
        }
    };

    const handleSend = async (e?: React.FormEvent, overrideText?: string) => {
        if (e) e.preventDefault();
        const textToSend = (overrideText !== undefined ? overrideText : query).trim();
        if (!textToSend || loading) return;

        stickToBottom.current = true; // a new question always brings the view down to its answer
        setMessages(prev => [...prev, { role: "user", content: textToSend }]);
        setQuery("");

        // Conversation history is loaded server-side from the session (sessionId); never sent by the client
        if (!isAuthenticated()) {
            setMessages(prev => [...prev, {
                role: "assistant",
                content: "Please [sign in](/login?redirect=/chat) or [create a free account](/signup?redirect=/chat) to ask a question.",
                streaming: false,
            }]);
            return;
        }

        setMessages(prev => [...prev, { role: "assistant", content: "", streaming: true, status: "running", progress: "Starting" }]);
        setAnnouncement("Pendu is answering.");
        setLoading(true);
        const body = {
            query: textToSend,
            country: profile?.country || "Canada",
            university: profile?.university || null,
            sessionId: sessionId,
        };
        try {
            const job = await startAnswerJob(body);
            setSessionId(job.session_id);
            setJobInUrl(job.job_id);
            await runJob(job.job_id);
        } catch (error: any) {
            if (error instanceof JobsUnavailableError) {
                await runDirect(body);
                return;
            }
            const message = error instanceof JobRequestError && (error.status === 401 || error.status === 403)
                ? "Your session has expired. Please [sign in again](/login?redirect=/chat)."
                : error instanceof JobRequestError && error.status === 429
                    ? error.message
                    : `Could not start the answer: ${error?.message || "Failed to fetch"}.`;
            updateLastAssistant(m => ({ ...m, content: message, streaming: false, progress: undefined, status: "error" }));
            setAnnouncement("The answer could not be started.");
            setLoading(false);
        }
    };

    const handleQuickQuestion = (q: string) => {
        setQuery(q);
        handleSend(undefined, q);
    };

    const toggleTrace = (index: number) => setOpenTrace(prev => {
        const next = new Set(prev);
        if (next.has(index)) next.delete(index);
        else next.add(index);
        return next;
    });

    return (
        <div className="max-w-4xl mx-auto px-4 h-full flex flex-col">
            <header className="pt-5 pb-3 md:pt-8 md:pb-4 shrink-0">
                <h1 className="text-xl md:text-2xl font-bold flex items-center gap-2">
                    <BookOpen className="h-6 w-6 text-primary" aria-hidden /> Ask Pendu
                </h1>
                <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
                    Answers from official IRCC pages, with sources. Information, not legal advice.
                </p>
            </header>

            {!isAuth && (
                <div className="mb-4 flex flex-wrap items-center justify-between gap-x-3 gap-y-2 rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-900 dark:border-blue-500/30 dark:bg-blue-950/40 dark:text-blue-200 shrink-0">
                    <div className="flex items-center gap-2">
                        <Lock className="h-4 w-4 shrink-0" aria-hidden />
                        <span>Sign in to ask questions. It&apos;s free.</span>
                    </div>
                    <div className="flex items-center gap-3 font-semibold">
                        <Link href="/login?redirect=/chat" className="underline-offset-2 hover:underline">Sign in</Link>
                        <Link href="/signup?redirect=/chat" className="underline-offset-2 hover:underline">Create an account</Link>
                    </div>
                </div>
            )}

            {/* Chat Area */}
            <div ref={scrollRef} onScroll={onScroll} className="flex-1 overflow-y-auto space-y-6 px-1 pb-4">
                {messages.length === 0 && (
                    <div className="py-12 text-center">
                        <p className="text-lg font-semibold text-slate-800 dark:text-slate-200">
                            What would you like to know about studying in Canada?
                        </p>
                        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
                            Study permits, work while studying, visitor visas and Express Entry. Try one of these:
                        </p>
                        <div className="mt-5 grid gap-2 sm:grid-cols-2 max-w-2xl mx-auto text-left">
                            {SUGGESTED_QUESTIONS.map(q => (
                                <button
                                    key={q}
                                    type="button"
                                    onClick={() => handleQuickQuestion(q)}
                                    className="min-h-11 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 px-4 py-2.5 text-sm text-slate-800 dark:text-slate-200 hover:border-primary hover:text-primary transition-colors"
                                >
                                    {q}
                                </button>
                            ))}
                        </div>
                    </div>
                )}

                {messages.map((msg, i) => (
                    <div
                        key={i}
                        className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                        data-testid={msg.role === "assistant" ? "assistant-message" : "user-message"}
                        data-status={msg.status}
                        data-steps={msg.steps?.join(",")}
                    >
                        <div className={`max-w-[85%] rounded-2xl p-4 ${msg.role === "user"
                                ? "bg-primary text-white rounded-br-none"
                                : "bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-bl-none shadow-sm"
                            }`}>
                            {msg.guardrail_blocked && (
                                <div className="mb-2.5 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-500/10 dark:text-amber-300 dark:border-amber-500/20">
                                    <ShieldAlert className="h-3.5 w-3.5" aria-hidden />
                                    <span>Declined by a safety check</span>
                                </div>
                            )}

                            {msg.role === "assistant" && msg.status === "error" && (
                                <div className="mb-2.5 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-red-50 text-red-800 border border-red-200 dark:bg-red-500/10 dark:text-red-300 dark:border-red-500/20">
                                    <AlertTriangle className="h-3.5 w-3.5" aria-hidden />
                                    <span>Answer not completed</span>
                                </div>
                            )}

                            {msg.role === "assistant" && msg.streaming && msg.progress && (
                                <div data-testid="job-progress" className="mb-2 flex items-center gap-2 text-xs text-slate-600 dark:text-slate-400">
                                    <span className="h-1.5 w-1.5 rounded-full bg-primary animate-pulse motion-reduce:animate-none" aria-hidden />
                                    <span>{msg.progress}…</span>
                                    {connection === "reconnecting" && i === messages.length - 1 && (
                                        <span data-testid="reconnecting" className="rounded-full bg-amber-50 dark:bg-amber-500/10 px-2 py-0.5 text-amber-800 dark:text-amber-300">
                                            Reconnecting
                                        </span>
                                    )}
                                </div>
                            )}

                            {/* M6.1: while the answer runs, the last few things done; afterwards the whole list, folded */}
                            {msg.role === "assistant" && msg.streaming && msg.trail && msg.trail.length > 0 && (
                                <ul data-testid="live-steps" className="mb-2 space-y-0.5 text-xs text-slate-500 dark:text-slate-400">
                                    {msg.trail.slice(-4).map(t => (
                                        <li key={t.id} className="flex gap-1.5"><span aria-hidden>✓</span><span>{t.label}</span></li>
                                    ))}
                                </ul>
                            )}

                            {msg.role === "assistant" ? (
                                <MarkdownMessage content={msg.content} isStreaming={msg.streaming} sources={msg.sources} />
                            ) : (
                                <div className="whitespace-pre-wrap text-sm leading-relaxed">
                                    {msg.content}
                                </div>
                            )}


                            {msg.role === "assistant" && msg.awaitingReply && (
                                <p data-testid="awaiting-reply" className="mt-2 text-xs text-slate-600 dark:text-slate-400">
                                    {i === messages.length - 1
                                        ? "I need this detail to answer. Reply below and I'll continue from here."
                                        : "Answered below."}
                                </p>
                            )}

                            {msg.role === "assistant" && !msg.streaming && msg.verification && msg.verification.length > 0 && (
                                <VerificationPanel parts={msg.verification}
                                    onAsk={!loading && i === messages.length - 1 ? handleQuickQuestion : undefined} />
                            )}

                            {/* Sources: every page the answer was written from. "Verified" belongs only to the parts the
                                evidence check passed (above): a fast answer's sources were not checked claim by claim */}
                            {msg.role === "assistant" && !msg.streaming && msg.sources && msg.sources.length > 0 && (
                                <div className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800 space-y-2">
                                    <p className="text-xs font-semibold text-slate-500 dark:text-slate-400 flex items-center gap-1">
                                        <BookOpen className="h-3.5 w-3.5" aria-hidden />
                                        Official sources
                                    </p>
                                    <div className="flex flex-wrap gap-2">
                                        {msg.sources.map((src, idx) => (
                                            <a
                                                key={idx}
                                                href={src.url}
                                                target="_blank"
                                                rel="noopener noreferrer"
                                                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 rounded-lg text-xs font-medium text-blue-700 dark:text-blue-400 border border-slate-200 dark:border-slate-700 transition-colors"
                                            >
                                                <ExternalLink className="h-3 w-3" aria-hidden />
                                                {/* Matches [Source N] in the answer: a page can be several sources ("1, 3") */}
                                                {Array.isArray(src.numbers) && src.numbers.length > 0
                                                    ? <span className="text-slate-500 dark:text-slate-400">{src.numbers.join(", ")}</span>
                                                    : typeof src.number === "number" && <span className="text-slate-500 dark:text-slate-400">{src.number}</span>}
                                                <span>{src.title || "Official IRCC page"}</span>
                                            </a>
                                        ))}
                                    </div>
                                </div>
                            )}

                            {msg.role === "assistant" && !msg.streaming && msg.trail && msg.trail.length > 0 && (
                                <details data-testid="answer-steps" className="mt-3 text-xs text-slate-600 dark:text-slate-400">
                                    <summary className="cursor-pointer select-none font-medium hover:text-slate-800 dark:hover:text-slate-200">
                                        How this answer was made ({plural(msg.trail.length, "step")})
                                    </summary>
                                    <ol className="mt-2 space-y-1 border-l border-slate-200 dark:border-slate-700 pl-3">
                                        {msg.trail.map((t, n) => (
                                            <li key={t.id}><span className="text-slate-500">{n + 1}.</span> {t.label}</li>
                                        ))}
                                    </ol>
                                </details>
                            )}

                            {/* Technical details: for administrators, per answer */}
                            {isAdmin && msg.role === "assistant" && !msg.streaming && msg.metrics && (
                                <div className="mt-3 pt-3 border-t border-slate-100 dark:border-slate-800">
                                    <button
                                        type="button"
                                        onClick={() => toggleTrace(i)}
                                        aria-expanded={openTrace.has(i)}
                                        className="text-xs font-medium text-slate-500 flex items-center gap-1 hover:text-primary transition-colors"
                                    >
                                        <Database className="h-3 w-3" aria-hidden />
                                        Technical details
                                        {openTrace.has(i) ? <ChevronUp className="h-3 w-3" aria-hidden /> : <ChevronDown className="h-3 w-3" aria-hidden />}
                                    </button>
                                    {openTrace.has(i) && (
                                        <div data-testid="trace" className="mt-2 p-3 bg-slate-50 dark:bg-slate-950 rounded-lg grid grid-cols-2 gap-2">
                                            <TraceItem icon={<Zap className="h-3 w-3" />} label="Path" value={msg.metrics.source || "—"} />
                                            <TraceItem icon={<Clock className="h-3 w-3" />} label="Time" value={msg.metrics.latency_ms ? `${(msg.metrics.latency_ms / 1000).toFixed(1)} s` : "—"} />
                                            <TraceItem icon={<ShieldCheck className="h-3 w-3" />} label="Retrieval confidence" value={msg.metrics.confidence_level ? `${msg.metrics.confidence_level} (${Math.round((msg.metrics.confidence || 0) * 100)}%)` : "—"} />
                                            <TraceItem icon={<FileText className="h-3 w-3" />} label="Passages used" value={typeof msg.metrics.retrieval_chunks === "number" ? String(msg.metrics.retrieval_chunks) : "—"} />
                                        </div>
                                    )}
                                </div>
                            )}
                        </div>
                    </div>
                ))}
            </div>

            {/* Screen readers hear when an answer starts and ends, not every streamed word */}
            <p role="status" aria-atomic="true" className="sr-only">{announcement}</p>

            {/* Input Area */}
            <form onSubmit={handleSend} className="shrink-0 pt-2 pb-6">
                <div className="relative flex items-end rounded-3xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 shadow-lg dark:shadow-none focus-within:ring-2 focus-within:ring-primary/40">
                    <label htmlFor="question" className="sr-only">Your question</label>
                    <textarea
                        id="question"
                        ref={inputRef}
                        rows={1}
                        value={query}
                        onChange={(e) => setQuery(e.target.value)}
                        onKeyDown={(e) => {
                            // Enter sends, Shift+Enter is a new line. Enter that confirms a character being composed
                            // (Hindi, Punjabi, Chinese... input methods) must not send a half-typed question.
                            if (e.key !== "Enter" || e.shiftKey || e.ctrlKey || e.metaKey || e.altKey) return;
                            e.preventDefault();
                            if (e.nativeEvent.isComposing || e.keyCode === 229 || e.repeat) return;
                            handleSend();
                        }}
                        placeholder="Ask about funds, work or documents"
                        className="flex-1 resize-none bg-transparent py-4 pl-5 pr-2 text-sm leading-6 placeholder:text-slate-500 focus:outline-none max-h-[168px]"
                    />
                    <div className="p-2 shrink-0">
                        {loading ? (
                            <button
                                type="button"
                                onClick={handleStop}
                                data-testid="stop-button"
                                aria-label="Stop the answer"
                                title="Stop the answer"
                                className="h-10 w-10 flex items-center justify-center rounded-full bg-slate-700 text-white hover:bg-slate-800 transition-transform active:scale-95"
                            >
                                <Square className="h-3.5 w-3.5 fill-current" aria-hidden />
                            </button>
                        ) : (
                            <button
                                type="submit"
                                disabled={!query.trim()}
                                aria-label="Send question"
                                title="Send question"
                                className="h-10 w-10 flex items-center justify-center rounded-full bg-primary text-white disabled:opacity-40 transition-transform active:scale-95 disabled:cursor-not-allowed shadow-md"
                            >
                                <Send className="h-4 w-4" aria-hidden />
                            </button>
                        )}
                    </div>
                </div>
                <p className="mt-2 px-4 text-xs text-slate-500 dark:text-slate-400 hidden sm:block">
                    Enter to send, Shift+Enter for a new line. Check important details on canada.ca or with a licensed consultant (RCIC).
                </p>
            </form>
        </div>
    );
}

function TraceItem({ icon, label, value }: { icon: any; label: string; value: string }) {
    return (
        <div className="flex items-center gap-2">
            <div className="text-slate-400" aria-hidden>{icon}</div>
            <div className="flex flex-col">
                <span className="text-[10px] text-slate-500 font-semibold">{label}</span>
                <span className="text-xs font-mono text-slate-700 dark:text-slate-300">{value}</span>
            </div>
        </div>
    );
}
