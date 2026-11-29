"use client";

import { FormEvent } from "react";
import { Info, Wand2 } from "lucide-react";
import { Form, FieldError } from "@/components/Form";
import { SOP_LEVELS, SopRequest } from "@/lib/sop";

interface SopFormProps {
    value: SopRequest;
    onChange: (patch: Partial<SopRequest>) => void;
    onSubmit: () => void;
    disabled: boolean;
}

type Key = keyof SopRequest;

const ABOUT_YOU: { key: Key; label: string; hint: string; max: number }[] = [
    { key: "background", label: "Your education so far", max: 1500,
      hint: "Degree, school, year, main subjects, a final-year project." },
    { key: "experience", label: "Work experience", max: 2000,
      hint: "Roles, employers, how long, what you did and what came of it." },
    { key: "research", label: "Research and publications", max: 2000,
      hint: "Papers, a thesis, conference talks, research assistant work." },
    { key: "achievements", label: "Achievements and awards", max: 2000,
      hint: "Scholarships, competitions, rankings, certifications, volunteering." },
];

const REASONS: { key: Key; label: string; hint: string; max: number }[] = [
    { key: "why_program", label: "Why this program and school", max: 1500,
      hint: "Courses, labs, professors or co-op you found, and why they fit you." },
    { key: "why_canada", label: "Why study in Canada", max: 1500,
      hint: "What Canada offers that your home country or others don't, for you." },
    { key: "goals", label: "Career goals", max: 1500,
      hint: "What you want to do right after graduating, and in the longer term." },
    { key: "home_ties", label: "Ties to your home country", max: 1500,
      hint: "Family, a job waiting, property, plans to return. Study permit officers look for these." },
    { key: "additional_info", label: "Anything else", max: 2000,
      hint: "A gap year, a change of field, a challenge you overcame." },
];

const field = "w-full min-h-10 px-3 py-2 rounded-lg border border-line bg-surface text-sm text-foreground placeholder:text-subtle focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/25";
const labelClass = "block text-sm font-semibold";
const hintClass = "mt-1 text-xs text-subtle";

/** The details a statement of purpose is written from. Only school and program are required. */
export function SopForm({ value, onChange, onSubmit, disabled }: SopFormProps) {
    const filled = (keys: { key: Key }[]) => keys.filter(k => value[k.key].trim()).length;
    const set = (key: Key) => (e: { target: { value: string } }) => onChange({ [key]: e.target.value });

    const section = (title: string, intro: string, items: typeof ABOUT_YOU) => (
        <details open className="group rounded-2xl border border-line bg-surface">
            <summary className="cursor-pointer select-none list-none px-5 py-4 flex items-center justify-between gap-3">
                <span>
                    <span className="font-display text-xl font-semibold">{title}</span>
                    <span className="ml-2 text-xs text-subtle">optional · {filled(items)} of {items.length} filled</span>
                </span>
                <span aria-hidden className="text-accent transition-transform group-open:rotate-90 motion-reduce:transition-none">›</span>
            </summary>
            <div className="px-5 pb-5 space-y-4">
                <p className="text-sm text-muted">{intro}</p>
                {items.map(item => (
                    <div key={item.key}>
                        <label htmlFor={`sop-${item.key}`} className={labelClass}>{item.label}</label>
                        <p id={`sop-${item.key}-hint`} className={hintClass}>{item.hint}</p>
                        <textarea id={`sop-${item.key}`} name={item.key} rows={3} maxLength={item.max}
                            aria-describedby={`sop-${item.key}-hint`} className={`${field} mt-1.5 resize-y`}
                            value={value[item.key]} onChange={set(item.key)} />
                        <FieldError name={item.key} />
                    </div>
                ))}
            </div>
        </details>
    );

    return (
        <Form onSubmit={(e: FormEvent) => { e.preventDefault(); onSubmit(); }} className="space-y-5">
            <div className="rounded-2xl bg-note border-t-[3px] border-accent px-5 py-4 flex gap-3 text-sm">
                <Info className="h-4 w-4 mt-0.5 shrink-0 text-accent" aria-hidden />
                <p>
                    Only the school and program are needed. The more you add, the more the draft sounds like you.
                    Anything you leave out is marked <span className="font-semibold">[in brackets]</span> for you to fill in:
                    Pendu never makes up facts about you.
                </p>
            </div>

            <div className="rounded-2xl border border-line bg-surface p-5 space-y-4">
                <h2 className="font-display text-xl font-semibold">The program</h2>
                <div className="grid gap-4 sm:grid-cols-2">
                    <div>
                        <label htmlFor="sop-university" className={labelClass}>University or school</label>
                        <input id="sop-university" name="university" required maxLength={200} className={`${field} mt-1.5`}
                            value={value.university} onChange={set("university")} />
                        <FieldError name="university" />
                    </div>
                    <div>
                        <label htmlFor="sop-program" className={labelClass}>Program</label>
                        <input id="sop-program" name="program" required maxLength={200} className={`${field} mt-1.5`}
                            placeholder="e.g. MEng Electrical and Computer Engineering"
                            value={value.program} onChange={set("program")} />
                        <FieldError name="program" />
                    </div>
                    <div>
                        <label htmlFor="sop-level" className={labelClass}>Level of the program</label>
                        <select id="sop-level" name="level" className={`${field} mt-1.5`} value={value.level} onChange={set("level")}>
                            <option value="">From my profile</option>
                            {SOP_LEVELS.map(l => <option key={l.value} value={l.value}>{l.label}</option>)}
                        </select>
                    </div>
                    <div>
                        <label htmlFor="sop-field" className={labelClass}>Field or industry you&apos;re aiming for</label>
                        <input id="sop-field" name="field" maxLength={200} className={`${field} mt-1.5`}
                            placeholder="e.g. renewable energy, fintech, public health"
                            value={value.field} onChange={set("field")} />
                    </div>
                </div>
            </div>

            {section("About you", "Real details make the draft specific. Leave out anything you don't have.", ABOUT_YOU)}
            {section("Your reasons", "In your own words is fine: the draft turns notes into sentences.", REASONS)}

            <div className="flex flex-col sm:flex-row sm:items-center gap-3">
                <button type="submit" disabled={disabled}
                    className="min-h-12 inline-flex items-center justify-center gap-2 px-6 rounded-full bg-accent text-accent-ink font-bold hover:bg-accent-strong transition-colors disabled:opacity-50">
                    <Wand2 className="h-4 w-4" aria-hidden /> Write a draft
                </button>
                <p className="text-xs text-subtle">
                    Written by a local AI model in a few minutes. It is a starting point, not checked against official
                    sources: check every fact and make it your own.
                </p>
            </div>
        </Form>
    );
}
