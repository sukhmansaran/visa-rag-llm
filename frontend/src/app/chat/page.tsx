"use client";

import { useState, useEffect, useRef } from "react";
import {
    Send, ChevronDown, ChevronUp, Database, Zap, Clock, ExternalLink, ShieldCheck, ShieldAlert, FileText,
    Lock, AlertTriangle, Square, History, Plus,
} from "lucide-react";
import Link from "next/link";
import { MarkdownMessage, SourceRef } from "@/components/MarkdownMessage";
import { PastChats } from "@/components/PastChats";
import { ChatNotFoundError, loadChat, SavedChat } from "@/lib/chats";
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

/** A check-state chip: the colour and the word say the same thing (never colour alone). */
function StateChip({ kind, children }: { kind: "ok" | "part" | "absent"; children: React.ReactNode }) {
    const style = kind === "ok" ? "bg-ok-tint text-ok" : kind === "part" ? "bg-part-tint text-part" : "bg-absent-tint text-absent";
    const mark = kind === "ok" ? "✓" : kind === "part" ? "◐" : "○";
    return (
        <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-bold ${style}`}>
            <span aria-hidden>{mark}</span><span>{children}</span>
        </span>
    );
}

/**
 * The margin notes (design: "Study notes"). M6.2: what the check found for each part, with its quote and source;
 * M6.3: parts the time budget didn't reach, with a button that asks them next (`onAsk`). Beside the answer on wide
 * screens, under it on a phone.
 */
function VerificationPanel({ parts, onAsk }: { parts: CheckedPart[]; onAsk?: (question: string) => void }) {
    const checked = parts.filter(p => p.status === "verified" || p.status === "partially_verified");
    const unchecked = parts.filter(p => p.status === "not_covered" || p.status === "unverified");
    const notReached = parts.filter(p => p.status === "not_reached");
    return (
        <aside data-testid="verification" aria-label="What was checked" className="space-y-3 text-sm">
            {checked.map((p, n) => (
                <div key={n} data-testid="checked-part"
                    className={`bg-note border-t-[3px] px-3.5 py-3 ${p.status === "verified" ? "border-ok" : "border-part"}`}>
                    <StateChip kind={p.status === "verified" ? "ok" : "part"}>
                        {p.status === "verified" ? "Verified" : "Partly checked"}
                    </StateChip>
                    {parts.length > 1 && <p className="mt-2 text-xs text-muted">{p.part}</p>}
                    {p.quote && (
                        <blockquote className="mt-2 font-display italic text-[15px] leading-snug text-foreground">“{p.quote}”</blockquote>
                    )}
                    {p.source && (p.source.url ? (
                        <a href={p.source.url} target="_blank" rel="noopener noreferrer"
                            className="mt-2 inline-flex items-start gap-1 text-xs text-accent underline decoration-accent/30 underline-offset-[3px] hover:decoration-accent">
                            <ExternalLink className="h-3 w-3 mt-0.5 shrink-0" aria-hidden />{p.source.title}
                        </a>
                    ) : <p className="mt-2 text-xs text-subtle">{p.source.title}</p>)}
                    {p.retried && <p className="mt-1 text-xs text-subtle">Found on a second attempt</p>}
                </div>
            ))}
            {unchecked.length > 0 && (
                <div data-testid="could-not-verify" className="bg-note border-t-[3px] border-absent px-3.5 py-3 space-y-2">
                    <StateChip kind="absent">Couldn&apos;t verify</StateChip>
                    <ul className="space-y-1.5 text-muted">
                        {unchecked.map((p, n) => (
                            <li key={n}><span className="text-foreground">{p.part}</span> {UNCHECKED_TEXT[p.status]}</li>
                        ))}
                    </ul>
                </div>
            )}
            {notReached.length > 0 && (
                <div data-testid="not-reached" className="bg-note border-t-[3px] border-part px-3.5 py-3 space-y-2">
                    <StateChip kind="part">Ran out of time</StateChip>
                    <ul className="space-y-1 text-foreground">
                        {notReached.map((p, n) => <li key={n}>{p.part}</li>)}
                    </ul>
                    {onAsk && (
                        <button type="button" data-testid="check-the-rest" onClick={() => onAsk(notReached.map(p => p.part).join(" "))}
                            className="min-h-9 rounded-full bg-accent text-accent-ink px-4 py-1.5 text-xs font-bold hover:bg-accent-strong transition-colors">
                            Check {notReached.length === 1 ? "this part" : "these parts"} now
                        </button>
                    )}
                </div>
            )}
        </aside>
    );
}

const JOB_PARAM = "job";
// The open conversation's session id: a reload (or a bookmark) shows the same chat again
const CHAT_PARAM = "chat";

function setParamInUrl(name: string, value: string | null) {
    const url = new URL(window.location.href);
    if (value) url.searchParams.set(name, value);
    else url.searchParams.delete(name);
    window.history.replaceState(null, "", url.pathname + url.search);
}

const setJobInUrl = (jobId: string | null) => setParamInUrl(JOB_PARAM, jobId);
const setChatInUrl = (sessionId: string | null) => setParamInUrl(CHAT_PARAM, sessionId);

const NOT_SAVED = "No answer was saved for this question: it was stopped or didn't finish. You can ask it again below.";

/**
 * A saved conversation as chat messages. Only text and sources are stored: what each check found (the margin notes)
 * and how the answer was made are shown live, never saved. `answerRunning`: the last question's answer is still
 * being written (a reload mid-answer), so it gets no "not saved" note; the running job adds its answer.
 */
function savedToMessages(chat: SavedChat, answerRunning: boolean): Message[] {
    const out: Message[] = [];
    chat.messages.forEach((m, i) => {
        if (m.role === "assistant") {
            out.push({ role: "assistant", content: m.content, sources: m.sources, status: "done" });
            return;
        }
        out.push({ role: "user", content: m.content });
        const answered = chat.messages[i + 1]?.role === "assistant";
        const last = i === chat.messages.length - 1;
        if (!answered && !(last && answerRunning)) out.push({ role: "assistant", content: NOT_SAVED, status: "error" });
    });
    const final = out[out.length - 1];
    if (chat.awaiting_reply && final?.role === "assistant") final.awaitingReply = true;
    return out;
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
    const [pastOpen, setPastOpen] = useState(false);
    const [chatNotice, setChatNotice] = useState<string | null>(null);
    const pastButtonRef = useRef<HTMLButtonElement>(null);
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
            if (session) {
                setSessionId(session);
                setChatInUrl(session);
            }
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

    /** Show a saved conversation; questions asked next continue it. */
    const showChat = async (id: string, answerRunning = false): Promise<boolean> => {
        try {
            const chat = await loadChat(id);
            stickToBottom.current = true;
            setMessages(savedToMessages(chat, answerRunning));
            setOpenTrace(new Set());
            setSessionId(id);
            setChatInUrl(id);
            setChatNotice(null);
            return true;
        } catch (error: any) {
            if (error instanceof ChatNotFoundError) setChatInUrl(null);
            setChatNotice(error?.message || "Couldn't open this conversation.");
            return false;
        }
    };

    const closePastChats = () => {
        setPastOpen(false);
        pastButtonRef.current?.focus();
    };

    const openPastChat = async (id: string) => {
        if (loading) return;
        setPastOpen(false);
        if (await showChat(id)) setAnnouncement("Conversation opened.");
        inputRef.current?.focus();
    };

    const startNewChat = () => {
        if (loading) return;
        setPastOpen(false);
        setMessages([]);
        setOpenTrace(new Set());
        setSessionId(null);
        setChatInUrl(null);
        setChatNotice(null);
        setAnnouncement("New chat.");
        inputRef.current?.focus();
    };

    // After a reload: show the open conversation again (its id is in the URL), then re-attach to the answer that
    // was running, if any (its question is already saved, so the order stays right)
    useEffect(() => {
        const params = new URL(window.location.href).searchParams;
        const chatId = params.get(CHAT_PARAM);
        const jobId = params.get(JOB_PARAM);
        if (!isAuthenticated() || (!chatId && !jobId)) return;
        (async () => {
            if (chatId) await showChat(chatId, Boolean(jobId));
            if (!jobId) return;
            setMessages(prev => [...prev, { role: "assistant", content: "", streaming: true, status: "running" }]);
            await runJob(jobId);
        })();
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
            setChatInUrl(job.session_id);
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
        <div className="relative max-w-[1000px] mx-auto h-full flex flex-col">
            <header className="px-4 md:px-8 pt-5 pb-3 md:pt-9 md:pb-5 shrink-0 flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
                <div>
                    <h1 className="font-display text-[30px] md:text-[36px] leading-tight font-semibold tracking-tight">Ask Pendu</h1>
                    <p className="mt-1 text-sm text-muted">
                        Answers from official IRCC pages, with sources. Information, not legal advice.
                    </p>
                </div>
                {isAuth && (
                    <div className="flex items-center gap-2 md:pt-2">
                        {messages.length > 0 && (
                            <button type="button" onClick={startNewChat} disabled={loading}
                                title={loading ? "Wait for the answer to finish, or stop it" : undefined}
                                className="min-h-10 inline-flex items-center gap-1.5 px-3.5 rounded-full border border-line text-sm font-semibold hover:border-accent hover:text-accent disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
                                <Plus className="h-4 w-4" aria-hidden /> New chat
                            </button>
                        )}
                        <button type="button" ref={pastButtonRef} onClick={() => setPastOpen(true)} disabled={loading}
                            aria-haspopup="dialog"
                            title={loading ? "Wait for the answer to finish, or stop it" : undefined}
                            className="min-h-10 inline-flex items-center gap-1.5 px-3.5 rounded-full border border-line text-sm font-semibold hover:border-accent hover:text-accent disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
                            <History className="h-4 w-4" aria-hidden /> Past chats
                        </button>
                    </div>
                )}
            </header>

            <PastChats open={pastOpen} currentSessionId={sessionId} onClose={closePastChats}
                onOpenChat={openPastChat} onNewChat={startNewChat}
                onDeleted={(id) => { if (id === sessionId) startNewChat(); }} />

            {chatNotice && (
                <p role="alert" className="mx-4 md:mx-8 mb-4 rounded-lg bg-part-tint px-4 py-3 text-sm text-part shrink-0">{chatNotice}</p>
            )}

            {!isAuth && (
                <div className="mx-4 md:mx-8 mb-4 flex flex-wrap items-center justify-between gap-x-3 gap-y-2 bg-note border-t-[3px] border-accent px-4 py-3 text-sm shrink-0">
                    <div className="flex items-center gap-2">
                        <Lock className="h-4 w-4 shrink-0 text-accent" aria-hidden />
                        <span>Sign in to ask questions. It&apos;s free.</span>
                    </div>
                    <div className="flex items-center gap-4 font-semibold text-accent">
                        <Link href="/login?redirect=/chat" className="underline underline-offset-[3px]">Sign in</Link>
                        <Link href="/signup?redirect=/chat" className="underline underline-offset-[3px]">Create an account</Link>
                    </div>
                </div>
            )}

            {/* The conversation runs under the floating question box (pb-44), which is frosted so the page shows through */}
            <div ref={scrollRef} onScroll={onScroll} className="flex-1 overflow-y-auto px-4 md:px-8 pb-44 space-y-10">
                {messages.length === 0 && (
                    <div className="pt-4 md:pt-8 max-w-2xl">
                        <h2 className="font-display text-2xl md:text-[28px] leading-snug">
                            What would you like to know about studying in Canada?
                        </h2>
                        <p className="mt-2 text-sm text-muted">
                            Study permits, work while studying, visitor visas and Express Entry. Try one of these:
                        </p>
                        <ul className="mt-6 border-t border-line">
                            {SUGGESTED_QUESTIONS.map(q => (
                                <li key={q} className="border-b border-line">
                                    <button
                                        type="button"
                                        onClick={() => handleQuickQuestion(q)}
                                        className="group w-full min-h-12 py-3 flex items-center justify-between gap-4 text-left font-display italic text-lg hover:text-accent transition-colors"
                                    >
                                        <span>{q}</span>
                                        <span aria-hidden className="not-italic font-sans text-accent transition-transform group-hover:translate-x-1 motion-reduce:transition-none">→</span>
                                    </button>
                                </li>
                            ))}
                        </ul>
                    </div>
                )}

                {messages.map((msg, i) => msg.role === "user" ? (
                    <div key={i} data-testid="user-message" className="max-w-[65ch]">
                        <p className="text-xs font-bold uppercase tracking-[0.08em] text-accent">You asked</p>
                        <p className="mt-1 font-display italic text-xl md:text-[22px] leading-snug whitespace-pre-wrap">{msg.content}</p>
                    </div>
                ) : (
                    <div
                        key={i}
                        data-testid="assistant-message"
                        data-status={msg.status}
                        data-steps={msg.steps?.join(",")}
                        className={!msg.streaming && msg.verification && msg.verification.length > 0
                            ? "grid gap-x-10 gap-y-5 lg:grid-cols-[minmax(0,1fr)_280px]" : "max-w-[70ch]"}
                    >
                        <div className="min-w-0">
                            {msg.guardrail_blocked && (
                                <div className="mb-3 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-part-tint text-part">
                                    <ShieldAlert className="h-3.5 w-3.5" aria-hidden />
                                    <span>Declined by a safety check</span>
                                </div>
                            )}

                            {msg.status === "error" && (
                                <div className="mb-3 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-danger-tint text-danger">
                                    <AlertTriangle className="h-3.5 w-3.5" aria-hidden />
                                    <span>Answer not completed</span>
                                </div>
                            )}

                            {msg.streaming && msg.progress && (
                                <div data-testid="job-progress" className="mb-2 flex items-center gap-2 text-sm text-muted">
                                    <span className="h-2 w-2 rounded-full bg-hi animate-pulse motion-reduce:animate-none" aria-hidden />
                                    <span>{msg.progress}…</span>
                                    {connection === "reconnecting" && i === messages.length - 1 && (
                                        <span data-testid="reconnecting" className="rounded-full bg-part-tint px-2 py-0.5 text-xs font-bold text-part">
                                            Reconnecting
                                        </span>
                                    )}
                                </div>
                            )}

                            {/* M6.1: while the answer runs, the last few things done; afterwards the whole list, folded */}
                            {msg.streaming && msg.trail && msg.trail.length > 0 && (
                                <ul data-testid="live-steps" className="mb-3 space-y-0.5 text-xs text-subtle">
                                    {msg.trail.slice(-4).map(t => (
                                        <li key={t.id} className="flex gap-1.5"><span aria-hidden className="text-ok">✓</span><span>{t.label}</span></li>
                                    ))}
                                </ul>
                            )}

                            <MarkdownMessage content={msg.content} isStreaming={msg.streaming} sources={msg.sources} />

                            {msg.awaitingReply && (
                                <p data-testid="awaiting-reply" className="mt-3 text-sm text-muted">
                                    {i === messages.length - 1
                                        ? "I need this detail to answer. Reply below and I'll continue from here."
                                        : "Answered below."}
                                </p>
                            )}

                            {/* Sources: every page the answer was written from. "Verified" belongs only to the parts the
                                evidence check passed (the margin notes): a fast answer's sources were not checked claim by claim */}
                            {!msg.streaming && msg.sources && msg.sources.length > 0 && (
                                <div className="mt-5 pt-3 border-t border-line flex flex-wrap items-baseline gap-x-5 gap-y-2 text-sm">
                                    <p className="basis-full text-xs font-bold uppercase tracking-[0.08em] text-subtle">Official sources</p>
                                    {msg.sources.map((src, idx) => (
                                        <a
                                            key={idx}
                                            href={src.url}
                                            target="_blank"
                                            rel="noopener noreferrer"
                                            className="inline-flex items-baseline gap-1.5 text-accent underline decoration-accent/30 underline-offset-[3px] hover:decoration-accent"
                                        >
                                            {/* Matches [Source N] in the answer: a page can be several sources ("1, 3") */}
                                            {Array.isArray(src.numbers) && src.numbers.length > 0
                                                ? <span className="text-xs tabular-nums text-subtle">{src.numbers.join(", ")}</span>
                                                : typeof src.number === "number" && <span className="text-xs tabular-nums text-subtle">{src.number}</span>}
                                            <span>{src.title || "Official IRCC page"}</span>
                                        </a>
                                    ))}
                                </div>
                            )}

                            {!msg.streaming && msg.trail && msg.trail.length > 0 && (
                                <details data-testid="answer-steps" className="mt-3 text-sm text-muted">
                                    <summary className="cursor-pointer select-none hover:text-foreground">
                                        How this answer was made ({plural(msg.trail.length, "step")})
                                    </summary>
                                    <ol className="mt-2 space-y-1 border-l-2 border-note-line pl-3 text-xs">
                                        {msg.trail.map((t, n) => (
                                            <li key={t.id}><span className="text-subtle tabular-nums">{n + 1}.</span> {t.label}</li>
                                        ))}
                                    </ol>
                                </details>
                            )}

                            {/* Technical details: for administrators, per answer */}
                            {isAdmin && !msg.streaming && msg.metrics && (
                                <div className="mt-3">
                                    <button
                                        type="button"
                                        onClick={() => toggleTrace(i)}
                                        aria-expanded={openTrace.has(i)}
                                        className="text-xs font-medium text-subtle flex items-center gap-1 hover:text-accent transition-colors"
                                    >
                                        <Database className="h-3 w-3" aria-hidden />
                                        Technical details
                                        {openTrace.has(i) ? <ChevronUp className="h-3 w-3" aria-hidden /> : <ChevronDown className="h-3 w-3" aria-hidden />}
                                    </button>
                                    {openTrace.has(i) && (
                                        <div data-testid="trace" className="mt-2 p-3 bg-surface-muted grid grid-cols-2 gap-2">
                                            <TraceItem icon={<Zap className="h-3 w-3" />} label="Path" value={msg.metrics.source || "—"} />
                                            <TraceItem icon={<Clock className="h-3 w-3" />} label="Time" value={msg.metrics.latency_ms ? `${(msg.metrics.latency_ms / 1000).toFixed(1)} s` : "—"} />
                                            <TraceItem icon={<ShieldCheck className="h-3 w-3" />} label="Retrieval confidence" value={msg.metrics.confidence_level ? `${msg.metrics.confidence_level} (${Math.round((msg.metrics.confidence || 0) * 100)}%)` : "—"} />
                                            <TraceItem icon={<FileText className="h-3 w-3" />} label="Passages used" value={typeof msg.metrics.retrieval_chunks === "number" ? String(msg.metrics.retrieval_chunks) : "—"} />
                                        </div>
                                    )}
                                </div>
                            )}
                        </div>

                        {!msg.streaming && msg.verification && msg.verification.length > 0 && (
                            <VerificationPanel parts={msg.verification}
                                onAsk={!loading && i === messages.length - 1 ? handleQuickQuestion : undefined} />
                        )}
                    </div>
                ))}
            </div>

            {/* Screen readers hear when an answer starts and ends, not every streamed word */}
            <p role="status" aria-atomic="true" className="sr-only">{announcement}</p>

            {/* The question box floats over the end of the page, on a frosted ground */}
            <form onSubmit={handleSend} className="absolute inset-x-0 bottom-0 px-4 md:px-8 pb-4 md:pb-5">
                <div className="frosted flex items-end rounded-2xl border border-line shadow-[0_10px_30px_-14px_rgba(59,29,69,0.35)] focus-within:ring-2 focus-within:ring-accent/40">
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
                        className="flex-1 resize-none bg-transparent py-4 pl-5 pr-2 text-[15px] leading-6 placeholder:font-display placeholder:italic placeholder:text-[17px] placeholder:text-subtle focus:outline-none focus-visible:outline-none max-h-[168px]"
                    />
                    <div className="p-2 shrink-0">
                        {loading ? (
                            <button
                                type="button"
                                onClick={handleStop}
                                data-testid="stop-button"
                                aria-label="Stop the answer"
                                title="Stop the answer"
                                className="h-10 w-10 flex items-center justify-center rounded-full bg-foreground text-background hover:opacity-90 transition-transform active:scale-95"
                            >
                                <Square className="h-3.5 w-3.5 fill-current" aria-hidden />
                            </button>
                        ) : (
                            <button
                                type="submit"
                                disabled={!query.trim()}
                                aria-label="Send question"
                                title="Send question"
                                className="h-10 px-4 flex items-center justify-center gap-2 rounded-full bg-accent text-accent-ink text-sm font-bold hover:bg-accent-strong disabled:opacity-40 transition-transform active:scale-95 disabled:cursor-not-allowed"
                            >
                                <span className="hidden sm:inline" aria-hidden>Ask</span>
                                <Send className="h-4 w-4" aria-hidden />
                            </button>
                        )}
                    </div>
                </div>
                <p className="mt-2 px-2 text-xs text-subtle hidden sm:block">
                    Enter to send, Shift+Enter for a new line. Check important details on canada.ca or with a licensed consultant (RCIC).
                </p>
            </form>
        </div>
    );
}

function TraceItem({ icon, label, value }: { icon: any; label: string; value: string }) {
    return (
        <div className="flex items-center gap-2">
            <div className="text-subtle" aria-hidden>{icon}</div>
            <div className="flex flex-col">
                <span className="text-[11px] text-subtle font-semibold">{label}</span>
                <span className="text-xs font-mono text-foreground">{value}</span>
            </div>
        </div>
    );
}
