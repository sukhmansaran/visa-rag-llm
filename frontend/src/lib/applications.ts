/** The application tracker's rows and stages (M6.4), shared by the tracker page and the dashboard. */

export interface TrackedApplication {
    id: number;
    university_name: string;
    program_name: string;
    status: string;
    deadline: string | null;
    notes: string | null;
    updated_at: string;
}

// The stages the API accepts (backend application_schemas.py). Text is -800 on -50 (light) and -300 on a tint
// (dark): the -600 shades read about 3:1, and had no dark-mode colours at all.
const NEUTRAL = "bg-surface-muted text-muted";
export const STAGES: { value: string; label: string; style: string }[] = [
    { value: "planning", label: "Planning", style: NEUTRAL },
    { value: "preparing", label: "Preparing", style: "bg-note text-accent" },
    { value: "submitted", label: "Submitted", style: "bg-part-tint text-part" },
    { value: "admitted", label: "Admitted", style: "bg-ok-tint text-ok" },
    { value: "waitlisted", label: "Waitlisted", style: "bg-note text-accent" },
    { value: "rejected", label: "Rejected", style: "bg-danger-tint text-danger" },
];

/** A row stored before the stages were fixed may hold another word; it is shown as it is. */
export function stageOf(status: string) {
    return STAGES.find((s) => s.value === status) ?? { value: status, label: status, style: NEUTRAL };
}

/** The nearest deadline that hasn't passed, among applications still in progress. */
export function nextDeadline(applications: TrackedApplication[], now = new Date()): TrackedApplication | null {
    const open = applications.filter(
        (a) => a.deadline && new Date(a.deadline) >= now && !["admitted", "rejected"].includes(a.status),
    );
    open.sort((a, b) => new Date(a.deadline!).getTime() - new Date(b.deadline!).getTime());
    return open[0] ?? null;
}
