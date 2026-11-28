"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowLeft, AlertCircle } from "lucide-react";
import Link from "next/link";
import { apiFetch, isAuthenticated } from "@/lib/auth";
import { SignInPrompt } from "@/components/SignInPrompt";
import { Form, FieldError } from "@/components/Form";

/** Convert a GPA on the user's chosen scale to the backend's 10-point scale; null if invalid. */
function toTenPointGpa(raw: string, scale: string): number | null {
    const value = parseFloat(raw);
    if (Number.isNaN(value) || value < 0) return null;
    const max = scale === "4" ? 4 : scale === "100" ? 100 : 10;
    if (value > max) return null;
    return Math.round((value / max) * 10 * 100) / 100;
}

const DEGREES = [
    { value: "Bachelors", label: "Bachelor's degree" },
    { value: "Masters", label: "Master's degree" },
    { value: "PhD", label: "Doctorate (PhD)" },
    { value: "Diploma", label: "College diploma or certificate" },
];
const SPONSORS = [
    { value: "Parents", label: "Parents or family" },
    { value: "Self", label: "My own savings" },
    { value: "Loan", label: "Education loan" },
    { value: "Company", label: "Employer or scholarship" },
];
const EMPTY_FORM = { country: "Canada", degree: "", gpa: "", gpaScale: "10", workExperienceYears: "", sponsor: "", exams: "" };
// Only filled in when the visitor asks for it, and labelled as a sample
const SAMPLE_FORM = { country: "Canada", degree: "Masters", gpa: "8.0", gpaScale: "10", workExperienceYears: "1", sponsor: "Parents", exams: "IELTS 7.5" };

