"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { Download, Trash2 } from "lucide-react";
import { AuthUser, loadSession, logout } from "@/lib/auth";
import { api } from "@/lib/api";
import { SignInPrompt } from "@/components/SignInPrompt";
import { Form, FieldError } from "@/components/Form";

// Account page (M6.6, D7): a copy of everything stored about the user, and deletion of the account with all of it.

export default function AccountPage() {
    const router = useRouter();
    const [user, setUser] = useState<AuthUser | null | undefined>(undefined);
    const [password, setPassword] = useState("");
    const [confirm, setConfirm] = useState("");
    const [busy, setBusy] = useState<"export" | "delete" | null>(null);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        loadSession().then(setUser);
    }, []);

    const download = async () => {
        setBusy("export");
        setError(null);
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
        setBusy("delete");
        setError(null);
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
            purpose="Sign in to download everything Pendu stores about you, or to delete your account." />;
    }

    const input = "w-full min-h-10 px-3 py-2 rounded-lg border border-line bg-surface text-sm font-normal text-foreground focus:outline-none focus:ring-2 focus:ring-danger";

    return (
        <div className="p-4 md:p-8 max-w-3xl mx-auto space-y-8">
            <header className="space-y-1">
                <h1 className="font-display text-[30px] md:text-[36px] leading-tight font-semibold tracking-tight">Your account</h1>
                <p className="text-sm text-muted">Signed in as {user.email}</p>
            </header>

            {error && <div role="alert" className="p-4 rounded-xl border border-danger-tint bg-danger-tint text-sm text-danger">{error}</div>}

            <section className="p-6 rounded-2xl border border-line bg-surface shadow-sm space-y-3">
                <h2 className="font-display text-[22px] font-semibold">Your data</h2>
                <p className="text-sm text-muted">
                    Download everything stored about you (account, profile, conversations, applications, drafts) as one
                    file. What is stored and for how long is described on the{" "}
                    <Link href="/privacy" className="font-semibold text-accent hover:underline underline-offset-2">privacy page</Link>.
                </p>
                <button onClick={download} disabled={busy !== null}
                    className="flex min-h-10 items-center gap-2 px-4 rounded-lg border border-line text-sm font-semibold hover:border-accent disabled:opacity-50">
                    <Download className="h-4 w-4" aria-hidden /> {busy === "export" ? "Preparing…" : "Download my data"}
                </button>
            </section>

            <section className="p-6 rounded-2xl border border-danger-tint bg-surface shadow-sm space-y-4">
                <h2 className="font-display text-[22px] font-semibold text-danger">Delete account</h2>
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
                            <label className="block space-y-1 text-sm font-semibold text-muted">
                                Your password
                                <input name="password" type="password" required autoComplete="current-password" className={input}
                                    value={password} onChange={(e) => setPassword(e.target.value)} />
                            </label>
                            <FieldError name="password" />
                        </div>
                        <div>
                            <label className="block space-y-1 text-sm font-semibold text-muted">
                                Type DELETE to confirm
                                <input name="confirm" required autoComplete="off" className={input} value={confirm} onChange={(e) => setConfirm(e.target.value)} />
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
