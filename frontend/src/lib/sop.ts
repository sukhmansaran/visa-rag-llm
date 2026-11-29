/**
 * Statement of purpose drafts (backend /api/v1/documents): a user keeps several, one per school or program. A new
 * draft is written by the local model and streamed (POST /documents/sop/generate/stream) so the page shows the words
 * as they come; the finished draft arrives cleaned and already saved.
 */

import { apiFetch } from "@/lib/auth";
import { api } from "@/lib/api";

export type SopLevel = "Diploma" | "Bachelors" | "Masters" | "PhD";

export const SOP_LEVELS: { value: SopLevel; label: string }[] = [
    { value: "Diploma", label: "College diploma or certificate" },
    { value: "Bachelors", label: "Bachelor's degree" },
    { value: "Masters", label: "Master's degree" },
    { value: "PhD", label: "Doctorate (PhD)" },
];

/** What the statement should say. Only university and program are required. */
export interface SopRequest {
    university: string;
    program: string;
    level: SopLevel | "";
    field: string;
    background: string;
    experience: string;
    research: string;
    achievements: string;
    goals: string;
    why_program: string;
    why_canada: string;
    home_ties: string;
    additional_info: string;
}

export const EMPTY_SOP_REQUEST: SopRequest = {
    university: "", program: "", level: "", field: "", background: "", experience: "", research: "",
    achievements: "", goals: "", why_program: "", why_canada: "", home_ties: "", additional_info: "",
};

export interface SopDocument {
    id: number;
    title: string | null;
    details: Partial<SopRequest> | null;
    content: string;
    version: number;
    created_at: string;
    updated_at: string;
}

export interface SopSummary {
    id: number;
    title: string | null;
    created_at: string;
    updated_at?: string | null;
}

export type SopStreamEvent =
    | { type: "chunk"; content: string }
    | { type: "restart" }
    | { type: "done"; document: SopDocument }
    | { type: "error"; message: string };

export const listDrafts = () => api<SopSummary[]>("/api/v1/documents?document_type=sop"); // newest first
export const loadDraft = (id: number) => api<SopDocument>(`/api/v1/documents/sop/${id}`);
export const saveDraft = (id: number, content: string) =>
    api<SopDocument>(`/api/v1/documents/sop/${id}`, { method: "PUT", json: { content } });
export const deleteDraft = (id: number) => api<null>(`/api/v1/documents/${id}`, { method: "DELETE" });

/** The profile's level ("masters", "bachelor") as the form's value. */
export function levelFromProfile(value?: string | null): SopLevel | "" {
    const v = (value || "").toLowerCase();
    if (v.startsWith("phd") || v.startsWith("doctor")) return "PhD";
    if (v.startsWith("master")) return "Masters";
    if (v.startsWith("bachelor")) return "Bachelors";
    if (v.startsWith("diploma") || v.includes("certificate")) return "Diploma";
    return "";
}

/** Only what was filled in: an empty field is left out, and the draft marks it [for the student to add]. */
function body(request: SopRequest): Record<string, string> {
    return Object.fromEntries(Object.entries(request).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v));
}

/** Write a draft and pass each event on as it arrives. Resolves when the stream ends. */
export async function streamDraft(request: SopRequest, onEvent: (event: SopStreamEvent) => void,
                                  signal?: AbortSignal): Promise<void> {
    const response = await apiFetch("/api/v1/documents/sop/generate/stream", {
        method: "POST", body: JSON.stringify(body(request)), signal,
    });
    if (!response.ok || !response.body) {
        const detail = await response.json().then(b => b?.detail).catch(() => null);
        const message = typeof detail === "string" ? detail
            : Array.isArray(detail) && typeof detail[0]?.msg === "string" ? detail[0].msg
            : response.status === 429 ? "Too many requests in a short time. Please wait a minute and try again."
            : `The draft couldn't be started (error ${response.status}). Please try again in a minute.`;
        onEvent({ type: "error", message });
        return;
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
        const blocks = buffer.split("\n\n");
        buffer = blocks.pop() ?? "";
        for (const block of blocks) {
            const data = block.split("\n").filter(l => l.startsWith("data: ")).map(l => l.slice(6)).join("");
            if (!data) continue;
            try {
                onEvent(JSON.parse(data));
            } catch {
                // a malformed event is skipped rather than ending the draft
            }
        }
    }
}

const HEADING_LINE = /^\s*(#{1,6}\s+.*|(\*\*|__)[^*_\n]{1,80}\2:?|(statement of purpose|personal statement)\s*:?)\s*$/i;

/**
 * What the page shows while the model writes: heading and title lines left out and Markdown markers hidden, as the
 * server does for the saved draft (sop_generator.clean_sop), so the text doesn't jump when the saved draft replaces it.
 */
export function readableWhileWriting(text: string): string {
    return text.split("\n").filter(line => !HEADING_LINE.test(line)).join("\n")
        .replace(/\*\*|__/g, "").replace(/\n{3,}/g, "\n\n").replace(/^\s+/, "");
}

export const wordCount = (text: string) => (text.trim() ? text.trim().split(/\s+/).length : 0);
