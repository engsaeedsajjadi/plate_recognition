"use client";

import { useState } from "react";

import { useSession } from "@/components/shell";
import { inputClass, Plate, Resource, useT } from "@/components/ui";

interface Vehicle {
  id: string;
  plate: string;
  owner_name: string | null;
  make: string | null;
  model: string | null;
  color: string | null;
  status: string;
}

const STATUS = ["active", "inactive", "blocked"].map((v) => ({ value: v, label: v }));

export default function VehiclesPage() {
  const t = useT();
  const { can } = useSession();
  const [plate, setPlate] = useState("");
  return (
    <Resource<Vehicle>
      title="vehicles"
      path="/vehicles"
      listPath={`/vehicles?limit=100${plate ? `&plate=${encodeURIComponent(plate)}` : ""}`}
      idOf={(v) => v.id}
      canWrite={can("vehicle:write")}
      actions={<input aria-label={t("search")} placeholder={t("search")} value={plate} onChange={(e) => setPlate(e.target.value)} className={inputClass} />}
      fields={[
        { name: "plate", label: "plate", required: true, createOnly: true },
        { name: "status", label: "state", type: "select", options: STATUS },
        { name: "owner_name", label: "owner" },
        { name: "make", label: "make" },
        { name: "model", label: "model" },
        { name: "color", label: "color" },
        { name: "notes", label: "notes", type: "textarea" },
      ]}
      columns={[
        { label: "plate", render: (v) => <Plate text={v.plate} /> },
        { label: "owner", render: (v) => v.owner_name ?? "—" },
        { label: "model", render: (v) => [v.make, v.model, v.color].filter(Boolean).join(" · ") || "—" },
        { label: "state", render: (v) => t(v.status) },
      ]}
    />
  );
}
