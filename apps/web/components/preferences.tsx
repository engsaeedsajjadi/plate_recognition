"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { dictionaries, LOCALES, type Dictionary, type Locale } from "@/lib/i18n";

type Theme = "light" | "dark";

interface Preferences {
  locale: Locale;
  theme: Theme;
  t: Dictionary;
  setLocale: (locale: Locale) => void;
  toggleTheme: () => void;
}

const PreferencesContext = createContext<Preferences | null>(null);

function readStored<T extends string>(key: string, allowed: readonly T[]): T | null {
  try {
    const value = window.localStorage.getItem(key);
    return value && (allowed as readonly string[]).includes(value) ? (value as T) : null;
  } catch {
    return null; // storage can be blocked (private mode, policies)
  }
}

function store(key: string, value: string) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* non-essential convenience */
  }
}

export function PreferencesProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>("fa");
  const [theme, setTheme] = useState<Theme>("light");

  useEffect(() => {
    const storedLocale = readStored<Locale>("anpr.locale", ["fa", "en"]);
    const storedTheme = readStored<Theme>("anpr.theme", ["light", "dark"]);
    const systemDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- hydrate from browser-only state after mount
    if (storedLocale) setLocaleState(storedLocale);
    setTheme(storedTheme ?? (systemDark ? "dark" : "light"));
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    root.lang = locale;
    root.dir = LOCALES[locale].dir;
    root.classList.toggle("dark", theme === "dark");
  }, [locale, theme]);

  const setLocale = useCallback((next: Locale) => {
    setLocaleState(next);
    store("anpr.locale", next);
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme((current) => {
      const next = current === "dark" ? "light" : "dark";
      store("anpr.theme", next);
      return next;
    });
  }, []);

  const value = useMemo(
    () => ({ locale, theme, t: dictionaries[locale], setLocale, toggleTheme }),
    [locale, theme, setLocale, toggleTheme],
  );
  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>;
}

export function usePreferences(): Preferences {
  const context = useContext(PreferencesContext);
  if (!context) throw new Error("usePreferences must be used inside PreferencesProvider");
  return context;
}
