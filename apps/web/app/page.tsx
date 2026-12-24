"use client";

import Link from "next/link";

import { useSession } from "@/components/shell";
import { ErrorNote, PageTitle, useLoad, useT } from "@/components/ui";

const STATS = [
  ["passages_today", "passages", "/live"],
  ["pending_reviews", "pendingReviews", "/results"],
  ["registered_vehicles", "registered", "/vehicles"],
  ["parked", "parked", "/parking"],
  ["cameras_online", "activeCameras", "/cameras"],
  ["cameras_offline", "offlineCameras", "/cameras"],
  ["open_alerts", "openAlerts", "/alerts"],
] as const;

export default function OverviewPage() {
  const t = useT();
  const { can } = useSession();
  const { data, error } = useLoad<Record<string, number>>(can("recognition:read") ? "/analytics/overview" : null, 15000);
  return (
    <>
      <PageTitle>{t("overview")}</PageTitle>
      <ErrorNote message={error} />
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {STATS.map(([field, label, href]) => (
          <Link key={field} href={href} className="rounded-lg border border-line bg-surface p-4 hover:bg-surface-2">
            <p className="text-sm text-muted">{t(label)}</p>
            <p className="mt-1 text-3xl font-semibold">{data ? data[field] : "—"}</p>
          </Link>
        ))}
      </div>
    </>
  );
}
