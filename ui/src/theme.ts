// Light or dark. The choice is kept in localStorage; before the first choice the system setting decides.
import { useCallback, useEffect, useState } from "react";

export type Theme = "light" | "dark";
const KEY = "ka-theme";

export function initialTheme(stored: string | null, systemDark: boolean): Theme {
  if (stored === "light" || stored === "dark") return stored;
  return systemDark ? "dark" : "light";
}

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(() =>
    initialTheme(localStorage.getItem(KEY), window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false),
  );
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  const toggle = useCallback(() => {
    setTheme((now) => {
      const next = now === "dark" ? "light" : "dark";
      localStorage.setItem(KEY, next);
      return next;
    });
  }, []);
  return { theme, toggle };
}
