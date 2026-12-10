"use client";

import { useCallback, useLayoutEffect, useSyncExternalStore } from "react";

import Icon from "@/components/ui/icons";

export type Theme = "light" | "dark";

export const THEME_EVENT = "clarity-theme-changed";

const THEME_KEY = "clarity-theme";

export function themeFromStorage(): Theme {
  if (typeof window === "undefined") return "light";
  return window.localStorage.getItem(THEME_KEY) === "dark" ? "dark" : "light";
}

export function applyTheme(theme: Theme) {
  if (typeof document === "undefined") return;
  document.documentElement.setAttribute("data-theme", theme);
  try {
    window.localStorage.setItem(THEME_KEY, theme);
  } catch {
    // Private mode or blocked storage: the current page still switches.
  }
  window.dispatchEvent(new Event(THEME_EVENT));
}

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(THEME_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(THEME_EVENT, onChange);
  };
}

function serverTheme(): Theme {
  return "light";
}

export default function ThemeToggle({ className = "" }: { className?: string }) {
  const theme = useSyncExternalStore(subscribe, themeFromStorage, serverTheme);

  // React Strict Mode clears attributes it does not manage on the dev remount.
  useLayoutEffect(() => {
    document.documentElement.setAttribute("data-theme", themeFromStorage());
  }, []);

  const toggle = useCallback(() => {
    applyTheme(theme === "dark" ? "light" : "dark");
  }, [theme]);

  const label = theme === "dark" ? "Switch to light mode" : "Switch to dark mode";

  return (
    <button
      type="button"
      onClick={toggle}
      className={`soft-button inline-flex items-center gap-2 ${className}`}
      aria-label={label}
      title={label}
    >
      <Icon name={theme === "dark" ? "sun" : "moon"} className="h-4 w-4" />
      <span className="hidden text-xs sm:inline">{theme === "dark" ? "Light" : "Dark"}</span>
    </button>
  );
}
