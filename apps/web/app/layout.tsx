import type { Metadata } from "next";
import localFont from "next/font/local";

import { AppHeader } from "@/components/app-header";
import { PreferencesProvider } from "@/components/preferences";
import { AppShell } from "@/components/shell";

import "./globals.css";

// Self-hosted so on-premise and edge installations work without internet access.
const vazirmatn = localFont({
  src: "./fonts/Vazirmatn-Variable.woff2",
  weight: "100 900",
  display: "swap",
  variable: "--font-vazirmatn",
});

export const metadata: Metadata = {
  title: "Plate Recognition Enterprise",
  description: "Automatic number plate recognition platform",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="fa" dir="rtl" className={`${vazirmatn.variable} h-full antialiased`} suppressHydrationWarning>
      <body className="flex min-h-full flex-col bg-canvas text-ink">
        <PreferencesProvider>
          <AppHeader />
          <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6">
            <AppShell>{children}</AppShell>
          </main>
        </PreferencesProvider>
      </body>
    </html>
  );
}
