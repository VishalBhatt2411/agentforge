"use client";

import { Check, Monitor, Moon, Sun, SunMoon } from "lucide-react";
import { useState } from "react";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger } from "@/components/ui/dropdown";
import { THEME_COOKIE } from "@/lib/auth/cookies";

type Theme = "system" | "light" | "dark";

function readTheme(): Theme {
  if (typeof document === "undefined") return "system";
  const t = document.documentElement.getAttribute("data-theme");
  return t === "light" || t === "dark" ? t : "system";
}

function applyTheme(t: Theme) {
  const root = document.documentElement;
  if (t === "system") {
    root.removeAttribute("data-theme");
    document.cookie = `${THEME_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax`;
  } else {
    root.setAttribute("data-theme", t);
    document.cookie = `${THEME_COOKIE}=${t}; Path=/; Max-Age=31536000; SameSite=Lax`;
  }
}

const OPTIONS: { value: Theme; label: string; icon: typeof Sun }[] = [
  { value: "system", label: "System", icon: Monitor },
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
];

export function ThemeMenu() {
  const [theme, setTheme] = useState<Theme>(readTheme);
  return (
    <Menu>
      <MenuTrigger
        aria-label="Theme"
        className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-muted hover:bg-subtle hover:text-ink"
      >
        <SunMoon aria-hidden className="h-4 w-4" />
      </MenuTrigger>
      <MenuContent align="end" className="min-w-40">
        <MenuLabel>Theme</MenuLabel>
        {OPTIONS.map(({ value, label, icon: Icon }) => (
          <MenuItem
            key={value}
            onSelect={() => {
              setTheme(value);
              applyTheme(value);
            }}
          >
            <Icon aria-hidden className="h-4 w-4" />
            <span className="flex-1">{label}</span>
            {theme === value ? <Check aria-hidden className="h-4 w-4 text-accent-fg" /> : null}
          </MenuItem>
        ))}
      </MenuContent>
    </Menu>
  );
}
