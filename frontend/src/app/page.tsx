import Link from "next/link";
import { ArrowRight, BookOpen, ExternalLink, FileCheck2, Scale, ShieldCheck } from "lucide-react";
import { LandingAccountNav } from "@/components/LandingAccountNav";

// The example answer is real: the 24-hour rule is in app/data/ircc_rules.yaml (IRCC-WORK-2024-24HR, verified
// 2026-10-12) and the quote is the canada.ca page's own sentence, as stored in the knowledge base.
const EXAMPLE_SOURCE = "https://www.canada.ca/en/immigration-refugees-citizenship/services/study-canada/work/work-off-campus.html";

export default function LandingPage() {
    return (
        <div className="min-h-full flex flex-col">
            <header className="w-full bg-rail text-rail-ink">
                <div className="max-w-6xl mx-auto px-4 md:px-6 h-16 flex items-center justify-between">
                    <Link href="/" className="font-display italic text-[28px] leading-none font-medium">Pendu<span className="text-hi">.</span></Link>
                    <LandingAccountNav />
                </div>
            </header>

            <main className="flex-1">
                <div className="bg-rail text-rail-ink">
                <section className="max-w-6xl mx-auto px-4 md:px-6 py-12 md:py-20 grid gap-12 lg:grid-cols-[1.1fr_1fr] lg:items-center">
                    <div className="space-y-6">
                        <h1 className="font-display text-[40px] md:text-[56px] leading-[1.05] font-semibold tracking-tight text-balance">
                            Clear answers to your Canadian study permit questions
                        </h1>
                        <p className="text-lg text-rail-muted max-w-xl">
                            Pendu answers from official IRCC pages and shows you the source. Figures like funds, fees and
                            work hours come from a reviewed rules file, not from the AI.
                        </p>
                        <div className="flex flex-col sm:flex-row gap-3">
                            <Link href="/chat"
                                className="inline-flex min-h-12 items-center justify-center rounded-full bg-hi px-6 font-bold text-hi-ink hover:bg-hi/90 transition-colors">
                                Ask a question <ArrowRight className="ml-2 h-4 w-4" aria-hidden />
                            </Link>
                            <Link href="/onboarding"
                                className="inline-flex min-h-12 items-center justify-center rounded-full border border-white/30 px-6 font-semibold hover:border-hi transition-colors">
                                Check your visa risk
                            </Link>
                        </div>
                        <p className="text-sm text-rail-muted">Free. Information, not legal advice: for your own case, ask a licensed consultant (RCIC) or lawyer.</p>
                    </div>

                    {/* What an answer looks like: the product, not a picture of a feature */}
                    <figure className="rounded-2xl bg-surface text-foreground shadow-[0_30px_60px_-30px_rgba(0,0,0,0.6)] overflow-hidden" aria-label="Example answer">
                        <div className="px-5 py-3 border-b border-line bg-surface-muted text-xs font-semibold text-muted">Example answer</div>
                        <div className="p-5 space-y-4">
                            <p className="font-display italic text-lg leading-snug"><span className="block not-italic font-sans text-xs font-bold uppercase tracking-[0.08em] text-accent">You asked</span>
                                Can I work 30 hours a week off campus while I study?
                            </p>
                            <div className="space-y-3 text-sm leading-relaxed">
                                <p>
                                    <strong>No.</strong> During your academic sessions you can work up to <strong>24 hours a week</strong> off
                                    campus. During scheduled breaks, such as the winter and summer holidays, there is no limit.
                                </p>
                                <div className="border-t border-line pt-3 space-y-2 text-xs">
                                    <div className="flex flex-wrap items-center gap-2">
                                        <span className="inline-flex items-center gap-1 rounded-full bg-ok-tint px-2.5 py-0.5 font-bold text-ok">
                                            <ShieldCheck className="h-3 w-3" aria-hidden /> Verified
                                        </span>
                                        <a href={EXAMPLE_SOURCE} target="_blank" rel="noopener noreferrer"
                                            className="inline-flex items-center gap-1 text-accent underline decoration-accent/30 underline-offset-[3px] hover:decoration-accent">
                                            <ExternalLink className="h-3 w-3" aria-hidden /> Work off campus as an international student
                                        </a>
                                    </div>
                                    <blockquote className="border-l-[3px] border-note-line pl-3 font-display italic text-[15px] text-muted">
                                        “You can work up to 24 hours per week.”
                                    </blockquote>
                                </div>
                            </div>
                        </div>
                    </figure>
                </section>
                </div>

                <section aria-labelledby="how">
                    <div className="max-w-6xl mx-auto px-4 md:px-6 py-12 md:py-16">
                        <h2 id="how" className="font-display text-[30px] font-semibold tracking-tight">How Pendu keeps answers honest</h2>
                        <div className="mt-8 grid gap-8 md:grid-cols-3">
                            <div className="space-y-2">
                                <BookOpen className="h-6 w-6 text-accent" aria-hidden />
                                <h3 className="font-display text-xl font-semibold">Official pages only</h3>
                                <p className="text-sm text-muted">
                                    Answers come from saved copies of IRCC and Government of Canada pages, each linked so you can read it yourself.
                                </p>
                            </div>
                            <div className="space-y-2">
                                <FileCheck2 className="h-6 w-6 text-accent" aria-hidden />
                                <h3 className="font-display text-xl font-semibold">Checked against the source</h3>
                                <p className="text-sm text-muted">
                                    For careful questions, each part of the answer is checked against a quote from its page. When a part
                                    can&apos;t be checked, Pendu says so instead of guessing.
                                </p>
                            </div>
                            <div className="space-y-2">
                                <Scale className="h-6 w-6 text-accent" aria-hidden />
                                <h3 className="font-display text-xl font-semibold">Figures from reviewed rules</h3>
                                <p className="text-sm text-muted">
                                    Proof-of-funds amounts, work hours and similar figures come from a rules file checked against IRCC&apos;s pages, with the date it was checked.
                                </p>
                            </div>
                        </div>
                    </div>
                </section>
            </main>

            <footer className="w-full border-t border-line">
                <div className="max-w-6xl mx-auto px-4 md:px-6 py-6 flex flex-col md:flex-row justify-between items-center gap-4 text-sm text-subtle">
                    <p>Pendu. Information only, not legal advice; for your case, consult a licensed RCIC or lawyer.</p>
                    <div className="flex gap-4">
                        <Link href="/privacy" className="hover:underline underline-offset-2">Privacy</Link>
                        <Link href="/terms" className="hover:underline underline-offset-2">Terms</Link>
                    </div>
                </div>
            </footer>
        </div>
    );
}
