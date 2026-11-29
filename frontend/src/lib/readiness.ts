/**
 * Study permit readiness check (backend app/services/readiness.py): each requirement from the verified rules
 * (ircc_rules.yaml) applied to the student's own figures. No score and no risk label: the check says what is met,
 * what to do and what it still needs to know.
 */

export type ReadinessStatus = "met" | "to_do" | "to_check" | "info";

export interface ReadinessItem {
    id: string;
    title: string;
    status: ReadinessStatus;
    detail: string;
    source_url: string | null;
    last_verified: string | null;
}

export interface Readiness {
    items: ReadinessItem[];
    summary: { met: number; to_do: number; to_check: number; checked: number };
    pal_exemptions: Record<string, string>;
    has_details: boolean;
}

/** A status is a word and a mark as well as a colour (docs/DESIGN.md: colour never alone). */
export const STATUS: Record<ReadinessStatus, { label: string; mark: string; className: string }> = {
    met: { label: "Met", mark: "✓", className: "bg-ok-tint text-ok" },
    to_do: { label: "To do", mark: "→", className: "bg-part-tint text-part" },
    to_check: { label: "Needs a detail", mark: "?", className: "bg-surface-muted text-muted" },
    info: { label: "Good to know", mark: "i", className: "bg-note text-accent" },
};

export function summaryLine(r: Readiness): string {
    const { met, to_do, to_check, checked } = r.summary;
    const parts = [`${met} of ${checked} met`];
    if (to_do) parts.push(`${to_do} to do`);
    if (to_check) parts.push(`${to_check} ${to_check === 1 ? "needs" : "need"} a detail`);
    return parts.join(" · ");
}

export const PROVINCES: { code: string; name: string }[] = [
    { code: "AB", name: "Alberta" }, { code: "BC", name: "British Columbia" }, { code: "MB", name: "Manitoba" },
    { code: "NB", name: "New Brunswick" }, { code: "NL", name: "Newfoundland and Labrador" },
    { code: "NS", name: "Nova Scotia" }, { code: "NT", name: "Northwest Territories" }, { code: "NU", name: "Nunavut" },
    { code: "ON", name: "Ontario" }, { code: "PE", name: "Prince Edward Island" }, { code: "QC", name: "Quebec" },
    { code: "SK", name: "Saskatchewan" }, { code: "YT", name: "Yukon" },
];
