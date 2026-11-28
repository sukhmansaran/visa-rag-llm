"use client";

import { useEffect, useRef, useState } from "react";
import { Loader2, Plus, Trash2, X } from "lucide-react";
import { ChatSummary, deleteChat, listChats, whenLabel } from "@/lib/chats";

interface PastChatsProps {
    open: boolean;
    currentSessionId: string | null;
    onClose: () => void;
    onOpenChat: (sessionId: string) => void;
    onNewChat: () => void;
    onDeleted: (sessionId: string) => void;
}

/**
 * "Past chats": the user's saved conversations, newest first. Choosing one opens it in the chat, where a new
 * question continues it. A panel from the right; the whole screen on a phone.
 */
export function PastChats({ open, currentSessionId, onClose, onOpenChat, onNewChat, onDeleted }: PastChatsProps) {
    const [chats, setChats] = useState<ChatSummary[] | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [confirming, setConfirming] = useState<string | null>(null);
    const [deleting, setDeleting] = useState<string | null>(null);
    const panelRef = useRef<HTMLDivElement>(null);

    useEffect(() => {
        if (!open) return;
        setChats(null);
        setError(null);
        setConfirming(null);
        listChats().then(setChats).catch((e: Error) => setError(e.message));
    }, [open]);

    // The open panel takes the keyboard: focus moves into it once, when it opens, and Escape closes it. onClose is
    // read through a ref: the page passes a new function on every render, which must not move the focus again.
    const onCloseRef = useRef(onClose);
    onCloseRef.current = onClose;
    useEffect(() => {
        if (!open) return;
        panelRef.current?.querySelector<HTMLElement>("[data-autofocus]")?.focus();
        const onKey = (e: KeyboardEvent) => {
            if (e.key === "Escape") onCloseRef.current();
        };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [open]);

    if (!open) return null;

    const remove = async (sessionId: string) => {
        setDeleting(sessionId);
        try {
            await deleteChat(sessionId);
            setChats(prev => prev?.filter(c => c.session_id !== sessionId) ?? null);
            onDeleted(sessionId);
        } catch (e: any) {
            setError(e?.message || "Couldn't delete this conversation.");
        } finally {
            setDeleting(null);
            setConfirming(null);
        }
    };

    return (
        <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-labelledby="past-chats-title">
            <div className="absolute inset-0 bg-black/40" onClick={onClose} aria-hidden />
            <div ref={panelRef} data-testid="past-chats"
                className="absolute inset-y-0 right-0 w-full sm:w-[400px] bg-background border-l border-line flex flex-col shadow-[-20px_0_50px_-30px_rgba(0,0,0,0.5)]">
                <div className="flex items-center justify-between px-5 pt-5 pb-3">
                    <h2 id="past-chats-title" className="font-display text-[26px] font-semibold">Past chats</h2>
                    <button type="button" onClick={onClose} aria-label="Close past chats" data-autofocus
                        className="h-10 w-10 -mr-2 flex items-center justify-center rounded-full hover:bg-surface-muted">
                        <X className="h-5 w-5" aria-hidden />
                    </button>
                </div>
                <div className="px-5 pb-4">
                    <button type="button" onClick={onNewChat}
                        className="w-full min-h-11 inline-flex items-center justify-center gap-2 rounded-full bg-accent text-accent-ink text-sm font-bold hover:bg-accent-strong transition-colors">
                        <Plus className="h-4 w-4" aria-hidden /> New chat
                    </button>
                </div>

                <div className="flex-1 overflow-y-auto px-5 pb-6">
                    {error && <p role="alert" className="mb-3 rounded-lg bg-danger-tint p-3 text-sm text-danger">{error}</p>}
                    {chats === null && !error && (
                        <p className="flex items-center gap-2 text-sm text-muted"><Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Loading…</p>
                    )}
                    {chats?.length === 0 && (
                        <p className="text-sm text-muted">No saved chats yet. Your questions and Pendu&apos;s answers appear here.</p>
                    )}
                    {chats && chats.length > 0 && (
                        <ul className="border-t border-line">
                            {chats.map(chat => {
                                const current = chat.session_id === currentSessionId;
                                return (
                                    <li key={chat.session_id} data-testid="past-chat" className="border-b border-line">
                                        {confirming === chat.session_id ? (
                                            <div className="py-3 space-y-2">
                                                <p className="text-sm">Delete <span className="font-semibold">“{chat.title}”</span>? This can&apos;t be undone.</p>
                                                <div className="flex gap-2">
                                                    <button type="button" onClick={() => remove(chat.session_id)} disabled={deleting !== null}
                                                        className="min-h-9 px-4 rounded-full bg-danger text-background text-xs font-bold disabled:opacity-50">
                                                        {deleting === chat.session_id ? "Deleting…" : "Delete"}
                                                    </button>
                                                    <button type="button" onClick={() => setConfirming(null)}
                                                        className="min-h-9 px-4 rounded-full border border-line text-xs font-semibold hover:bg-surface-muted">
                                                        Cancel
                                                    </button>
                                                </div>
                                            </div>
                                        ) : (
                                            <div className="flex items-start gap-1">
                                                <button type="button" onClick={() => onOpenChat(chat.session_id)}
                                                    aria-current={current ? "true" : undefined}
                                                    className="group flex-1 min-w-0 py-3 text-left">
                                                    <span className={`block font-display italic text-[17px] leading-snug group-hover:text-accent ${current ? "text-accent" : ""}`}>
                                                        {chat.title}
                                                    </span>
                                                    <span className="mt-1 block text-xs text-subtle">
                                                        {whenLabel(chat.last_at)}{current && " · Open now"}
                                                    </span>
                                                </button>
                                                <button type="button" onClick={() => setConfirming(chat.session_id)}
                                                    aria-label={`Delete “${chat.title}”`}
                                                    className="mt-2 h-9 w-9 shrink-0 flex items-center justify-center rounded-full text-subtle hover:text-danger hover:bg-danger-tint">
                                                    <Trash2 className="h-4 w-4" aria-hidden />
                                                </button>
                                            </div>
                                        )}
                                    </li>
                                );
                            })}
                        </ul>
                    )}
                </div>
            </div>
        </div>
    );
}
