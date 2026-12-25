"use client";

import { usePreferences } from "@/components/preferences";
import { LOCALES, type Locale } from "@/lib/i18n";

export function AppHeader() {
  const { t, locale, setLocale, theme, toggleTheme } = usePreferences();

  return (
    <header className="border-b border-line bg-surface/80 backdrop-blur">
      <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
        <div className="flex items-center gap-3">
          <span
            aria-hidden
            dir="ltr"
            className="grid h-9 w-12 place-items-center rounded-md bg-accent text-xs font-bold tracking-wide text-accent-ink"
          >
            ANPR
          </span>
          <div className="leading-tight">
            <p className="font-semibold">{t.productName}</p>
            <p className="text-xs text-muted">{t.productTagline}</p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <label className="sr-only" htmlFor="locale">
            {t.language}
          </label>
          <select
            id="locale"
            value={locale}
            onChange={(e) => setLocale(e.target.value as Locale)}
            className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm focus-visible:outline-2 focus-visible:outline-accent"
          >
            {(Object.keys(LOCALES) as Locale[]).map((code) => (
              <option key={code} value={code}>
                {LOCALES[code].label}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={t.theme.toggle}
            className="rounded-md border border-line px-3 py-1.5 text-sm transition-colors hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-accent"
          >
            {theme === "dark" ? t.theme.light : t.theme.dark}
          </button>
        </div>
      </div>
    </header>
  );
}
