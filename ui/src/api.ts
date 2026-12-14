// The calls to our own API (`knowledge_assistant serve`, step 17). The UI talks to nothing else.

export type AnswerInfo = {
  model: string;
  keywords: string;
  cited: number[];
  sources: Record<string, unknown>[];
  details: Record<string, unknown>;
  trace_id?: string | null;
  trace_url?: string | null;
};

export type ServerMessage = {
  id: number;
  position: number;
  role: "question" | "answer";
  content: string;
  created_at: string;
  answer: AnswerInfo | null;
};

export type ChatSummary = { id: number; title: string; created_at: string; updated_at: string; messages: number };
export type Chat = { id: number; title: string; messages: ServerMessage[] };
export type ChatReply = { chat_id: number; title: string; question: ServerMessage; answer: ServerMessage };
export type Models = { default: string; models: string[] };

/** What went wrong, in words for the person: `kind` tells the screen how to show it. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly kind: "busy" | "unreachable" | "failed",
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let reply: Response;
  try {
    reply = await fetch(path, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error; // Stop: not an error to show
    throw new ApiError("The server does not answer. Is `knowledge_assistant serve` running?", "unreachable");
  }
  if (!reply.ok) throw new ApiError(await errorText(reply), reply.status === 429 ? "busy" : "failed");
  return reply.status === 204 ? (undefined as T) : ((await reply.json()) as T);
}

/** The API's own words (`detail`) when it gave some, else the status. */
export async function errorText(reply: Response): Promise<string> {
  try {
    const body = await reply.json();
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail) && body.detail[0]?.msg) return String(body.detail[0].msg);
  } catch {
    // not JSON: fall through
  }
  return `The server answered ${reply.status} ${reply.statusText}`.trim();
}

export const listChats = () => request<ChatSummary[]>("/api/chats");
export const getChat = (id: number) => request<Chat>(`/api/chats/${id}`);
export const deleteChat = (id: number) => request<void>(`/api/chats/${id}`, { method: "DELETE" });
export const listModels = () => request<Models>("/api/models");

/** One question. `signal` is the Stop button: aborting it makes the server stop the model too. */
export const ask = (question: string, chatId: number | null, model: string | null, signal: AbortSignal) =>
  request<ChatReply>("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, chat_id: chatId, model }),
    signal,
  });

export const isAbort = (error: unknown) => error instanceof DOMException && error.name === "AbortError";
