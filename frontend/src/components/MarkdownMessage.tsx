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
                const style = "inline-flex items-center justify-center min-w-[1.25rem] h-5 px-1 rounded-md text-[11px] font-semibold align-text-top bg-slate-100 text-slate-700 border border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700";
                return source && SAFE_SOURCE_URL.test(source.url) ? (
                    <a key={n} href={source.url} target="_blank" rel="noopener noreferrer"
                        aria-label={`Source ${n}: ${source.title || "official page"}`} title={source.title || undefined}
                        className={`${style} hover:border-primary hover:text-primary transition-colors`}>
                        {n}
                    </a>
                ) : (
                    <span key={n} aria-label={`Source ${n}`} className={style}>{n}</span>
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
                <strong key={index} className="font-semibold text-slate-900 dark:text-slate-100">
                    {inner}
                </strong>
            );
        }

        // Italic: *text* (avoiding lone asterisks)
        if (part.startsWith("*") && part.endsWith("*") && part.length >= 2 && !part.startsWith("**")) {
            const inner = part.slice(1, -1);
            return (
                <em key={index} className="italic text-slate-800 dark:text-slate-200">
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
                    className="px-1.5 py-0.5 mx-0.5 rounded text-xs font-mono bg-slate-100 dark:bg-slate-800 text-indigo-600 dark:text-indigo-400 border border-slate-200 dark:border-slate-700"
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
                return <span key={index} className="font-medium text-slate-700 dark:text-slate-300">{title}</span>;
            }

            return (
                <a
                    key={index}
                    href={trimmedHref}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-primary hover:underline font-medium inline-flex items-center gap-0.5"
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
            <span className="inline-block w-1.5 h-4 ml-0.5 bg-primary animate-pulse motion-reduce:animate-none rounded-sm align-middle" aria-hidden />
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
                <ul key={`ul-${elements.length}`} className="my-2.5 space-y-1.5 pl-1">
                    {currentList.items.map((item, idx) => (
                        <li key={idx} className="flex items-start gap-2.5 text-sm leading-relaxed text-slate-700 dark:text-slate-300">
                            <span className="mt-2 h-1.5 w-1.5 rounded-full bg-primary/70 shrink-0" />
                            <div className="flex-1 min-w-0">
                                {renderInlineFormatting(item, sources)}
                            </div>
                        </li>
                    ))}
                </ul>
            );
        } else {
            elements.push(
                <ol key={`ol-${elements.length}`} className="my-2.5 space-y-1.5 pl-1">
                    {currentList.items.map((item, idx) => (
                        <li key={idx} className="flex items-start gap-2.5 text-sm leading-relaxed text-slate-700 dark:text-slate-300">
                            <span className="text-xs font-bold text-primary font-mono mt-0.5 shrink-0 w-4 text-right">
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

        // Heading: ###
        if (line.startsWith("### ")) {
            elements.push(
                <h4 key={`h3-${i}`} className="font-semibold text-sm text-slate-900 dark:text-white mt-3 mb-1">
                    {renderInlineFormatting(line.slice(4), sources)}
                </h4>
            );
            continue;
        }

        // Heading: ##
        if (line.startsWith("## ")) {
            elements.push(
                <h3 key={`h2-${i}`} className="font-bold text-base text-slate-900 dark:text-white mt-3.5 mb-1.5">
                    {renderInlineFormatting(line.slice(3), sources)}
                </h3>
            );
            continue;
        }

        // Heading: #
        if (line.startsWith("# ")) {
            elements.push(
                <h2 key={`h1-${i}`} className="font-bold text-lg text-slate-900 dark:text-white mt-4 mb-2">
                    {renderInlineFormatting(line.slice(2), sources)}
                </h2>
            );
            continue;
        }

        // Regular paragraph
        elements.push(
            <p key={`p-${i}`} className="text-sm leading-relaxed text-slate-800 dark:text-slate-200 my-1">
                {renderInlineFormatting(line, sources)}
            </p>
        );
    }

    flushList();

    return (
        <div className="space-y-1">
            {elements}
            {isStreaming && (
                <span className="inline-block w-1.5 h-4 ml-0.5 bg-primary animate-pulse motion-reduce:animate-none rounded-sm align-middle" aria-hidden />
            )}
        </div>
    );
}
