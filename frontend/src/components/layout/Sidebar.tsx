"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
    LayoutDashboard,
    ShieldCheck,
    ClipboardList,
    FileEdit,
    MessageSquare,
    ClipboardCheck,
    LogOut,
    UserCircle,
    LogIn,
    Menu,
    X,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { getUser, isAuthenticated, loadSession, logout } from "@/lib/auth";

const navItems = [
    { name: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
    { name: "Readiness", href: "/readiness", icon: ShieldCheck },
    { name: "Applications", href: "/applications", icon: ClipboardList },
    { name: "Statement of Purpose", href: "/sop", icon: FileEdit },
    { name: "Ask Pendu", href: "/chat", icon: MessageSquare },
];

// Shown to administrators only; the admin API checks again on every request (M6.5)
const adminItem = { name: "Admin", href: "/admin", icon: ClipboardCheck };
// Signed-in users: download or delete their data (M6.6)
const accountItem = { name: "Account", href: "/account", icon: UserCircle };

/**
 * The app's navigation. From 768 px wide it is a fixed sidebar; below that, a top bar whose menu button opens the
 * same navigation as a drawer (a 256 px sidebar left a phone 134 px for the page).
 */
export function Sidebar() {
    const pathname = usePathname();
    const router = useRouter();
    const [user, setUser] = useState<any>(null);
    // null until this device's sign-in is read: a "Sign in" link then no longer flashes for people who are signed in
    const [authed, setAuthed] = useState<boolean | null>(null);
    const [menuOpen, setMenuOpen] = useState(false);
    const menuButtonRef = useRef<HTMLButtonElement>(null);
    const drawerRef = useRef<HTMLDivElement>(null);

    useEffect(() => {
        setAuthed(isAuthenticated());
        setUser(getUser());
        // Confirm with the server (renews an expired access token from the refresh cookie)
        loadSession().then((current) => {
            setAuthed(current !== null);
            setUser(current);
        });
        setMenuOpen(false); // choosing a page closes the menu
    }, [pathname]);

    // The open drawer takes the keyboard: focus moves into it, Escape closes it and focus returns to the button
    useEffect(() => {
        if (!menuOpen) return;
        drawerRef.current?.querySelector<HTMLElement>("a, button")?.focus();
        const onKey = (e: KeyboardEvent) => {
            if (e.key === "Escape") {
                setMenuOpen(false);
                menuButtonRef.current?.focus();
            }
        };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [menuOpen]);

    // Don't show navigation on landing page, onboarding, login or signup
    if (pathname === "/" || pathname === "/onboarding" || pathname === "/login" || pathname === "/signup") {
        return null;
    }

    const handleLogout = async () => {
        await logout();
        setUser(null);
        setAuthed(false);
        setMenuOpen(false);
        router.push("/login");
    };

    const items = [...navItems, ...(authed ? [accountItem] : []), ...(user?.is_admin ? [adminItem] : [])];

    const brand = (
        <>
            <span className="font-display italic text-[28px] leading-none font-medium text-rail-ink">Pendu<span className="text-hi">.</span></span>
        </>
    );

    const panel = (
        <>
            <nav aria-label="Main" className="flex-1 px-4 space-y-1 overflow-y-auto">
                {items.map((item) => {
                    const isActive = pathname === item.href;
                    return (
                        <Link
                            key={item.href}
                            href={item.href}
                            aria-current={isActive ? "page" : undefined}
                            className={cn(
                                "flex items-center gap-3 px-3 min-h-10 py-2 rounded-lg text-[15px] transition-colors",
                                isActive
                                    ? "bg-white/10 text-rail-ink font-semibold"
                                    : "text-rail-muted hover:text-rail-ink hover:bg-white/5"
                            )}
                        >
                            <item.icon className="h-4 w-4" aria-hidden />
                            <span className={isActive ? "underline decoration-hi decoration-2 underline-offset-[6px]" : undefined}>{item.name}</span>
                        </Link>
                    );
                })}
            </nav>

            <div className="p-4 border-t border-white/10 space-y-4">
                {/* Not known yet (the first moment after a page loads): neither signed in nor "Sign in" */}
                {authed === null ? <div className="h-[100px]" aria-hidden /> : (<>
                {authed ? (
                    // Who is signed in: name, then the email (a status word here read like a "Sign in" button)
                    <Link href="/account" aria-label="Your account"
                        className="flex items-center gap-3 px-3 py-1 rounded-lg hover:bg-white/5 transition-colors">
                        <UserCircle className="h-8 w-8 text-rail-muted shrink-0" aria-hidden />
                        <div className="flex flex-col min-w-0">
                            <span className="text-sm font-semibold text-rail-ink truncate">
                                {user?.full_name || (user?.email ? user.email.split("@")[0] : "Your account")}
                            </span>
                            <span className="text-xs text-rail-muted truncate">
                                {user?.is_admin ? "Administrator" : user?.email ?? "Your account"}
                            </span>
                        </div>
                    </Link>
                ) : (
                    <div className="flex items-center gap-3 px-3">
                        <UserCircle className="h-8 w-8 text-rail-muted shrink-0" aria-hidden />
                        <div className="flex flex-col min-w-0">
                            <span className="text-sm font-semibold text-rail-ink truncate">Guest</span>
                            <span className="text-xs text-rail-muted truncate">Not signed in</span>
                        </div>
                    </div>
                )}
                {authed ? (
                    <button
                        onClick={handleLogout}
                        className="flex items-center gap-3 px-3 min-h-10 py-2 text-[15px] text-rail-muted hover:text-rail-ink w-full transition-colors rounded-lg hover:bg-white/5"
                    >
                        <LogOut className="h-4 w-4" aria-hidden />
                        Log out
                    </button>
                ) : (
                    <Link
                        href={`/login?redirect=${encodeURIComponent(pathname)}`}
                        className="flex items-center gap-3 px-3 min-h-10 py-2 text-[15px] font-semibold text-hi hover:text-rail-ink w-full transition-colors rounded-lg hover:bg-white/5"
                    >
                        <LogIn className="h-4 w-4" aria-hidden />
                        Sign in
                    </Link>
                )}
                </>)}
                <div className="flex gap-4 px-3 text-xs text-rail-muted">
                    <Link href="/privacy" className="hover:text-rail-ink">Privacy</Link>
                    <Link href="/terms" className="hover:text-rail-ink">Terms</Link>
                </div>
            </div>
        </>
    );

    return (
        <>
            {/* Phones and small tablets: a top bar with the menu button */}
            <header className="md:hidden flex items-center justify-between h-14 px-4 bg-rail text-rail-ink shrink-0">
                <Link href="/chat" aria-label="Pendu, ask a question">{brand}</Link>
                <button
                    ref={menuButtonRef}
                    type="button"
                    onClick={() => setMenuOpen(true)}
                    aria-label="Open menu"
                    aria-expanded={menuOpen}
                    aria-controls="mobile-menu"
                    className="h-10 w-10 -mr-2 flex items-center justify-center rounded-lg text-rail-ink hover:bg-white/10"
                >
                    <Menu className="h-5 w-5" aria-hidden />
                </button>
            </header>

            {menuOpen && (
                <div className="md:hidden fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Menu">
                    <div className="absolute inset-0 bg-black/50" onClick={() => setMenuOpen(false)} aria-hidden />
                    <div id="mobile-menu" ref={drawerRef}
                        className="absolute inset-y-0 left-0 w-72 max-w-[85vw] flex flex-col bg-rail text-rail-ink shadow-2xl">
                        <div className="flex items-center justify-between h-14 px-4 shrink-0">
                            {brand}
                            <button
                                type="button"
                                onClick={() => { setMenuOpen(false); menuButtonRef.current?.focus(); }}
                                aria-label="Close menu"
                                className="h-10 w-10 -mr-2 flex items-center justify-center rounded-lg text-rail-ink hover:bg-white/10"
                            >
                                <X className="h-5 w-5" aria-hidden />
                            </button>
                        </div>
                        <div className="flex-1 min-h-0 flex flex-col pt-2">{panel}</div>
                    </div>
                </div>
            )}

            {/* From 768 px: the fixed sidebar */}
            <aside className="hidden md:flex flex-col w-64 h-full bg-rail text-rail-ink shrink-0">
                <div className="px-6 pt-7 pb-6">
                    {brand}
                    <p className="text-xs text-rail-muted mt-2">Canadian study and visa answers</p>
                </div>
                {panel}
            </aside>
        </>
    );
}