export default function OnboardingPage() {
    const router = useRouter();
    const [signedIn, setSignedIn] = useState<boolean | null>(null);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [hasSaved, setHasSaved] = useState(false);
    const [formData, setFormData] = useState(EMPTY_FORM);

    // A saved profile opens with its answers, so "Update your profile" doesn't start from nothing
    useEffect(() => {
        const authed = isAuthenticated();
        setSignedIn(authed);
        if (!authed) return;
        apiFetch("/api/v1/profile").then(async (res) => {
            if (res.status === 401) return setSignedIn(false);
            if (!res.ok) return;
            const p = await res.json();
            if (!p?.education_level) return;
            const degree = DEGREES.find(d => d.value.toLowerCase() === String(p.education_level).toLowerCase())?.value ?? "";
            setFormData({
                country: "Canada",
                degree,
                gpa: typeof p.gpa === "number" ? String(p.gpa) : "",
                gpaScale: "10",
                workExperienceYears: typeof p.work_experience === "number" ? String(p.work_experience) : "",
                sponsor: p.test_scores?.sponsor ?? "",
                exams: p.test_scores?.language ?? "",
            });
            setHasSaved(true);
        }).catch(() => { /* offline: the empty form still works */ });
    }, []);

    const set = (key: keyof typeof EMPTY_FORM) =>
        (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setFormData({ ...formData, [key]: e.target.value });

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setError(null);
        const gpaScale10 = formData.gpa ? toTenPointGpa(formData.gpa, formData.gpaScale) : null;
        if (formData.gpa && gpaScale10 === null) {
            setError(`Your grade must be a number between 0 and ${formData.gpaScale === "100" ? "100" : formData.gpaScale}.`);
            return;
        }
        setSaving(true);
        localStorage.setItem("user_profile", JSON.stringify(formData));
        const workYears = parseInt(formData.workExperienceYears, 10);
        try {
            const res = await apiFetch("/api/v1/profile", {
                method: "PUT",
                body: JSON.stringify({
                    education_level: formData.degree.toLowerCase(),
                    gpa: gpaScale10,
                    work_experience: Number.isNaN(workYears) ? null : Math.max(0, workYears),
                    target_countries: { primary: formData.country },
                    test_scores: { language: formData.exams, sponsor: formData.sponsor },
                }),
            });
            if (res.status === 401) {
                setSignedIn(false);
                return;
            }
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const profileData = await res.json();
            if (profileData?.id) sessionStorage.setItem("user_profile_id", String(profileData.id));
            router.push("/visa-risk");
        } catch {
            setError("Your profile couldn't be saved. Check your connection and try again.");
        } finally {
            setSaving(false);
        }
    };

    if (signedIn === false) {
        return <SignInPrompt title="Check your visa risk" redirect="/onboarding"
            purpose="Create a free account to save your profile. Pendu then estimates where your study permit application looks strong and what to fix first." />;
    }

    const field = "w-full min-h-11 px-3 rounded-lg border border-line bg-surface text-foreground focus:outline-none focus:ring-2 focus:ring-accent/30";
    const label = "block text-sm font-semibold mb-1.5";
    const hint = "mt-1 text-xs text-subtle";

    return (
        <div className="max-w-2xl mx-auto py-8 md:py-12 px-4">
            <Link href={hasSaved ? "/visa-risk" : "/"} className="inline-flex items-center min-h-10 text-sm text-muted hover:text-accent mb-6">
                <ArrowLeft className="mr-2 h-4 w-4" aria-hidden /> {hasSaved ? "Back to your estimate" : "Back to home"}
            </Link>

            <div className="space-y-2 mb-8">
                <h1 className="font-display text-[30px] md:text-[36px] leading-tight font-semibold tracking-tight">{hasSaved ? "Update your profile" : "Your profile"}</h1>
                <p className="text-muted">
                    For a study permit in Canada. Pendu uses these answers to estimate your visa risk with fixed rules,
                    and to tailor answers in the chat. About two minutes.
                </p>
                {!hasSaved && (
                    <button type="button" onClick={() => setFormData(SAMPLE_FORM)}
                        className="text-sm font-semibold text-accent hover:underline underline-offset-2">
                        Just looking? Fill in a sample profile
                    </button>
                )}
            </div>

            {error && (
                <div role="alert" className="mb-6 flex items-center gap-2 rounded-lg border border-danger-tint bg-danger-tint p-3 text-sm text-danger">
                    <AlertCircle className="h-4 w-4 shrink-0" aria-hidden /> {error}
                </div>
            )}

            <Form onSubmit={handleSubmit} className="space-y-6">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                    <div>
                        <label htmlFor="degree" className={label}>Program you&apos;re applying to</label>
                        <select id="degree" name="degree" required className={field} value={formData.degree} onChange={set("degree")}>
                            <option value="" disabled>Choose one</option>
                            {DEGREES.map(d => <option key={d.value} value={d.value}>{d.label}</option>)}
                        </select>
                        <FieldError name="degree" />
                    </div>

                    <div>
                        <label htmlFor="gpa" className={label}>Your grades so far</label>
                        <div className="flex gap-2">
                            <input id="gpa" type="text" inputMode="decimal" className={field} aria-describedby="gpa-hint"
                                placeholder={formData.gpaScale === "100" ? "e.g. 78" : formData.gpaScale === "4" ? "e.g. 3.4" : "e.g. 8.5"}
                                value={formData.gpa} onChange={set("gpa")} />
                            <select aria-label="Grade scale" className={`${field} w-auto`} value={formData.gpaScale} onChange={set("gpaScale")}>
                                <option value="10">out of 10</option>
                                <option value="4">out of 4</option>
                                <option value="100">percent</option>
                            </select>
                        </div>
                        <p id="gpa-hint" className={hint}>Your GPA or percentage in your last degree.</p>
                    </div>

                    <div>
                        <label htmlFor="work" className={label}>Years you&apos;ve worked since your last degree</label>
                        <input id="work" name="work" type="number" min={0} inputMode="numeric" className={field} aria-describedby="work-hint"
                            placeholder="0" value={formData.workExperienceYears} onChange={set("workExperienceYears")} />
                        <p id="work-hint" className={hint}>Enter 0 if you haven&apos;t worked. An officer may ask what you did after graduating.</p>
                        <FieldError name="work" />
                    </div>

                    <div>
                        <label htmlFor="sponsor" className={label}>Who pays for your studies</label>
                        <select id="sponsor" name="sponsor" required className={field} value={formData.sponsor} onChange={set("sponsor")}>
                            <option value="" disabled>Choose one</option>
                            {SPONSORS.map(s => <option key={s.value} value={s.value}>{s.label}</option>)}
                        </select>
                        <FieldError name="sponsor" />
                    </div>

                    <div className="md:col-span-2">
                        <label htmlFor="exams" className={label}>Language test results</label>
                        <input id="exams" type="text" className={field} aria-describedby="exams-hint"
                            placeholder="e.g. IELTS 7.5 or CELPIP 9" value={formData.exams} onChange={set("exams")} />
                        <p id="exams-hint" className={hint}>Leave empty if you haven&apos;t taken a test yet.</p>
                    </div>
                </div>

                <button type="submit" disabled={saving}
                    className="w-full min-h-12 bg-accent text-accent-ink font-semibold rounded-lg hover:bg-accent-strong transition-colors disabled:opacity-50">
                    {saving ? "Saving your profile…" : hasSaved ? "Save and see my estimate" : "See my risk estimate"}
                </button>
            </Form>
        </div>
    );
}
