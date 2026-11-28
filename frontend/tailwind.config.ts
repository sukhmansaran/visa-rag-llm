import type { Config } from "tailwindcss";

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
                // Theme-aware tokens (globals.css): use these on cards instead of white/slate shades
                surface: { DEFAULT: "var(--surface)", muted: "var(--surface-muted)" },
                line: "var(--line)",
                muted: "var(--muted)",
                subtle: "var(--subtle)",
                primary: {
                    DEFAULT: "#3b82f6",
                    foreground: "#ffffff",
                },
            },
        },
    },
    plugins: [],
};
export default config;
