import type { Metadata, Viewport } from "next";
import { cookies } from "next/headers";
import type { ReactNode } from "react";
import { THEME_COOKIE } from "@/lib/auth/cookies";
import { Providers } from "./providers";
import "./globals.css";

const appName = process.env["NEXT_PUBLIC_APP_NAME"] ?? "AgentForge";

export const metadata: Metadata = {
  title: { default: appName, template: `%s · ${appName}` },
  description: "The Agentforce Implementation Factory — reviewed, validated, tested and human-approved Agentforce deployments.",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  colorScheme: "light dark",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  const theme = (await cookies()).get(THEME_COOKIE)?.value;
  return (
    <html lang="en" {...(theme === "light" || theme === "dark" ? { "data-theme": theme } : {})} suppressHydrationWarning>
      <body>
        <a href="#main" className="skip-link">
          Skip to main content
        </a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
