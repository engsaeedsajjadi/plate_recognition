"use client";

import { useSession } from "@/components/shell";
import { Resource, useDate, useLoad, useT } from "@/components/ui";

interface Member {
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  branch_id: string | null;
  is_active: boolean;
  last_login_at: string | null;
}

const ROLES = ["viewer", "operator", "security_officer", "branch_manager", "admin", "owner"];

export default function UsersPage() {
  const t = useT();
  const date = useDate();
  const { can } = useSession();
  const { data: branches } = useLoad<{ id: string; name: string }[]>("/branches");
  const roleLabel = (role: string) => (role === "owner" ? "owner_role" : role);
  return (
    <Resource<Member>
      title="users"
      path="/users"
      listPath="/users?limit=200"
      idOf={(u) => u.user_id}
      canWrite={can("user:write")}
      fields={[
        { name: "email", label: "email", type: "email", required: true, createOnly: true },
        { name: "full_name", label: "fullName", required: true, createOnly: true },
        { name: "password", label: "password", type: "password", required: true, createOnly: true },
        { name: "role", label: "role", type: "select", options: ROLES.map((r) => ({ value: r, label: roleLabel(r) })) },
        {
          name: "branch_id",
          label: "branch",
          type: "select",
          options: [{ value: "", label: "allBranches" }, ...(branches ?? []).map((b) => ({ value: b.id, label: b.name }))],
        },
        { name: "is_active", label: "active", type: "checkbox", editOnly: true },
      ]}
      columns={[
        { label: "email", render: (u) => <bdi dir="ltr">{u.email}</bdi> },
        { label: "fullName", render: (u) => u.full_name },
        { label: "role", render: (u) => t(roleLabel(u.role)) },
        { label: "branch", render: (u) => branches?.find((b) => b.id === u.branch_id)?.name ?? t("allBranches") },
        { label: "state", render: (u) => t(u.is_active ? "active" : "inactive") },
        { label: "time", render: (u) => date(u.last_login_at) },
      ]}
    />
  );
}
