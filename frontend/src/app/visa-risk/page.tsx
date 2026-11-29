import { redirect } from "next/navigation";

// The "visa risk" score was replaced by the study permit readiness check (2026-11-29): its thresholds had no source.
// Old links and bookmarks land on the new page.
export default function VisaRiskMoved() {
    redirect("/readiness");
}
