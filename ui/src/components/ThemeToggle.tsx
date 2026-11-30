import { Moon, Sun } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { applyTheme, initialTheme, type Theme } from "@/lib/theme";

/** Header icon button between light and dark; starts from the stored or system mode (ADR-13). */
export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(() => {
    const start = initialTheme();
    applyTheme(start);
    return start;
  });
  const next: Theme = theme === "dark" ? "light" : "dark";
  const label = next === "dark" ? "Dark mode" : "Light mode";
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label={label}
      title={label}
      onClick={() => {
        applyTheme(next);
        setTheme(next);
      }}
    >
      {next === "dark" ? <Moon aria-hidden /> : <Sun aria-hidden />}
    </Button>
  );
}
