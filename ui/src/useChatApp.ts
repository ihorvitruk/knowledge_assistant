// All the state of the screen in one hook: the chat list, the open chat, the question in flight, the models.
// assistant-ui only draws it (App.tsx gives these values to its external-store runtime).
import { useCallback, useEffect, useRef, useState } from "react";
import * as api from "./api";
import type { Chat, ChatSummary, Models, ServerMessage } from "./api";
import type { Turn } from "./thread";

export type ChatApp = ReturnType<typeof useChatApp>;

export function useChatApp() {
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [chatId, setChatId] = useState<number | null>(null); // null = a new chat, not saved yet
  const [saved, setSaved] = useState<ServerMessage[]>([]);
  const [turn, setTurn] = useState<Turn | null>(null);
  const [models, setModels] = useState<Models | null>(null);
  const [model, setModel] = useState<string | null>(null); // null = the server's default
  const [loadError, setLoadError] = useState<string | null>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const running = turn?.state === "waiting";
  const controller = useRef<AbortController | null>(null);

  const refreshChats = useCallback(async () => {
    try {
      setChats(await api.listChats());
      setLoadError(null);
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : String(error));
    }
  }, []);

  useEffect(() => {
    void refreshChats();
    api.listModels().then(setModels, () => setModels(null)); // the picker is optional: no list, the server's default
  }, [refreshChats]);

  const open = useCallback(async (id: number | null) => {
    // Leaving a chat while a question runs stops it. `send` sees that it was replaced and shows nothing for it.
    const leaving = controller.current;
    controller.current = null;
    leaving?.abort();
    setTurn(null);
    setChatId(id);
    if (id === null) return setSaved([]);
    try {
      const chat: Chat = await api.getChat(id);
      setSaved(chat.messages);
    } catch (error) {
      setSaved([]);
      setTurn({ state: "failed", question: "", error: error instanceof Error ? error.message : String(error), busy: false });
    }
  }, []);

  const send = useCallback(
    async (question: string) => {
      if (running) return;
      const abort = new AbortController();
      controller.current = abort;
      setTurn({ state: "waiting", question });
      setStartedAt(Date.now());
      try {
        const reply = await api.ask(question, chatId, model, abort.signal);
        if (controller.current !== abort) return;
        setSaved((before) => [...before, reply.question, reply.answer]);
        setChatId(reply.chat_id);
        setTurn(null);
        void refreshChats();
      } catch (error) {
        if (controller.current !== abort) return; // the person went to another chat: this question is not on screen any more
        if (api.isAbort(error)) setTurn({ state: "stopped", question });
        else {
          const busy = error instanceof api.ApiError && error.kind === "busy";
          setTurn({ state: "failed", question, error: error instanceof Error ? error.message : String(error), busy });
        }
      }
    },
    [chatId, model, running, refreshChats],
  );

  const stop = useCallback(() => controller.current?.abort(), []);

  const remove = useCallback(
    async (id: number) => {
      await api.deleteChat(id);
      if (id === chatId) await open(null);
      await refreshChats();
    },
    [chatId, open, refreshChats],
  );

  return { chats, chatId, saved, turn, running, startedAt, models, model, setModel, loadError, open, send, stop, remove };
}
