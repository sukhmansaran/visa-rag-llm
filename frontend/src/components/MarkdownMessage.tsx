"use client";

import React from "react";

/** A page the answer cites; `numbers` are the [Source N] numbers that refer to it (a page can be several). */
export interface SourceRef {
    url: string;
    title?: string;
    number?: number;
    numbers?: number[];
}

interface MarkdownMessageProps {
    content: string;
    isStreaming?: boolean;
    sources?: SourceRef[];
}

const CITATION = /^\[Sources?\s*(\d+(?:\s*,\s*\d+)*)\]$/;
const SAFE_SOURCE_URL = /^https:\/\/[^\s]+$/i;

/** "[Source 1]" / "[Sources 1, 3]" as small numbered links to the cited page (plain numbers when it isn't known). */
function renderCitation(numbers: number[], sources: SourceRef[] | undefined, key: number): React.ReactNode {
    const find = (n: number) => sources?.find(s => s.number === n || s.numbers?.includes(n));
    return (
        <span key={key} className="inline-flex gap-0.5 whitespace-nowrap align-text-top">
            {numbers.map(n => {
                const source = find(n);
                const style = "inline-flex items-center justify-center min-w-[1.25rem] h-5 px-1 rounded-full text-[11px] font-bold tabular-nums align-text-top";
                return source && SAFE_SOURCE_URL.test(source.url) ? (
                    <a key={n} href={source.url} target="_blank" rel="noopener noreferrer"
                        aria-label={`Source ${n}: ${source.title || "official page"}`} title={source.title || undefined}
                        className={`${style} bg-accent text-accent-ink hover:bg-accent-strong transition-colors`}>
                        {n}
                    </a>
                ) : (
                    <span key={n} aria-label={`Source ${n}`} className={`${style} border border-accent/40 text-accent`}>{n}</span>
                );
            })}
        </span>
    );
}

/**
 * Parses inline formatting like **bold**, *italic*, `code`, [links](url) and [Source N] citations.
 */
