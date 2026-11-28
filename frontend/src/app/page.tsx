import Link from "next/link";
import { ArrowRight, BookOpen, ExternalLink, FileCheck2, Scale, ShieldCheck } from "lucide-react";

// The example answer is real: the 24-hour rule is in app/data/ircc_rules.yaml (IRCC-WORK-2024-24HR, verified
// 2026-10-12) and the quote is the canada.ca page's own sentence, as stored in the knowledge base.
const EXAMPLE_SOURCE = "https://www.canada.ca/en/immigration-refugees-citizenship/services/study-canada/work/work-off-campus.html";

export default function LandingPage() {
    return (
        <div className="min-h-full flex flex-col">
            <header className="w-full border-b border-line">
                <div className="max-w-6xl mx-auto px-4 md:px-6 h-16 flex items-center justify-between">
                    <Link href="/" className="text-2xl font-black italic tracking-tighter text-blue-600 dark:text-blue-400">PENDU</Link>
                    <nav aria-label="Account" className="flex items-center gap-2 text-sm font-semibold">
                        <Link href="/login" className="min-h-10 inline-flex items-center px-3 rounded-lg hover:bg-surface-muted">Sign in</Link>
                        <Link href="/signup" className="min-h-10 inline-flex items-center px-4 rounded-lg border border-line hover:border-blue-600">
                            Create account
                        </Link>
                    </nav>
                </div>
            </header>

            <main className="flex-1">
                <section className="max-w-6xl mx-auto px-4 md:px-6 py-12 md:py-20 grid gap-12 lg:grid-cols-[1.1fr_1fr] lg:items-center">
                    <div className="space-y-6">
                        <h1 className="text-4xl md:text-5xl font-bold tracking-tight text-balance">
                            Clear answers to your Canadian study permit questions
                        </h1>
                        <p className="text-lg text-muted max-w-xl">
                            Pendu answers from official IRCC pages and shows you the source. Figures like funds, fees and
                            work hours come from a reviewed rules file, not from the AI.
                        </p>
                        <div className="flex flex-col sm:flex-row gap-3">
                            <Link href="/chat"
                                className="inline-flex min-h-12 items-center justify-center rounded-lg bg-blue-600 px-6 font-semibold text-white hover:bg-blue-700 transition-colors">
                                Ask a question <ArrowRight className="ml-2 h-4 w-4" aria-hidden />
                            </Link>
                            <Link href="/onboarding"
                                className="inline-flex min-h-12 items-center justify-center rounded-lg border border-line px-6 font-semibold hover:border-blue-600 transition-colors">
                                Check your visa risk
                            </Link>
                        </div>
                        <p className="text-sm text-subtle">Free. Information, not legal advice: for your own case, ask a licensed consultant (RCIC) or lawyer.</p>
                    </div>

                    {/* What an answer looks like: the product, not a picture of a feature */}
                    <figure className="rounded-2xl border border-line bg-surface shadow-xl shadow-slate-900/5 overflow-hidden" aria-label="Example answer">
                        <div className="px-5 py-3 border-b border-line bg-surface-muted text-xs font-semibold text-muted">Example answer</div>
                        <div className="p-5 space-y-4">
                            <p className="ml-auto max-w-[85%] w-fit rounded-2xl rounded-br-none bg-blue-600 px-4 py-2.5 text-sm text-white">
                                Can I work 30 hours a week off campus while I study?
                            </p>
                            <div className="space-y-3 text-sm leading-relaxed">
                                <p>
                                    <strong>No.</strong> During your academic sessions you can work up to <strong>24 hours a week</strong> off
                                    campus. During scheduled breaks, such as the winter and summer holidays, there is no limit.
                                </p>
                                <div className="border-t border-line pt-3 space-y-2 text-xs">
                                    <div className="flex flex-wrap items-center gap-2">
                                        <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-800 dark:border-emerald-500/20 dark:bg-emerald-500/10 dark:text-emerald-300">
                                            <ShieldCheck className="h-3 w-3" aria-hidden /> Verified
                                        </span>
                                        <a href={EXAMPLE_SOURCE} target="_blank" rel="noopener noreferrer"
                                            className="inline-flex items-center gap-1 text-blue-700 hover:underline underline-offset-2 dark:text-blue-300">
                                            <ExternalLink className="h-3 w-3" aria-hidden /> Work off campus as an international student
                                        </a>
                                    </div>
                                    <blockquote className="border-l-2 border-line pl-2 italic text-muted">
                                        “You can work up to 24 hours per week.”
                                    </blockquote>
                                </div>
                            </div>
                        </div>
                    </figure>
                </section>

                <section aria-labelledby="how" className="border-t border-line bg-surface-muted">
                    <div className="max-w-6xl mx-auto px-4 md:px-6 py-12 md:py-16">
                        <h2 id="how" className="text-2xl font-bold tracking-tight">How Pendu keeps answers honest</h2>
                        <div className="mt-8 grid gap-8 md:grid-cols-3">
                            <div className="space-y-2">
                                <BookOpen className="h-6 w-6 text-blue-600 dark:text-blue-400" aria-hidden />
                                <h3 className="font-semibold">Official pages only</h3>
                                <p className="text-sm text-muted">
                                    Answers come from saved copies of IRCC and Government of Canada pages, each linked so you can read it yourself.
                                </p>
                            </div>
                            <div className="space-y-2">
                                <FileCheck2 className="h-6 w-6 text-blue-600 dark:text-blue-400" aria-hidden />
                                <h3 className="font-semibold">Checked against the source</h3>
                                <p className="text-sm text-muted">
                                    For careful questions, each part of the answer is checked against a quote from its page. When a part
                                    can&apos;t be checked, Pendu says so instead of guessing.
                                </p>
                            </div>
                            <div className="space-y-2">
                                <Scale className="h-6 w-6 text-blue-600 dark:text-blue-400" aria-hidden />
                                <h3 className="font-semibold">Figures from reviewed rules</h3>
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
