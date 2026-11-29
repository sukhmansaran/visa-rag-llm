import type { Metadata } from "next";
import localFont from "next/font/local";
import "./globals.css";
import { Sidebar } from "@/components/layout/Sidebar";

// The fonts come from npm packages (Fontsource, OFL-1.1, pinned), so neither the build nor the browser contacts Google.
// next/font/google downloaded them at build time, and a CI build failed once when that download did (2026-11-29).
// Variable fonts: one file covers every weight used (Newsreader 400-600, Public Sans 400-700).
const display = localFont({
    src: [
        { path: "../../node_modules/@fontsource-variable/newsreader/files/newsreader-latin-wght-normal.woff2", style: "normal" },
        { path: "../../node_modules/@fontsource-variable/newsreader/files/newsreader-latin-wght-italic.woff2", style: "italic" },
    ],
    weight: "200 800", variable: "--font-display", display: "swap",
});
const body = localFont({
    src: [{ path: "../../node_modules/@fontsource-variable/public-sans/files/public-sans-latin-wght-normal.woff2", style: "normal" }],
    weight: "100 900", variable: "--font-body", display: "swap",
});

export const metadata: Metadata = {
    title: "Pendu | Canadian study permit and visa answers",
    description: "Answers to Canadian study permit, work and visa questions from official IRCC pages, with sources. Information, not legal advice.",
};

export default function RootLayout({
    children,
}: Readonly<{
    children: React.ReactNode;
}>) {
    return (
        <html lang="en" className={`${display.variable} ${body.variable}`}>
            <body className="font-sans antialiased">
                {/* Phones: the navigation's top bar above the page; from 768 px, sidebar beside it. dvh: the
                    height actually visible on a phone, so the chat's question box isn't under the browser bar */}
                <div className="flex flex-col md:flex-row bg-background text-foreground h-dvh overflow-hidden">
                    <Sidebar />
                    <main className="flex-1 min-h-0 overflow-y-auto w-full">
                        {children}
                    </main>
                </div>
            </body>
        </html>
    );
}
