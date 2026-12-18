import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Choice, Models, ProviderInfo } from "../src/api";
import { ModelPicker } from "../src/ModelPicker";

afterEach(cleanup);

const ollama = (over: Partial<ProviderInfo> = {}): ProviderInfo => ({
  name: "ollama", label: "Ollama (this computer)", online: false, available: true, models: ["ornith:35b", "flint:40b"], hint: "", ...over,
});
const gemini = (over: Partial<ProviderInfo> = {}): ProviderInfo => ({
  name: "gemini", label: "Google AI Studio (Gemini)", online: true, available: true, models: ["gemini-a"], hint: "", ...over,
});
const down = ollama({ available: false, models: [], hint: "Ollama is not running at http://localhost:11434/v1. Open the Ollama app or run: ollama serve" });
const noKey = gemini({ available: false, models: [], hint: 'No Gemini key. Put it in secrets.toml as [gemini] api_key = "..."' });
const models = (...providers: ProviderInfo[]): Models => ({ default_provider: "ollama", default_model: "ornith:35b", providers });

function draw(m: Models, choice: Choice | null = null, onChoose = vi.fn()) {
  render(<ModelPicker models={m} choice={choice} disabled={false} onChoose={onChoose} />);
  return onChoose;
}
const button = () => screen.getByRole("button", { name: /Model/ });
const openList = () => userEvent.click(button());
const group = (label: RegExp) => screen.getByRole("group", { name: label });

describe("the page before the list is opened", () => {
  it("shows only the selected model: no note, no provider text, for any state", () => {
    for (const m of [models(ollama(), gemini()), models(down, gemini()), models(ollama(), noKey), models(down, noKey)]) {
      draw(m);
      expect(screen.queryByRole("note")).toBeNull();
      expect(screen.queryByRole("listbox")).toBeNull();
      expect(document.body.textContent).not.toMatch(/not running|secrets\.toml|ollama serve/);
      cleanup();
    }
  });

  it("an online model selected shows a badge and the privacy sentence only as a tooltip", () => {
    draw(models(ollama(), gemini()), { provider: "gemini", model: "gemini-a" });
    expect(button().textContent).toContain("gemini-a");
    expect(within(button()).getByText("online")).toBeTruthy();
    expect(button().getAttribute("title")).toMatch(/question and the passages found in your library are sent to Google AI Studio/);
    expect(document.body.textContent).not.toMatch(/are sent to/);
  });
});

describe("both available", () => {
  it("groups the models by provider, marks the online ones and the default, and selects the configured model", async () => {
    draw(models(ollama(), gemini()));
    expect(button().textContent).toContain("ornith:35b");
    await openList();
    expect(within(group(/Ollama.*local/)).getAllByRole("option")).toHaveLength(2);
    expect(within(group(/Google.*online/)).getByRole("option").textContent).toContain("online");
    expect(screen.getByRole("option", { name: /ornith:35b \(default\)/ }).getAttribute("aria-selected")).toBe("true");
  });

  it("choosing a model reports provider and model and closes the list", async () => {
    const onChoose = draw(models(ollama(), gemini()));
    await openList();
    await userEvent.click(screen.getByRole("option", { name: /gemini-a/ }));
    expect(onChoose).toHaveBeenCalledWith({ provider: "gemini", model: "gemini-a" });
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("Escape closes the list", async () => {
    draw(models(ollama(), gemini()));
    await openList();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).toBeNull();
  });
});

describe("Ollama down", () => {
  it("selects nothing by itself; the list shows the local group greyed out, with no models to choose", async () => {
    draw(models(down, gemini()));
    expect(button().textContent).toContain("Choose a model…");
    await openList();
    const local = group(/Ollama.*not available/);
    expect(local.className).toContain("unavailable");
    expect(within(local).queryAllByRole("option")).toHaveLength(0);
    expect(within(group(/Google.*online/)).getAllByRole("option")).toHaveLength(1);
  });

  it("the (i) button shows why, and what to do, only when pressed", async () => {
    draw(models(down, gemini()));
    await openList();
    expect(screen.queryByRole("note")).toBeNull();
    const why = screen.getByRole("button", { name: /Why is Ollama \(this computer\) not available/ });
    expect(why.getAttribute("title")).toMatch(/ollama serve/); // the hover tooltip
    await userEvent.click(why);
    expect(screen.getByRole("note").textContent).toMatch(/not running.*ollama serve/);
    await userEvent.click(why);
    expect(screen.queryByRole("note")).toBeNull();
  });
});

describe("no Gemini key", () => {
  it("the Gemini group is greyed out and its (i) says which key goes in which file; the local default stays selected", async () => {
    draw(models(ollama(), noKey));
    expect(button().textContent).toContain("ornith:35b");
    await openList();
    expect(group(/Google.*not available/).className).toContain("unavailable");
    await userEvent.click(screen.getByRole("button", { name: /Why is Google AI Studio \(Gemini\) not available/ }));
    expect(screen.getByRole("note").textContent).toMatch(/secrets\.toml.*api_key/);
  });
});

describe("both unavailable", () => {
  it("the button says that no model is available, and both reasons are in the list", async () => {
    draw(models(down, noKey));
    expect(button().textContent).toContain("No model is available");
    await openList();
    expect(screen.getAllByRole("button", { name: /Why is .* not available/ })).toHaveLength(2);
    expect(screen.queryAllByRole("option")).toHaveLength(0);
  });
});

describe("a model with no free quota", () => {
  const limited = gemini({ models: ["gemini-ok"], blocked: { "gemini-limit0": "No free quota for this model (Google answered 429 with limit: 0)." } });

  it("is listed greyed out, cannot be chosen, and its (i) says why", async () => {
    const onChoose = draw(models(ollama(), limited));
    await openList();
    const row = screen.getByText("gemini-limit0").closest("[role=option]") as HTMLElement;
    expect(row.getAttribute("aria-disabled")).toBe("true");
    await userEvent.click(row);
    expect(onChoose).not.toHaveBeenCalled();
    expect(screen.queryByRole("note")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Why is gemini-limit0 not available?" }));
    expect(screen.getByRole("note").textContent).toMatch(/limit: 0/);
    await userEvent.click(screen.getByRole("option", { name: /gemini-ok/ }));
    expect(onChoose).toHaveBeenCalledWith({ provider: "gemini", model: "gemini-ok" });
  });
});
