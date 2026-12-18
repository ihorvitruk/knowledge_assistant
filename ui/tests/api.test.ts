import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, ask, deleteChat, errorText, isAbort, listChats } from "../src/api";

function reply(status: number, body?: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), { status, statusText: status === 429 ? "Too Many Requests" : "" });
}
afterEach(() => vi.unstubAllGlobals());

describe("errorText", () => {
  it("uses the API's own words", async () => {
    expect(await errorText(reply(502, { detail: "Ollama is down" }))).toBe("Ollama is down");
  });
  it("uses the first message of a validation error", async () => {
    expect(await errorText(reply(422, { detail: [{ msg: "the question is empty" }] }))).toBe("the question is empty");
  });
  it("falls back to the status when there is no JSON", async () => {
    expect(await errorText(reply(500))).toBe("The server answered 500");
  });
});

describe("requests", () => {
  it("sends the question with the chat, the provider, the model and the abort signal", async () => {
    const fetcher = vi.fn().mockResolvedValue(reply(200, { chat_id: 3 }));
    vi.stubGlobal("fetch", fetcher);
    const controller = new AbortController();
    await ask("Why?", 3, { provider: "gemini", model: "m" }, controller.signal);
    const [path, init] = fetcher.mock.calls[0]!;
    expect(path).toBe("/api/chat");
    expect(JSON.parse(init.body)).toEqual({ question: "Why?", chat_id: 3, provider: "gemini", model: "m" });
    expect(init.signal).toBe(controller.signal);
  });

  it("calls 429 'busy' and other failures 'failed'", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(reply(429, { detail: "busy" })).mockResolvedValueOnce(reply(502, { detail: "down" })));
    await expect(listChats()).rejects.toMatchObject({ kind: "busy", message: "busy" });
    await expect(listChats()).rejects.toMatchObject({ kind: "failed", message: "down" });
  });

  it("says the server is unreachable when the network fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const error = await listChats().catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ kind: "unreachable" });
    expect(error.message).toContain("serve");
  });

  it("lets an abort through unchanged: Stop is not an error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new DOMException("aborted", "AbortError")));
    expect(isAbort(await listChats().catch((e) => e))).toBe(true);
  });

  it("accepts the empty reply of a delete", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(204)));
    await expect(deleteChat(1)).resolves.toBeUndefined();
  });
});
