import type { Config } from "tailwindcss";

// Pendu's design system ("Study notes", Plum & Saffron): every colour is a role defined in src/app/globals.css
const config: Config = {
    content: [
        "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
        "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
        "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
        // Class names also live here (the tracker's stage colours): unscanned, their dark: colours were never generated
        "./src/lib/**/*.{js,ts,jsx,tsx}",
    ],
    theme: {
        extend: {
            colors: {
                background: "var(--background)",
                foreground: "var(--foreground)",
                surface: { DEFAULT: "var(--surface)", muted: "var(--surface-muted)" },
                line: "var(--line)",
                muted: "var(--muted)",
                subtle: "var(--subtle)",
                accent: {
                    DEFAULT: "rgb(var(--accent-rgb) / <alpha-value>)",
                    strong: "rgb(var(--accent-strong-rgb) / <alpha-value>)",
                    ink: "var(--accent-ink)",
                },
                // Kept so any leftover `primary` class follows the palette instead of the old blue
                primary: { DEFAULT: "rgb(var(--accent-rgb) / <alpha-value>)", foreground: "var(--accent-ink)" },
                rail: { DEFAULT: "var(--rail)", ink: "var(--rail-ink)", muted: "var(--rail-muted)" },
                hi: { DEFAULT: "rgb(var(--hi-rgb) / <alpha-value>)", ink: "var(--hi-ink)" },
                note: { DEFAULT: "var(--note)", line: "var(--note-line)" },
                ok: { DEFAULT: "var(--ok)", tint: "var(--ok-tint)" },
                part: { DEFAULT: "var(--part)", tint: "var(--part-tint)" },
                // "absent", not "none": border-none / bg-none are Tailwind's own utilities and would win
                absent: { DEFAULT: "var(--absent)", tint: "var(--absent-tint)" },
                danger: { DEFAULT: "var(--danger)", tint: "var(--danger-tint)" },
            },
            fontFamily: {
                // Newsreader: headings, questions and quotes; Public Sans: everything else
                display: ["var(--font-display)", "Georgia", "serif"],
                sans: ["var(--font-body)", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
            },
        },
    },
    plugins: [],
};
export default config;
