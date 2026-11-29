"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { ArrowRight, Download, KeyRound, LogOut, Trash2 } from "lucide-react";
import { AuthUser, loadSession, logout } from "@/lib/auth";
import { api } from "@/lib/api";
import { SignInPrompt } from "@/components/SignInPrompt";
import { Form, FieldError } from "@/components/Form";

// Account page (M6.6, D7; 2026-11-29): the name shown in Pendu, the password, ending every session, a copy of
// everything stored about the user, and deletion of the account with all of it.

type Busy = "name" | "password" | "everywhere" | "export" | "delete" | null;

const field = "w-full min-h-10 px-3 py-2 rounded-lg border border-line bg-surface text-sm font-normal text-foreground focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/25";
const dangerField = "w-full min-h-10 px-3 py-2 rounded-lg border border-line bg-surface text-sm font-normal text-foreground focus:outline-none focus:ring-2 focus:ring-danger";
const label = "block space-y-1 text-sm font-semibold text-muted";
const card = "p-6 rounded-2xl border border-line bg-surface shadow-sm space-y-4";
const secondaryButton = "flex min-h-10 items-center gap-2 px-4 rounded-lg border border-line text-sm font-semibold hover:border-accent disabled:opacity-50";

export default function AccountPage() {
    const router = useRouter();
    const [user, setUser] = useState<AuthUser | null | undefined>(undefined);
    const [busy, setBusy] = useState<Busy>(null);
    const [error, setError] = useState<string | null>(null);
    const [notice, setNotice] = useState<string | null>(null);

    const [name, setName] = useState("");
    const [current, setCurrent] = useState("");
    const [next, setNext] = useState("");
    const [again, setAgain] = useState("");
    const [confirmEverywhere, setConfirmEverywhere] = useState(false);
    const [password, setPassword] = useState("");
    const [confirm, setConfirm] = useState("");

    useEffect(() => {
        loadSession().then(u => {
            setUser(u);
            setName(u?.full_name ?? "");
        });
    }, []);

    const start = (what: Busy) => {
        setBusy(what);
        setError(null);
        setNotice(null);
    };

    // Every session has ended (this one too): clear this browser's cookies and go to the sign-in page
    const endHere = async (why: "password" | "everywhere") => {
        await logout();
        router.push(`/login?redirect=/account&ended=${why}`);
    };

    const saveName = async (event: FormEvent) => {
        event.preventDefault();
        start("name");
        try {
            await api("/api/v1/account", { method: "PATCH", json: { full_name: name } });
            setUser(await loadSession());
            setNotice("Your name is saved.");
        } catch (e: any) {
            setError(e?.message ?? "Your name couldn't be saved.");
        } finally {
            setBusy(null);
        }
    };

    const changePassword = async (event: FormEvent) => {
        event.preventDefault();
        if (next !== again) {
            setError("The two new passwords don't match.");
            return;
        }
        start("password");
        try {
            await api("/api/v1/account/password", { method: "POST", json: { current_password: current, new_password: next } });
            await endHere("password");
        } catch (e: any) {
            setError(e?.message ?? "Your password couldn't be changed.");
            setBusy(null);
        }
    };

    const signOutEverywhere = async () => {
        start("everywhere");
        try {
            await api("/api/v1/account/sign-out-everywhere", { method: "POST" });
            await endHere("everywhere");
        } catch (e: any) {
            setError(e?.message ?? "Couldn't sign out everywhere.");
            setBusy(null);
        }
    };

    const download = async () => {
        start("export");
        try {
            const data = await api("/api/v1/account/export");
            const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
            const link = document.createElement("a");
            link.href = url;
            link.download = "pendu-my-data.json";
            link.click();
            URL.revokeObjectURL(url);
        } catch (e: any) {
            setError(e?.message ?? "Could not prepare your data.");
        } finally {
            setBusy(null);
        }
    };

    const remove = async (event: FormEvent) => {
        event.preventDefault();
        start("delete");
        try {
            await api("/api/v1/account/delete", { method: "POST", json: { password, confirm } });
            // The account is gone: clear what this browser kept about it, then the session cookies
            try {
                localStorage.removeItem("user_profile");
                sessionStorage.removeItem("user_profile_id");
            } catch {
                // storage unavailable: nothing to clear
            }
            await logout();
            router.push("/");
        } catch (e: any) {
            setError(e?.message ?? "Could not delete the account.");
            setBusy(null);
        }
    };

    if (user === undefined) return <p role="status" className="p-8 text-sm text-muted">Loading…</p>;
    if (user === null) {
        return <SignInPrompt title="Your account" redirect="/account"
            purpose="Sign in to change your name or password, sign out on every device, download everything Pendu stores about you, or delete your account." />;
    }

    return (
        <div className="p-4 md:p-8 max-w-3xl mx-auto space-y-8">
            <header className="space-y-1">
                <h1 className="font-display text-[30px] md:text-[36px] leading-tight font-semibold tracking-tight">Your account</h1>
                <p className="text-sm text-muted">Signed in as {user.email}</p>
            </header>

            {error && <div role="alert" className="p-4 rounded-xl border border-danger-tint bg-danger-tint text-sm text-danger">{error}</div>}
            {notice && <div role="status" className="p-4 rounded-xl border border-ok-tint bg-ok-tint text-sm text-ok">{notice}</div>}

            <section aria-labelledby="details" className={card}>
                <h2 id="details" className="font-display text-[22px] font-semibold">Your details</h2>
                <Form onSubmit={saveName} className="space-y-4">
                    <div>
                        <label className={label}>
                            Your name
                            <input name="full_name" required maxLength={255} autoComplete="name" className={field}
                                value={name} onChange={(e) => setName(e.target.value)} />
                        </label>
                        <FieldError name="full_name" />
                    </div>
                    <div className="text-sm">
                        <p className="font-semibold text-muted">Email</p>
                        <p>{user.email}</p>
                        <p className="text-xs text-subtle">You sign in with it; it can&apos;t be changed here.</p>
                    </div>
                    <button type="submit" disabled={busy !== null || name.trim() === (user.full_name ?? "")} className={secondaryButton}>
                        {busy === "name" ? "Saving…" : "Save name"}
                    </button>
                </Form>
            </section>

            <section aria-labelledby="profile" className={card}>
                <h2 id="profile" className="font-display text-[22px] font-semibold">Your profile</h2>
                <p className="text-sm text-muted">What Pendu uses to tailor answers, your SOP drafts and the readiness check.</p>
                <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm font-semibold">
                    <Link href="/onboarding" className="inline-flex items-center text-accent hover:underline underline-offset-2">
                        Edit your profile <ArrowRight className="ml-1.5 h-4 w-4" aria-hidden />
                    </Link>
                    <Link href="/readiness" className="inline-flex items-center text-accent hover:underline underline-offset-2">
                        Your readiness details <ArrowRight className="ml-1.5 h-4 w-4" aria-hidden />
                    </Link>
                </div>
            </section>

            <section aria-labelledby="password-heading" className={card}>
                <h2 id="password-heading" className="font-display text-[22px] font-semibold">Password</h2>
                <Form onSubmit={changePassword} className="space-y-4">
                    <p className="text-sm text-muted">
                        Changing it signs you out on every device, this one included. At least 10 characters, with a letter and a number.
                    </p>
                    <div>
                        <label className={label}>
                            Current password
                            <input name="current_password" type="password" required autoComplete="current-password" className={field}
                                value={current} onChange={(e) => setCurrent(e.target.value)} />
                        </label>
                        <FieldError name="current_password" />
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <div>
                            <label className={label}>
                                New password
                                <input name="new_password" type="password" required minLength={10} maxLength={128} autoComplete="new-password"
                                    className={field} value={next} onChange={(e) => setNext(e.target.value)} />
                            </label>
                            <FieldError name="new_password" />
                        </div>
                        <div>
                            <label className={label}>
                                New password again
                                <input name="new_password_again" type="password" required autoComplete="new-password" className={field}
                                    value={again} onChange={(e) => setAgain(e.target.value)} />
                            </label>
                            <FieldError name="new_password_again" />
                        </div>
                    </div>
                    <button type="submit" disabled={busy !== null} className={secondaryButton}>
                        <KeyRound className="h-4 w-4" aria-hidden /> {busy === "password" ? "Changing…" : "Change password"}
                    </button>
                </Form>
            </section>

            <section aria-labelledby="sessions" className={card}>
                <h2 id="sessions" className="font-display text-[22px] font-semibold">Signed-in devices</h2>
                <p className="text-sm text-muted">
                    Signed in on a computer you no longer use, or think someone else has your session? End every session at once,
                    this one included. Then sign in again here.
                </p>
                {confirmEverywhere ? (
                    <div className="flex flex-wrap items-center gap-3">
                        <span className="text-sm font-semibold">Sign out on every device?</span>
                        <button onClick={signOutEverywhere} disabled={busy !== null}
                            className="flex min-h-10 items-center gap-2 px-4 rounded-lg bg-accent text-accent-ink text-sm font-semibold hover:bg-accent-strong disabled:opacity-50">
                            <LogOut className="h-4 w-4" aria-hidden /> {busy === "everywhere" ? "Signing out…" : "Yes, sign out everywhere"}
                        </button>
                        <button onClick={() => setConfirmEverywhere(false)} disabled={busy !== null} className={secondaryButton}>Cancel</button>
                    </div>
                ) : (
                    <button onClick={() => setConfirmEverywhere(true)} disabled={busy !== null} className={secondaryButton}>
                        <LogOut className="h-4 w-4" aria-hidden /> Sign out everywhere
                    </button>
                )}
            </section>

            <section aria-labelledby="data" className={card}>
                <h2 id="data" className="font-display text-[22px] font-semibold">Your data</h2>
                <p className="text-sm text-muted">
                    Download everything stored about you (account, profile, conversations, applications, drafts) as one
                    file. What is stored and for how long is described on the{" "}
                    <Link href="/privacy" className="font-semibold text-accent hover:underline underline-offset-2">privacy page</Link>.
                </p>
                <button onClick={download} disabled={busy !== null} className={secondaryButton}>
                    <Download className="h-4 w-4" aria-hidden /> {busy === "export" ? "Preparing…" : "Download my data"}
                </button>
            </section>

            <section aria-labelledby="delete" className="p-6 rounded-2xl border border-danger-tint bg-surface shadow-sm space-y-4">
                <h2 id="delete" className="font-display text-[22px] font-semibold text-danger">Delete account</h2>
                {user.is_admin ? (
                    <p className="text-sm text-muted">
                        Administrator accounts can&apos;t be deleted here. The owner removes them with{" "}
                        <code className="text-xs">scripts/delete_account.py</code>.
                    </p>
                ) : (
                    <Form onSubmit={remove} className="space-y-4">
                        <p className="text-sm text-muted">
                            This permanently deletes your account, profile, conversations, tracked applications, drafts,
                            uploads and request records. It cannot be undone. Download your data first if you want a copy.
                        </p>
                        <div>
                            <label className={label}>
                                Your password
                                <input name="password" type="password" required autoComplete="current-password" className={dangerField}
                                    value={password} onChange={(e) => setPassword(e.target.value)} />
                            </label>
                            <FieldError name="password" />
                        </div>
                        <div>
                            <label className={label}>
                                Type DELETE to confirm
                                <input name="confirm" required autoComplete="off" className={dangerField} value={confirm} onChange={(e) => setConfirm(e.target.value)} />
                            </label>
                            <FieldError name="confirm" />
                        </div>
                        <button type="submit" disabled={busy !== null || confirm !== "DELETE" || !password}
                            className="flex min-h-10 items-center gap-2 px-4 rounded-lg bg-danger text-background text-sm font-semibold hover:opacity-90 disabled:opacity-50">
                            <Trash2 className="h-4 w-4" aria-hidden /> {busy === "delete" ? "Deleting…" : "Delete my account"}
                        </button>
                    </Form>
                )}
            </section>
        </div>
    );
}
