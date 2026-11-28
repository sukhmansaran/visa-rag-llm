/**
 * Past chats: the signed-in user's saved conversations (backend /api/v1/chat/sessions). Opening one shows it again;
 * asking a question with its session id continues it, since the server loads the history by session.
 */

import { apiFetch } from "@/lib/auth";
import type { SourceRef } from "@/components/MarkdownMessage";

export interface ChatSummary {
    session_id: string;
    title: string;
    last_at: string;
    messages: number;
}

export interface SavedMessage {
    id: number;
    role: "user" | "assistant";
    content: string;
    sources: SourceRef[];
    created_at: string;
}

export interface SavedChat {
    session_id: string;
    title: string;
    messages: SavedMessage[];
    awaiting_reply: boolean;
}

export class ChatNotFoundError extends Error {}

async function failure(response: Response, what: string): Promise<Error> {
    if (response.status === 404) return new ChatNotFoundError("This conversation no longer exists.");
    if (response.status === 401) return new Error("Your session has expired. Please sign in again.");
    return new Error(`Couldn't ${what} (error ${response.status}). Please try again.`);
}

export async function listChats(): Promise<ChatSummary[]> {
    const response = await apiFetch("/api/v1/chat/sessions", { cache: "no-store" });
    if (!response.ok) throw await failure(response, "load your past chats");
    return (await response.json()).sessions ?? [];
}

export async function loadChat(sessionId: string): Promise<SavedChat> {
    const response = await apiFetch(`/api/v1/chat/sessions/${encodeURIComponent(sessionId)}`, { cache: "no-store" });
    if (!response.ok) throw await failure(response, "open this conversation");
    return response.json();
}

export async function deleteChat(sessionId: string): Promise<void> {
    const response = await apiFetch(`/api/v1/chat/sessions/${encodeURIComponent(sessionId)}`, { method: "DELETE" });
    if (!response.ok && response.status !== 404) throw await failure(response, "delete this conversation");
}

/** "Today", "Yesterday", "Mon", or "Nov 20" (with the year when it isn't this one). Stored times are UTC. */
export function whenLabel(iso: string, now: Date = new Date()): string {
    const at = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
    const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
    const days = Math.round((day(now) - day(at)) / 86_400_000);
    if (days <= 0) return "Today";
    if (days === 1) return "Yesterday";
    if (days < 7) return at.toLocaleDateString("en-CA", { weekday: "long" });
    return at.toLocaleDateString("en-CA", at.getFullYear() === now.getFullYear()
        ? { month: "short", day: "numeric" } : { month: "short", day: "numeric", year: "numeric" });
}
