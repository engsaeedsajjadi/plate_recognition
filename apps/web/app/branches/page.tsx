"use client";

import { useSession } from "@/components/shell";
import { Resource, useT } from "@/components/ui";

interface Branch {
  id: string;
  name: string;
  address: string | null;
  is_active: boolean;
}

export default function BranchesPage() {
  const t = useT();
  const { can } = useSession();
  return (
    <Resource<Branch>
      title="branches"
      path="/branches"
      idOf={(b) => b.id}
      canWrite={can("branch:write")}
      fields={[
        { name: "name", label: "name", required: true },
        { name: "address", label: "address" },
        { name: "is_active", label: "active", type: "checkbox", editOnly: true },
      ]}
      columns={[
        { label: "name", render: (b) => b.name },
        { label: "address", render: (b) => b.address ?? "—" },
        { label: "state", render: (b) => t(b.is_active ? "active" : "inactive") },
      ]}
    />
  );
}
