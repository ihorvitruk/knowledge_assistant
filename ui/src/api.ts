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

/** Ihor's rating of an answer (step 20). `sent_to_trace`: the score reached the answer's trace in Langfuse. */
export type Rating = {
  value: "up" | "down";
  comment: string;
  created_at: string;
  updated_at: string;
  sent_to_trace: boolean;
};

export type ServerMessage = {
  id: number;
  position: number;
  role: "question" | "answer";
  content: string;
  created_at: string;
  answer: AnswerInfo | null;
  rating?: Rating | null;
};

export type ChatSummary = { id: number; title: string; created_at: string; updated_at: string; messages: number };
export type Chat = { id: number; title: string; messages: ServerMessage[] };
export type ChatReply = { chat_id: number; title: string; question: ServerMessage; answer: ServerMessage };
/** One provider as the picker shows it (story 9.3): `blocked` are listed models that cannot be chosen (no free quota), with why; `online` means the question and the passages go to it; `hint` says what to do when it is not `available`. */
export type ProviderInfo = { name: string; label: string; online: boolean; available: boolean; models: string[]; hint: string; blocked?: Record<string, string> };
export type Models = { default_provider: string; default_model: string; providers: ProviderInfo[] };
/** A model is named by its provider and its own name. */
export type Choice = { provider: string; model: string };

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

export const rateAnswer = (messageId: number, value: Rating["value"], comment: string) =>
  request<Rating>(`/api/messages/${messageId}/rating`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ value, comment }),
  });
export const removeRating = (messageId: number) => request<void>(`/api/messages/${messageId}/rating`, { method: "DELETE" });

/** The rating guide (story 5.3) as Markdown text. */
export async function ratingGuide(): Promise<string> {
  let reply: Response;
  try {
    reply = await fetch("/api/rating-guide");
  } catch {
    throw new ApiError("The server does not answer. Is `knowledge_assistant serve` running?", "unreachable");
  }
  if (!reply.ok) throw new ApiError(await errorText(reply), "failed");
  return reply.text();
}

/** One question. `signal` is the Stop button: aborting it makes the server stop the model too. */
export const ask = (question: string, chatId: number | null, choice: Choice | null, signal: AbortSignal) =>
  request<ChatReply>("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, chat_id: chatId, provider: choice?.provider ?? null, model: choice?.model ?? null }),
    signal,
  });

export const isAbort = (error: unknown) => error instanceof DOMException && error.name === "AbortError";
