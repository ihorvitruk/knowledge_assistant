import { describe, expect, it } from "vitest";
import type { Models, ProviderInfo } from "../src/api";
import { anyAvailable, choiceFromKey, choiceKey, defaultChoice, effectiveChoice, onlineNotice, unavailableProviders, validChoice } from "../src/models";

const ollama = (over: Partial<ProviderInfo> = {}): ProviderInfo => ({
  name: "ollama", label: "Ollama (this computer)", online: false, available: true, models: ["ornith:35b", "flint:40b"], hint: "", ...over,
});
const gemini = (over: Partial<ProviderInfo> = {}): ProviderInfo => ({
  name: "gemini", label: "Google AI Studio (Gemini)", online: true, available: true, models: ["gemini-a", "gemini-b"], hint: "", ...over,
});
const down = ollama({ available: false, models: [], hint: "Ollama is not running at http://localhost:11434/v1. Open the Ollama app or run: ollama serve" });
const noKey = gemini({ available: false, models: [], hint: "no Gemini key: put it in secrets.toml as [gemini] api_key" });
const models = (...providers: ProviderInfo[]): Models => ({ default_provider: "ollama", default_model: "ornith:35b", providers });

describe("the default model", () => {
  it("is the configured one when its provider is available", () => {
    expect(defaultChoice(models(ollama(), gemini()))).toEqual({ provider: "ollama", model: "ornith:35b" });
  });
  it("is the provider's first model when the configured model is not installed there", () => {
    expect(defaultChoice(models(ollama({ models: ["flint:40b"] }), gemini()))).toEqual({ provider: "ollama", model: "flint:40b" });
  });
  it("is nothing when the configured provider is down: the page never moves to an online provider by itself", () => {
    expect(defaultChoice(models(down, gemini()))).toBeNull();
  });
  it("is nothing when nothing is available", () => {
    expect(defaultChoice(models(down, noKey))).toBeNull();
  });
});

describe("the choice", () => {
  const both = models(ollama(), gemini());
  it("a valid choice wins over the default", () => {
    expect(effectiveChoice(both, { provider: "gemini", model: "gemini-b" })).toEqual({ provider: "gemini", model: "gemini-b" });
  });
  it("a choice whose provider went away is dropped", () => {
    const now = models(down, gemini());
    expect(validChoice(now, { provider: "ollama", model: "ornith:35b" })).toBeNull();
    expect(effectiveChoice(now, { provider: "ollama", model: "ornith:35b" })).toBeNull();
  });
  it("a choice of a model the provider no longer lists is dropped", () => {
    expect(validChoice(both, { provider: "gemini", model: "gone" })).toBeNull();
  });
  it("round-trips through the picker's value, also for a model name with a slash or a colon", () => {
    const choice = { provider: "ollama", model: "hf.co/org/model:Q4" };
    expect(choiceFromKey(choiceKey(choice))).toEqual(choice);
  });
});

describe("the four states", () => {
  it("both available", () => {
    const m = models(ollama(), gemini());
    expect(anyAvailable(m)).toBe(true);
    expect(unavailableProviders(m)).toEqual([]);
  });
  it("Ollama down", () => {
    const m = models(down, gemini());
    expect(anyAvailable(m)).toBe(true);
    expect(unavailableProviders(m).map((p) => p.name)).toEqual(["ollama"]);
  });
  it("no Gemini key", () => {
    expect(unavailableProviders(models(ollama(), noKey)).map((p) => p.name)).toEqual(["gemini"]);
  });
  it("both unavailable", () => {
    const m = models(down, noKey);
    expect(anyAvailable(m)).toBe(false);
    expect(unavailableProviders(m)).toHaveLength(2);
  });
});

it("the online notice says what leaves the computer and what stays", () => {
  const text = onlineNotice(gemini());
  expect(text).toContain("question");
  expect(text).toContain("passages");
  expect(text).toContain("Google AI Studio");
  expect(text).toContain("stay on this computer");
});
