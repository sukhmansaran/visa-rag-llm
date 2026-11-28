"use client";

import { AlertCircle, RefreshCw } from "lucide-react";

export default function GlobalError({
    error,
    reset,
}: {
    error: Error & { digest?: string };
    reset: () => void;
}) {
    return (
        <html lang="en">
            <body className="flex min-h-screen flex-col items-center justify-center p-6 text-center font-sans bg-[#fdfbfd] text-[#1f1724]">
                <div className="flex h-16 w-16 items-center justify-center rounded-full bg-[#fbe9ec] text-[#b4233c] mb-4">
                    <AlertCircle className="h-8 w-8" />
                </div>
                <h2 className="text-xl font-bold tracking-tight mb-2">
                    Application Error
                </h2>
                <p className="max-w-md text-sm text-[#5a5160] mb-6">
                    {error.message || "A critical error occurred."}
                </p>
                <button
                    onClick={() => reset()}
                    className="inline-flex items-center gap-2 rounded-full bg-[#7a2e7b] px-5 py-2.5 text-sm font-bold text-white hover:bg-[#622163]"
                >
                    <RefreshCw className="h-4 w-4" />
                    Reload application
                </button>
            </body>
        </html>
    );
}
