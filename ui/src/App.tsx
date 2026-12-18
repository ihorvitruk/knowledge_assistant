import {
  AssistantRuntimeProvider,
  AuiIf,
  ComposerPrimitive,
  MessagePrimitive,
  ThreadListItemPrimitive,
  ThreadListPrimitive,
  ThreadPrimitive,
  useAuiState,
  useExternalStoreRuntime,
  type ThreadMessageLike,
} from "@assistant-ui/react";
import { createContext, useContext, useEffect, useState } from "react";
import type { AnswerInfo, Rating } from "./api";
import { AnswerWithSources } from "./AnswerFooter";
import { AnswerText } from "./AnswerText";
import { ModelPicker } from "./ModelPicker";
import { formatSeconds, toThreadMessages } from "./thread";
import { useTheme } from "./theme";
import { useChatApp, type ChatApp } from "./useChatApp";

const AppContext = createContext<ChatApp | null>(null);
const useApp = () => useContext(AppContext)!;

export function App() {
  const app = useChatApp();
  const runtime = useExternalStoreRuntime<ThreadMessageLike>({
    messages: toThreadMessages(app.saved, app.turn),
    convertMessage: (message) => message,
    isRunning: app.running,
    // The composer hands over the question; the answer comes back through `app.saved` when the server has it.
    onNew: async (message) => {
      const text = message.content.map((part) => (part.type === "text" ? part.text : "")).join("").trim();
      if (text) await app.send(text);
    },
    onCancel: async () => app.stop(),
    adapters: {
      threadList: {
        threadId: app.chatId === null ? undefined : String(app.chatId),
        threads: app.chats.map((chat) => ({ status: "regular" as const, id: String(chat.id), title: chat.title })),
        onSwitchToNewThread: () => app.open(null),
        onSwitchToThread: (id) => app.open(Number(id)),
        onDelete: async (id) => {
          if (window.confirm("Delete this chat and all its answers? This cannot be undone.")) await app.remove(Number(id));
        },
      },
    },
  });

  return (
    <AppContext.Provider value={app}>
      <AssistantRuntimeProvider runtime={runtime}>
        <div className="layout">
          <Sidebar />
          <main className="main">
            <Header />
            <Chat />
          </main>
        </div>
      </AssistantRuntimeProvider>
    </AppContext.Provider>
  );
}

function Sidebar() {
  const { loadError } = useApp();
  return (
    <ThreadListPrimitive.Root className="sidebar" aria-label="Chats">
      <ThreadListPrimitive.New className="new-chat">+ New chat</ThreadListPrimitive.New>
      {loadError && <p className="side-error">{loadError}</p>}
      <div className="chat-list">
        <ThreadListPrimitive.Items>{() => <ChatItem />}</ThreadListPrimitive.Items>
      </div>
    </ThreadListPrimitive.Root>
  );
}

function ChatItem() {
  return (
    <ThreadListItemPrimitive.Root className="chat-item">
      <ThreadListItemPrimitive.Trigger className="chat-title">
        <ThreadListItemPrimitive.Title fallback="New chat" />
      </ThreadListItemPrimitive.Trigger>
      <ThreadListItemPrimitive.Delete className="chat-delete" aria-label="Delete chat" title="Delete chat">
        ×
      </ThreadListItemPrimitive.Delete>
    </ThreadListItemPrimitive.Root>
  );
}

function Header() {
  const { models, choice, setChoice, running } = useApp();
  const { theme, toggle } = useTheme();
  return (
    <header className="header">
        <h1>Knowledge Assistant</h1>
        <button className="theme-toggle" onClick={toggle} aria-label="Switch theme" title={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}>
          {theme === "dark" ? "☀ Light" : "☾ Dark"}
        </button>
        {models && <ModelPicker models={models} choice={choice} disabled={running} onChoose={setChoice} />}
    </header>
  );
}