function renderInlineFormatting(text: string, sources?: SourceRef[]): React.ReactNode[] {
    // Regex matches:
    // 1. **bold**
    // 2. *italic* or _italic_
    // 3. `inline code`
    // 4. [Source N] / [Sources N, M] (before links: it has no "(url)")
    // 5. [text](url)
    const regex = /(\*\*[^*]+?\*\*|\*[^*]+?\*|`[^`]+?`|\[Sources?\s*\d+(?:\s*,\s*\d+)*\]|\[[^\]]+?\]\([^)]+?\))/g;
    const parts = text.split(regex);

    return parts.map((part, index) => {
        if (!part) return null;

        const citation = part.match(CITATION);
        if (citation) {
            return renderCitation(citation[1].split(",").map(n => Number(n.trim())), sources, index);
        }

        // Bold: **text**
        if (part.startsWith("**") && part.endsWith("**") && part.length >= 4) {
            const inner = part.slice(2, -2);
            return (
                <strong key={index} className="font-semibold text-foreground">
                    {inner}
                </strong>
            );
        }

        // Italic: *text* (avoiding lone asterisks)
        if (part.startsWith("*") && part.endsWith("*") && part.length >= 2 && !part.startsWith("**")) {
            const inner = part.slice(1, -1);
            return (
                <em key={index} className="italic">
                    {inner}
                </em>
            );
        }

        // Inline Code: `code`
        if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
            const inner = part.slice(1, -1);
            return (
                <code
                    key={index}
                    className="px-1.5 py-0.5 mx-0.5 rounded text-[0.85em] font-mono bg-surface-muted text-accent border border-line"
                >
                    {inner}
                </code>
            );
        }

        // Link: [title](url) - Strict protocol whitelist to eliminate XSS (R11)
        const linkMatch = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
        if (linkMatch) {
            const [, title, href] = linkMatch;
            const trimmedHref = href.trim();
            const isSafeHref = /^https:\/\/[^\s]+$/i.test(trimmedHref) ||
                /^mailto:[^\s@]+@[^\s@]+\.[^\s@]+$/i.test(trimmedHref) ||
                // In-app paths only: a single leading "/" (not protocol-relative "//host")
                /^\/(?!\/)[a-zA-Z0-9_\-./?=&%#]*$/.test(trimmedHref);

            if (!isSafeHref) {
                return <span key={index} className="font-medium">{title}</span>;
            }

            return (
                <a
                    key={index}
                    href={trimmedHref}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-accent underline decoration-accent/30 underline-offset-[3px] hover:decoration-accent font-medium"
                >
                    {title}
                </a>
            );
        }

        return <React.Fragment key={index}>{part}</React.Fragment>;
    });
}

/**
 * Normalizes text where the LLM compressed bullet points into a single line,
 * e.g. "Some text: * **Item 1**: desc * **Item 2**: desc + Subitem: desc"
 * into separate lines with proper markdown list markers.
 */
function normalizeMarkdownText(rawText: string): string {
    if (!rawText) return "";

    let text = rawText;

    // 1. Break inline asterisks/bullets that follow punctuation or words without a newline:
    // e.g. "...outside of Quebec. * **First-Year..." -> "...outside of Quebec.\n\n* **First-Year..."
    text = text.replace(/([^\n])\s+([*+-]|\d+\.)\s+(\*\*)/g, "$1\n\n$2 $3");

    // 2. Break inline plain bullets:
    // e.g. "...Quebec. * You must..." -> "...Quebec.\n\n* You must..."
    text = text.replace(/([.:;?!])\s+([*+-])\s+([A-Z])/g, "$1\n\n$2 $3");

    return text;
}

export function MarkdownMessage({ content, isStreaming, sources }: MarkdownMessageProps) {
    if (!content) {
        return isStreaming ? (
            <span className="inline-block w-1.5 h-4 ml-0.5 bg-hi animate-pulse motion-reduce:animate-none rounded-sm align-middle" aria-hidden />
        ) : null;
    }

    const normalized = normalizeMarkdownText(content);
    const lines = normalized.split("\n");

    const elements: React.ReactNode[] = [];
    let currentList: { type: "ul" | "ol"; items: string[] } | null = null;

    const flushList = () => {
        if (!currentList) return;

        if (currentList.type === "ul") {
            elements.push(
                <ul key={`ul-${elements.length}`} className="my-3 space-y-2">
                    {currentList.items.map((item, idx) => (
                        <li key={idx} className="flex items-start gap-3 text-[16px] leading-[1.65]">
                            <span className="mt-[0.7em] h-1.5 w-1.5 rounded-full bg-accent shrink-0" aria-hidden />
                            <div className="flex-1 min-w-0">
                                {renderInlineFormatting(item, sources)}
                            </div>
                        </li>
                    ))}
                </ul>
            );
        } else {
            elements.push(
                <ol key={`ol-${elements.length}`} className="my-3 space-y-2">
                    {currentList.items.map((item, idx) => (
                        <li key={idx} className="flex items-start gap-3 text-[16px] leading-[1.65]">
                            <span className="font-display font-semibold text-accent tabular-nums shrink-0 w-5 text-right">
                                {idx + 1}.
                            </span>
                            <div className="flex-1 min-w-0">
                                {renderInlineFormatting(item, sources)}
                            </div>
                        </li>
                    ))}
                </ol>
            );
        }

        currentList = null;
    };

    for (let i = 0; i < lines.length; i++) {
        const line = lines[i].trim();

        if (!line) {
            flushList();
            continue;
        }

        // Bullet list item: starts with "* ", "- ", "+ "
        const bulletMatch = line.match(/^[*+-]\s+(.*)$/);
        if (bulletMatch) {
            if (!currentList || currentList.type !== "ul") {
                flushList();
                currentList = { type: "ul", items: [] };
            }
            currentList.items.push(bulletMatch[1]);
            continue;
        }

        // Numbered list item: starts with "1. ", "2. ", etc.
        const numberMatch = line.match(/^\d+\.\s+(.*)$/);
        if (numberMatch) {
            if (!currentList || currentList.type !== "ol") {
                flushList();
                currentList = { type: "ol", items: [] };
            }
            currentList.items.push(numberMatch[1]);
            continue;
        }

        // Non-list item -> flush any pending list
        flushList();

        // Quote: "> ..." (the verified answer shows the passage each part was checked against)
        if (line.startsWith(">")) {
            elements.push(
                <blockquote key={`q-${i}`} className="my-2 border-l-[3px] border-note-line pl-4 font-display italic text-[17px] leading-snug text-muted">
                    {renderInlineFormatting(line.replace(/^>\s?/, ""), sources)}
                </blockquote>
            );
            continue;
        }

        // Heading: ###
        if (line.startsWith("### ")) {
            elements.push(
                <h4 key={`h3-${i}`} className="font-semibold text-[16px] mt-4 mb-1">
                    {renderInlineFormatting(line.slice(4), sources)}
                </h4>
            );
            continue;
        }

        // Heading: ##
        if (line.startsWith("## ")) {
            elements.push(
                <h3 key={`h2-${i}`} className="font-display font-semibold text-xl mt-5 mb-1.5">
                    {renderInlineFormatting(line.slice(3), sources)}
                </h3>
            );
            continue;
        }

        // Heading: #
        if (line.startsWith("# ")) {
            elements.push(
                <h2 key={`h1-${i}`} className="font-display font-semibold text-2xl mt-5 mb-2">
                    {renderInlineFormatting(line.slice(2), sources)}
                </h2>
            );
            continue;
        }

        // Regular paragraph
        elements.push(
            <p key={`p-${i}`} className="text-[16px] leading-[1.65] my-2">
                {renderInlineFormatting(line, sources)}
            </p>
        );
    }

    flushList();

    return (
        <div className="space-y-1">
            {elements}
            {isStreaming && (
                <span className="inline-block w-1.5 h-4 ml-0.5 bg-hi animate-pulse motion-reduce:animate-none rounded-sm align-middle" aria-hidden />
            )}
        </div>
    );
}
