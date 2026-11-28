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
const NEUTRAL = "bg-slate-100 text-slate-700 dark:bg-slate-700/40 dark:text-slate-200";
export const STAGES: { value: string; label: string; style: string }[] = [
    { value: "planning", label: "Planning", style: NEUTRAL },
    { value: "preparing", label: "Preparing", style: "bg-blue-50 text-blue-800 dark:bg-blue-500/15 dark:text-blue-300" },
    { value: "submitted", label: "Submitted", style: "bg-amber-50 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300" },
    { value: "admitted", label: "Admitted", style: "bg-green-50 text-green-800 dark:bg-green-500/15 dark:text-green-300" },
    { value: "waitlisted", label: "Waitlisted", style: "bg-purple-50 text-purple-800 dark:bg-purple-500/15 dark:text-purple-300" },
    { value: "rejected", label: "Rejected", style: "bg-red-50 text-red-800 dark:bg-red-500/15 dark:text-red-300" },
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
