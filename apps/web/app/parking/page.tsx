"use client";

import { useState } from "react";

import { useSession } from "@/components/shell";
import { Button, ErrorNote, PageTitle, Plate, Resource, Table, download, useDate, useLoad, useT } from "@/components/ui";
import { api } from "@/lib/session";

interface Facility {
  id: string;
  name: string;
  capacity: number;
  occupied: number;
  free_minutes: number;
  hourly_rate: number;
  daily_max: number | null;
  is_active: boolean;
}

interface Stay {
  id: string;
  plate: string;
  status: string;
  entry_at: string;
  exit_at: string | null;
  fee: number | null;
}

export default function ParkingPage() {
  const t = useT();
  const date = useDate();
  const { can } = useSession();
  const { data: branches } = useLoad<{ id: string; name: string }[]>("/branches");
  const { data, error, reload } = useLoad<{ items: Stay[] }>("/parking/sessions?limit=100", 10000);
  const [failure, setFailure] = useState<string | null>(null);
  const canWrite = can("parking:write");
  return (
    <>
      <Resource<Facility>
        title="facilities"
        path="/parking/facilities"
        idOf={(f) => f.id}
        canWrite={canWrite}
        fields={[
          { name: "name", label: "name", required: true },
          { name: "branch_id", label: "branch", type: "select", createOnly: true, options: (branches ?? []).map((b) => ({ value: b.id, label: b.name })) },
          { name: "capacity", label: "capacity", type: "number", required: true },
          { name: "free_minutes", label: "freeMinutes", type: "number" },
          { name: "hourly_rate", label: "hourlyRate", type: "number" },
          { name: "daily_max", label: "dailyMax", type: "number" },
          { name: "is_active", label: "active", type: "checkbox", editOnly: true },
        ]}
        columns={[
          { label: "name", render: (f) => f.name },
          { label: "occupied", render: (f) => <bdi dir="ltr">{f.occupied} / {f.capacity}</bdi> },
          { label: "freeMinutes", render: (f) => f.free_minutes },
          { label: "hourlyRate", render: (f) => f.hourly_rate.toLocaleString() },
          { label: "dailyMax", render: (f) => f.daily_max?.toLocaleString() ?? "—" },
          { label: "state", render: (f) => t(f.is_active ? "active" : "inactive") },
        ]}
      />
      <PageTitle
        actions={
          <Button onClick={() => download("/reports/parking", "parking.csv").catch((e: Error) => setFailure(e.message))}>
            {t("exportCsv")}
          </Button>
        }
      >
        {t("sessions")}
      </PageTitle>
      <ErrorNote message={error ?? failure} />
      <Table<Stay>
        rows={data?.items ?? null}
        rowKey={(s) => s.id}
        columns={[
          { label: "plate", render: (s) => <Plate text={s.plate} /> },
          { label: "entry", render: (s) => date(s.entry_at) },
          { label: "exit", render: (s) => date(s.exit_at) },
          { label: "fee", render: (s) => s.fee?.toLocaleString() ?? "—" },
          { label: "state", render: (s) => t(s.status) },
          {
            label: "action",
            render: (s) =>
              s.status === "open" && canWrite ? (
                <Button
                  onClick={() =>
                    api(`/parking/sessions/${s.id}/close`, { method: "POST" }).then(reload, (e: Error) => setFailure(e.message))
                  }
                >
                  {t("closeSession")}
                </Button>
              ) : null,
          },
        ]}
      />
    </>
  );
}
