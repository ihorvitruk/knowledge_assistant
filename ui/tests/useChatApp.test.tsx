import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ChatReply, ServerMessage } from "../src/api";
import { useChatApp } from "../src/useChatApp";

const message = (id: number, role: "question" | "answer", content: string): ServerMessage => ({
  id, position: id, role, content, created_at: "", answer: role === "answer" ? { model: "m", keywords: "", cited: [], sources: [], details: {} } : null,
});
const json = (status: number, body?: unknown) => new Response(body === undefined ? null : JSON.stringify(body), { status });
const summary = (id: number, title: string) => ({ id, title, created_at: "", updated_at: "", messages: 2 });

/** A fake server: `routes` maps "METHOD /path" to a function that gives the Response (or never answers until aborted). */
function server(routes: Record<string, (init?: RequestInit) => Promise<Response> | Response>) {
  const calls: string[] = [];
  vi.stubGlobal("fetch", (path: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${path}`;
    calls.push(key);
    const route = routes[key];
    return route ? Promise.resolve(route(init)) : Promise.resolve(json(404, { detail: `no route ${key}` }));
  });
  return calls;
}
const hangUntilAborted = (init?: RequestInit) =>
  new Promise<Response>((_, reject) => init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))));

const provider = (name: string, available: boolean, models: string[], online = false) => ({
  name, label: name === "gemini" ? "Google AI Studio (Gemini)" : "Ollama (this computer)", online, available, models, hint: available ? "" : `${name} is not available`,
});
const modelsBody = (providers: unknown[] = [provider("ollama", true, ["m1", "m2"]), provider("gemini", true, ["g1"], true)]) => ({ default_provider: "ollama", default_model: "m1", providers });

const base = {
  "GET /api/chats": () => json(200, [summary(1, "First")]),
  "GET /api/models": () => json(200, modelsBody()),
};

beforeEach(() => vi.useRealTimers());
afterEach(() => vi.unstubAllGlobals());

describe("useChatApp", () => {
  it("loads the chat list and the models when it starts", async () => {
    server(base);
    const { result } = renderHook(() => useChatApp());
    await waitFor(() => expect(result.current.chats).toHaveLength(1));
    await waitFor(() => expect(result.current.models?.default_model).toBe("m1"));
    expect(result.current.selected).toEqual({ provider: "ollama", model: "m1" }); // the configured default
  });

  it("shows the question as waiting, then adds the saved question and answer and refreshes the list", async () => {
    const reply: ChatReply = { chat_id: 7, title: "Why?", question: message(10, "question", "Why?"), answer: message(11, "answer", "Because [1].") };
    let release!: (response: Response) => void;
    server({ ...base, "POST /api/chat": () => new Promise<Response>((resolve) => (release = resolve)) as unknown as Response });
    const { result } = renderHook(() => useChatApp());
    await waitFor(() => expect(result.current.chats).toHaveLength(1));
    act(() => void result.current.send("Why?"));
    expect(result.current.turn).toEqual({ state: "waiting", question: "Why?" });
    expect(result.current.running).toBe(true);
    await act(async () => release(json(200, reply)));
    expect(result.current.turn).toBeNull();
    expect(result.current.saved.map((m) => m.content)).toEqual(["Why?", "Because [1]."]);
    expect(result.current.chatId).toBe(7);
  });

  it("sends the chat id, the provider and the chosen model", async () => {
    const bodies: unknown[] = [];
    server({ ...base, "POST /api/chat": (init) => (bodies.push(JSON.parse(String(init!.body))), json(502, { detail: "x" })) });
    const { result } = renderHook(() => useChatApp());
    await waitFor(() => expect(result.current.models).not.toBeNull());
    act(() => result.current.setChoice({ provider: "gemini", model: "g1" }));
    await act(async () => result.current.send("Q"));
    expect(bodies).toEqual([{ question: "Q", chat_id: null, provider: "gemini", model: "g1" }]);
  });

  it("after a failed question the model list is read again, so a model that just proved to have no quota is greyed out and unselected", async () => {
    let blocked = false;
    server({
      ...base,
      "GET /api/models": () => json(200, modelsBody([provider("ollama", true, ["m1"]), { ...provider("gemini", true, blocked ? [] : ["g1"], true), blocked: blocked ? { g1: "No free quota" } : {} }])),
      "POST /api/chat": () => ((blocked = true), json(502, { detail: "no free quota" })),
    });
    const { result } = renderHook(() => useChatApp());
    await waitFor(() => expect(result.current.models).not.toBeNull());
    act(() => result.current.setChoice({ provider: "gemini", model: "g1" }));
    expect(result.current.selected).toEqual({ provider: "gemini", model: "g1" });
    await act(async () => result.current.send("Q"));
    await waitFor(() => expect(result.current.models?.providers[1]?.blocked).toEqual({ g1: "No free quota" }));
    expect(result.current.selected).toEqual({ provider: "ollama", model: "m1" }); // the choice is dropped: back to the default
  });

  it("without a model list (the route failed) it still asks, and the server's default answers", async () => {
    const bodies: unknown[] = [];
    server({ ...base, "GET /api/models": () => json(500, { detail: "x" }), "POST /api/chat": (init) => (bodies.push(JSON.parse(String(init!.body))), json(502, { detail: "x" })) });
    const { result } = renderHook(() => useChatApp());
    await act(async () => result.current.send("Q"));
    expect(bodies).toEqual([{ question: "Q", chat_id: null, provider: null, model: null }]);
  });

  it("with the local provider down and no choice made, nothing is selected and no question is sent", async () => {
    const calls = server({ ...base, "GET /api/models": () => json(200, modelsBody([provider("ollama", false, []), provider("gemini", true, ["g1"], true)])) });
    const { result } = renderHook(() => useChatApp());
    await waitFor(() => expect(result.current.models).not.toBeNull());
    expect(result.current.selected).toBeNull();
    expect(result.current.canAsk).toBe(false);
    await act(async () => result.current.send("Q"));
    expect(calls).not.toContain("POST /api/chat");
    act(() => result.current.setChoice({ provider: "gemini", model: "g1" })); // a conscious choice of the online model
    expect(result.current.canAsk).toBe(true);
  });

  it("with both providers unavailable nothing can be asked", async () => {
    const calls = server({ ...base, "GET /api/models": () => json(200, modelsBody([provider("ollama", false, []), provider("gemini", false, [], true)])) });
    const { result } = renderHook(() => useChatApp());
    await waitFor(() => expect(result.current.models).not.toBeNull());
    act(() => result.current.setChoice({ provider: "gemini", model: "g1" })); // a stale choice: its provider is gone
    expect(result.current.canAsk).toBe(false);
    await act(async () => result.current.send("Q"));
    expect(calls).not.toContain("POST /api/chat");
  });

  it("Stop leaves a 'stopped' turn and saves nothing", async () => {
    server({ ...base, "POST /api/chat": hangUntilAborted });
    const { result } = renderHook(() => useChatApp());
    act(() => void result.current.send("Slow"));
    act(() => result.current.stop());
    await waitFor(() => expect(result.current.turn).toEqual({ state: "stopped", question: "Slow" }));
    expect(result.current.saved).toEqual([]);
    expect(result.current.running).toBe(false);
  });

  it("marks a 429 as busy and another failure as an error with the API's words", async () => {
    server({ ...base, "POST /api/chat": () => json(429, { detail: "another question" }) });
    const { result } = renderHook(() => useChatApp());
    await act(async () => result.current.send("Q"));
    expect(result.current.turn).toMatchObject({ state: "failed", busy: true });
    server({ ...base, "POST /api/chat": () => json(502, { detail: "Ollama is down" }) });
    await act(async () => result.current.send("Q"));
    expect(result.current.turn).toMatchObject({ state: "failed", busy: false, error: "Ollama is down" });
  });

  it("opens a saved chat and starts a new one", async () => {
    server({ ...base, "GET /api/chats/1": () => json(200, { id: 1, title: "First", messages: [message(1, "question", "Q"), message(2, "answer", "A")] }) });
    const { result } = renderHook(() => useChatApp());
    await act(async () => result.current.open(1));
    expect(result.current.chatId).toBe(1);
    expect(result.current.saved).toHaveLength(2);
    await act(async () => result.current.open(null));
    expect(result.current.chatId).toBeNull();
    expect(result.current.saved).toEqual([]);
  });

  it("leaving a chat while a question runs stops it and shows no 'stopped' notice in the other chat", async () => {
    server({ ...base, "POST /api/chat": hangUntilAborted, "GET /api/chats/1": () => json(200, { id: 1, title: "First", messages: [] }) });
    const { result } = renderHook(() => useChatApp());
    act(() => void result.current.send("Slow"));
    await act(async () => result.current.open(1));
    await act(async () => void (await new Promise((r) => setTimeout(r, 20))));
    expect(result.current.turn).toBeNull();
    expect(result.current.running).toBe(false);
  });

  it("deleting the open chat goes back to a new chat and refreshes the list", async () => {
    let chats = [summary(1, "First")];
    const calls = server({
      "GET /api/chats": () => json(200, chats),
      "GET /api/models": () => json(200, modelsBody()),
      "GET /api/chats/1": () => json(200, { id: 1, title: "First", messages: [message(1, "question", "Q")] }),
      "DELETE /api/chats/1": () => ((chats = []), json(204)),
    });
    const { result } = renderHook(() => useChatApp());
    await act(async () => result.current.open(1));
    await act(async () => result.current.remove(1));
    expect(calls).toContain("DELETE /api/chats/1");
    expect(result.current.chatId).toBeNull();
    expect(result.current.chats).toEqual([]);
  });
});
