"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, Suspense, useContext, useEffect, useState, type ReactNode } from "react";

import { Button, ErrorNote, Form, useT } from "@/components/ui";
import { api, getOrganization, hasSession, onSignedOut, setOrganization, signIn, signOut, type Me, type Membership } from "@/lib/session";

interface Session {
  me: Me;
  membership: Membership | null;
  can: (permission: string) => boolean;
}

const SessionContext = createContext<Session | null>(null);

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession must be used inside AppShell");
  return session;
}

const NAV: [href: string, label: string, permission: string | null][] = [
  ["/", "overview", null],
  ["/recognize", "recognize", "recognition:submit"],
  ["/results", "results", "recognition:read"],
  ["/live", "live", "recognition:read"],
  ["/alerts", "alerts", "recognition:read"],
  ["/vehicles", "vehicles", "vehicle:read"],
  ["/access", "access", "access:read"],
  ["/parking", "parking", "parking:read"],
  ["/cameras", "cameras", "camera:read"],
  ["/branches", "branches", "branch:read"],
  ["/users", "users", "user:read"],
  ["/api-keys", "apiKeys", "user:write"],
  ["/audit", "audit", "audit:read"],
  ["/status", "status", null],
];

function Nav({ can }: { can: Session["can"] }) {
  const pathname = usePathname();
  const t = useT();
  return (
    <nav className="mb-6 flex flex-wrap gap-1 border-b border-line pb-3">
      {NAV.filter(([, , permission]) => !permission || can(permission)).map(([href, label]) => (
        <Link
          key={href}
          href={href}
          aria-current={pathname === href ? "page" : undefined}
          className={`rounded-md px-3 py-1.5 text-sm ${pathname === href ? "bg-accent text-accent-ink" : "hover:bg-surface-2"}`}
        >
          {t(label)}
        </Link>
      ))}
    </nav>
  );
}

function Public({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const t = useT();
  const [error, setError] = useState<string | null>(null);
  if (pathname === "/status") return <>{children}</>;
  return (
    <div className="mx-auto max-w-sm">
      <h1 className="mb-4 text-xl font-semibold">{t("signIn")}</h1>
      <ErrorNote message={error} />
      <Form
        fields={[
          { name: "email", label: "email", type: "email", required: true },
          { name: "password", label: "password", type: "password", required: true },
        ]}
        submitLabel="signIn"
        onSubmit={async (body) => {
          await signIn(String(body.email), String(body.password));
          setError(null);
          window.dispatchEvent(new Event("anpr:signed-in"));
        }}
      />
      <Link href="/status" className="text-sm text-muted underline">
        {t("status")}
      </Link>
    </div>
  );
}

function Gate({ children }: { children: ReactNode }) {
  const t = useT();
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [organization, setSelected] = useState<string | null>(null);

  useEffect(() => {
    const load = () => {
      if (!hasSession()) return setMe(null);
      api<Me>("/auth/me").then(
        (value) => {
          const stored = getOrganization();
          const chosen = value.memberships.find((m) => m.organization_id === stored) ?? value.memberships[0];
          setOrganization(chosen?.organization_id ?? null);
          setSelected(chosen?.organization_id ?? null);
          setMe(value);
        },
        () => setMe(null),
      );
    };
    load();
    window.addEventListener("anpr:signed-in", load);
    const off = onSignedOut(() => setMe(null));
    return () => {
      window.removeEventListener("anpr:signed-in", load);
      off();
    };
  }, []);

  if (me === undefined) return <p className="text-muted">{t("loading")}</p>;
  if (me === null) return <Public>{children}</Public>;

  const membership = me.memberships.find((m) => m.organization_id === organization) ?? null;
  const can = (permission: string) => membership?.permissions.includes(permission) ?? false;
  return (
    <SessionContext.Provider value={{ me, membership, can }}>
      <div className="mb-3 flex flex-wrap items-center justify-end gap-3 text-sm">
        {me.memberships.length > 1 ? (
          <select
            aria-label={t("organization")}
            value={organization ?? ""}
            onChange={(e) => {
              setOrganization(e.target.value);
              setSelected(e.target.value);
            }}
            className="rounded-md border border-line bg-surface px-2 py-1"
          >
            {me.memberships.map((m) => (
              <option key={m.organization_id} value={m.organization_id}>
                {m.organization_name}
              </option>
            ))}
          </select>
        ) : (
          <span className="text-muted">{membership?.organization_name}</span>
        )}
        <span dir="ltr">{me.email}</span>
        <Button onClick={() => void signOut()}>{t("signOut")}</Button>
      </div>
      <Nav can={can} />
      {/* remount pages when the organisation changes so they reload their data */}
      <div key={organization ?? ""}>{children}</div>
    </SessionContext.Provider>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <Suspense>
      <Gate>{children}</Gate>
    </Suspense>
  );
}
