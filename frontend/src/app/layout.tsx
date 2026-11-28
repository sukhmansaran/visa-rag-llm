import type { Metadata } from "next";
import { Newsreader, Public_Sans } from "next/font/google";
import "./globals.css";
import { Sidebar } from "@/components/layout/Sidebar";

// Self-hosted by Next at build time: the browser loads the fonts from Pendu itself, never from Google
const display = Newsreader({ subsets: ["latin"], style: ["normal", "italic"], weight: ["400", "500", "600"],
    variable: "--font-display", display: "swap" });
const body = Public_Sans({ subsets: ["latin"], weight: ["400", "500", "600", "700"], variable: "--font-body", display: "swap" });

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
