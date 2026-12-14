import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { initialTheme, useTheme } from "../src/theme";

describe("initialTheme", () => {
  it("uses the stored choice first, then the system setting", () => {
    expect(initialTheme("dark", false)).toBe("dark");
    expect(initialTheme("light", true)).toBe("light");
    expect(initialTheme(null, true)).toBe("dark");
    expect(initialTheme("junk", false)).toBe("light");
  });
});

describe("useTheme", () => {
  beforeEach(() => localStorage.clear());
  it("toggles, marks the page and remembers the choice", () => {
    const { result } = renderHook(() => useTheme());
    const first = result.current.theme;
    act(() => result.current.toggle());
    expect(result.current.theme).not.toBe(first);
    expect(document.documentElement.dataset.theme).toBe(result.current.theme);
    expect(localStorage.getItem("ka-theme")).toBe(result.current.theme);
  });
});
