"use client";

import { useState } from "react";

import { useSession } from "@/components/shell";
import { Button, ErrorNote, PageTitle, Plate, Table, useDate, useLoad, useT } from "@/components/ui";
import { api } from "@/lib/session";

interface AlertRow {
  id: string;
  kind: string;
  severity: string;
  message: string;
  created_at: string;
  acknowledged_at: string | null;
}

export default function AlertsPage() {
  const t = useT();
  const date = useDate();
  const { can } = useSession();
  const { data, error, reload } = useLoad<{ items: AlertRow[] }>("/alerts?limit=100", 10000);
  const [failure, setFailure] = useState<string | null>(null);
  return (
    <>
      <PageTitle>{t("alerts")}</PageTitle>
      <ErrorNote message={error ?? failure} />
      <Table<AlertRow>
        rows={data?.items ?? null}
        rowKey={(a) => a.id}
        columns={[
          { label: "time", render: (a) => date(a.created_at) },
          { label: "severity", render: (a) => <span className={a.severity === "critical" ? "font-bold text-danger" : ""}>{t(a.severity)}</span> },
          { label: "category", render: (a) => t(a.kind) },
          {
            label: "message",
            render: (a) => {
              // messages are "text: value", where the value is a plate or a camera name
              const [label, value = ""] = a.message.split(": ", 2);
              return (
                <span dir="ltr">
                  {label}: {/^\d{2}\D/.test(value) ? <Plate text={value} /> : <bdi>{value}</bdi>}
                </span>
              );
            },
          },
          {
            label: "action",
            render: (a) =>
              a.acknowledged_at ? (
                date(a.acknowledged_at)
              ) : can("recognition:review") ? (
                <Button
                  onClick={() =>
                    api(`/alerts/${a.id}`, { method: "PATCH" }).then(reload, (e: Error) => setFailure(e.message))
                  }
                >
                  {t("acknowledge")}
                </Button>
              ) : null,
          },
        ]}
      />
    </>
  );
}
