"use client";

import { ErrorNote, PageTitle, Table, useDate, useLoad, useT } from "@/components/ui";

interface Entry {
  id: string;
  action: string;
  actor_id: string | null;
  target_type: string | null;
  ip_address: string | null;
  created_at: string;
}

export default function AuditPage() {
  const t = useT();
  const date = useDate();
  const { data, error } = useLoad<{ items: Entry[] }>("/audit-logs?limit=100");
  return (
    <>
      <PageTitle>{t("audit")}</PageTitle>
      <ErrorNote message={error} />
      <Table<Entry>
        rows={data?.items ?? null}
        rowKey={(e) => e.id}
        columns={[
          { label: "time", render: (e) => date(e.created_at) },
          { label: "action", render: (e) => <bdi dir="ltr">{e.action}</bdi> },
          { label: "actor", render: (e) => <bdi dir="ltr">{e.actor_id?.slice(0, 8) ?? "—"}</bdi> },
          { label: "address", render: (e) => <bdi dir="ltr">{e.ip_address ?? "—"}</bdi> },
        ]}
      />
    </>
  );
}
