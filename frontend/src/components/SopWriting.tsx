"use client";

import { useEffect, useRef, useState } from "react";
import { Square } from "lucide-react";
import { readableWhileWriting, wordCount } from "@/lib/sop";

interface SopWritingProps {
    text: string;            // what the model has written so far (raw)
    startedAt: number;       // Date.now() when the draft was asked for
    restarted: boolean;      // the first attempt was too short and the draft started again
    onStop: () => void;
}

/** What is happening before the first words: the model can take a while to start on this computer. */
function waitingStage(seconds: number): string {
    if (seconds < 5) return "Reading your details";
    if (seconds < 15) return "Planning the statement";
    if (seconds < 45) return "Getting the first words ready";
    return "Still starting: the local model can take a minute or two";
}

const elapsed = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

/** The draft as it is written: a live status line, then the words appearing, with a caret at the end. */
export function SopWriting({ text, startedAt, restarted, onStop }: SopWritingProps) {
    const [now, setNow] = useState(Date.now());
    const scrollRef = useRef<HTMLDivElement>(null);
    const following = useRef(true);

    useEffect(() => {
        const timer = window.setInterval(() => setNow(Date.now()), 1000);
        return () => window.clearInterval(timer);
    }, []);

    // Follow the new words while the reader is at the bottom; scrolling up to reread is left alone
    useEffect(() => {
        const box = scrollRef.current;
        if (box && following.current) box.scrollTop = box.scrollHeight;
    }, [text]);

    const seconds = Math.max(0, Math.floor((now - startedAt) / 1000));
    const shown = readableWhileWriting(text);
    const words = wordCount(shown);
    const status = restarted && !words ? "That attempt was too short. Writing it again"
        : words ? `Writing · ${words} words` : waitingStage(seconds);
    const paragraphs = shown.split(/\n{2,}/).filter(p => p.trim());

    return (
        <div data-testid="sop-writing" className="h-full min-h-[28rem] rounded-2xl border border-line bg-surface shadow-sm overflow-hidden flex flex-col">
            <div className="px-4 py-3 border-b border-line bg-surface-muted flex items-center gap-3">
                <span className="breathe h-3 w-3 rounded-full bg-hi shrink-0" aria-hidden />
                <p className="flex-1 min-w-0 text-sm font-semibold truncate">
                    <span className="shimmer-text">{status}</span>
                </p>
                <span className="text-xs text-subtle tabular-nums" aria-label={`${seconds} seconds`}>{elapsed(seconds)}</span>
                <button type="button" onClick={onStop}
                    className="min-h-9 inline-flex items-center gap-1.5 px-3 rounded-full border border-line bg-surface text-xs font-semibold hover:border-danger hover:text-danger transition-colors">
                    <Square className="h-3 w-3 fill-current" aria-hidden /> Stop
                </button>
            </div>
            {/* Screen readers hear the stage changes, not every word */}
            <p className="sr-only" role="status" aria-live="polite">{words ? "Writing your draft." : waitingStage(seconds)}</p>

            <div ref={scrollRef} aria-hidden={!words}
                onScroll={(e) => {
                    const box = e.currentTarget;
                    following.current = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
                }}
                className="flex-1 overflow-y-auto p-5 md:p-8">
                {paragraphs.length === 0 ? (
                    <div className="space-y-3 max-w-[65ch]" aria-hidden>
                        {[92, 100, 85, 97, 60].map((w, i) => (
                            <div key={i} className="skeleton-line h-4" style={{ width: `${w}%`, animationDelay: `${i * 120}ms` }} />
                        ))}
                        <div className="h-3" />
                        {[96, 88, 74].map((w, i) => (
                            <div key={`b${i}`} className="skeleton-line h-4" style={{ width: `${w}%`, animationDelay: `${(i + 5) * 120}ms` }} />
                        ))}
                    </div>
                ) : (
                    <div className="max-w-[65ch] font-display text-lg leading-relaxed space-y-4">
                        {paragraphs.map((p, i) => (
                            <p key={i} className={i === paragraphs.length - 1 ? "caret" : undefined}>{p}</p>
                        ))}
                    </div>
                )}
            </div>
        </div>
    );
}