function Chat() {
  const { models } = useApp();
  const nothing = models !== null && !models.providers.some((p) => p.available);
  return (
    <ThreadPrimitive.Root className="thread">
      <ThreadPrimitive.Viewport className="viewport">
        <ThreadPrimitive.Empty>
          {nothing ? (
            <div className="empty">
              <h2>No model can answer right now</h2>
              <p>Your earlier chats are still here to read and rate. Open the model list (top right) to see why each provider is not available.</p>
            </div>
          ) : (
            <div className="empty">
              <h2>Ask your books and Wikipedia</h2>
              <p>Answers come from your library and offline Wikipedia, with the sources they used. They take one to two minutes.</p>
            </div>
          )}
        </ThreadPrimitive.Empty>
        <ThreadPrimitive.Messages>
          {() => (
            <>
              <AuiIf condition={(s) => s.message.role === "user"}>
                <QuestionMessage />
              </AuiIf>
              <AuiIf condition={(s) => s.message.role === "assistant"}>
                <AnswerMessage />
              </AuiIf>
            </>
          )}
        </ThreadPrimitive.Messages>
      </ThreadPrimitive.Viewport>
      <Composer />
    </ThreadPrimitive.Root>
  );
}

function QuestionMessage() {
  return (
    <MessagePrimitive.Root className="message question">
      <div className="bubble">
        <MessagePrimitive.Parts />
      </div>
    </MessagePrimitive.Root>
  );
}

function AnswerMessage() {
  const status = useAuiState((s) => s.message.status);
  const custom = useAuiState((s) => s.message.metadata.custom) as { answer?: AnswerInfo | null; messageId?: number; rating?: Rating | null } | undefined;
  return (
    <MessagePrimitive.Root className="message answer">
      {status?.type === "running" && <Working />}
      {status?.type === "incomplete" && <TurnProblem />}
      <AnswerWithSources answer={custom?.answer} messageId={custom?.messageId} rating={custom?.rating ?? null}>
        <MessagePrimitive.Parts components={{ Text: AnswerText }} />
      </AnswerWithSources>
    </MessagePrimitive.Root>
  );
}

function Working() {
  const { startedAt } = useApp();
  const seconds = useSeconds(startedAt);
  return (
    <div className="working" role="status">
      <span className="spinner" aria-hidden="true" />
      <span>
        Searching the library and writing the answer… {formatSeconds(seconds)}
        {seconds >= 20 && <small>This is normal: an answer takes 60 to 120 seconds. Press Stop to cancel.</small>}
      </span>
    </div>
  );
}

function TurnProblem() {
  const { turn } = useApp();
  if (!turn || turn.state === "waiting") return null;
  if (turn.state === "stopped") return <div className="notice">Stopped. Nothing was saved. Ask again when you like.</div>;
  return (
    <div className={`notice ${turn.busy ? "busy" : "error"}`} role="alert">
      {turn.busy ? "Another question is still being answered. Wait for it, or stop it, then ask again." : turn.error}
    </div>
  );
}

function Composer() {
  const { canAsk, models } = useApp();
  const none = models !== null && !models.providers.some((p) => p.available);
  const placeholder = canAsk ? "Ask a question…" : none ? "No model can answer: open the model list to see why" : "Choose an available model above to ask";
  return (
    <ComposerPrimitive.Root className="composer">
      <ComposerPrimitive.Input className="composer-input" rows={1} placeholder={placeholder} aria-label="Question" disabled={!canAsk} />
      <AuiIf condition={(s) => s.thread.isRunning}>
        <ComposerPrimitive.Cancel className="stop">Stop</ComposerPrimitive.Cancel>
      </AuiIf>
      <AuiIf condition={(s) => !s.thread.isRunning}>
        <ComposerPrimitive.Send className="send" disabled={!canAsk}>Send</ComposerPrimitive.Send>
      </AuiIf>
    </ComposerPrimitive.Root>
  );
}

/** Whole seconds since `since`, updated every second while it is set. */
function useSeconds(since: number | null): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return since === null ? 0 : Math.max(0, Math.floor((now - since) / 1000));
}
