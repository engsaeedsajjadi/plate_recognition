"use client";

import Link from "next/link";

import { useSession } from "@/components/shell";
import { PageTitle, useLoad, useT } from "@/components/ui";

function Stat({ label, path, href }: { label: string; path: string; href: string }) {
  const t = useT();
  const { data } = useLoad<{ total: number }>(path, 15000);
  return (
    <Link href={href} className="rounded-lg border border-line bg-surface p-4 hover:bg-surface-2">
      <p className="text-sm text-muted">{t(label)}</p>
      <p className="mt-1 text-3xl font-semibold">{data ? data.total : "—"}</p>
    </Link>
  );
}

export default function OverviewPage() {
  const t = useT();
  const { can } = useSession();
  return (
    <>
      <PageTitle>{t("overview")}</PageTitle>
      <div className="grid gap-3 sm:grid-cols-3">
        {can("recognition:read") ? (
          <>
            <Stat label="results" path="/recognition/results?limit=1" href="/results" />
            <Stat label="pendingReviews" path="/recognition/results?limit=1&review_status=pending" href="/results" />
          </>
        ) : null}
        {can("vehicle:read") ? <Stat label="registered" path="/vehicles?limit=1" href="/vehicles" /> : null}
      </div>
    </>
  );
}
