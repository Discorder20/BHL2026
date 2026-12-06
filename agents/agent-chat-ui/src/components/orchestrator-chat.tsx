"use client";

import { ensureToolCallsHaveResponses } from "@/lib/ensure-tool-responses";
import { useStreamContext } from "@/providers/Stream";
import type { Message } from "@langchain/langgraph-sdk";
import { LoaderCircle, MessageSquare, Plus, Send, Square } from "lucide-react";
import { useQueryState } from "nuqs";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { v4 as uuidv4 } from "uuid";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

type AgentToolCall = {
  id?: string;
  name: string;
  args: unknown;
};

type AgentActivity = AgentToolCall & {
  complete: boolean;
};

const toolLabels: Record<string, string> = {
  task: "Przekazanie kroku subagentowi",
  update_ui_preferences: "Aktualizacja preferencji ekranu",
  publish_ui_screen: "Publikowanie widoku UI",
  save_ui_preset: "Zapisywanie presetu ekranu",
  apply_ui_preset: "Przywracanie presetu ekranu",
  remember_user_rule: "Zapisywanie preferencji użytkownika",
  search_crisis_docs: "Wyszukiwanie w dokumentach kryzysowych",
  list_crisis_docs: "Przeglądanie dokumentów kryzysowych",
  get_radio_alerts: "Sprawdzanie alertów radiowych",
  get_radio_summaries: "Sprawdzanie podsumowań radia",
  search_radio_transcript: "Wyszukiwanie w transkrypcji radia",
  get_latest_radio_transcript: "Pobieranie najnowszej transkrypcji",
  internet_search: "Wyszukiwanie aktualnych źródeł",
};

const subagentLabels: Record<string, string> = {
  "crisis-agent": "Crisis Agent",
  "ui-agent": "UI Agent",
  "radio-analyst": "Analityk radiowy",
  procedure_rag_expert: "Ekspert dokumentów kryzysowych",
  radio_intel: "Analityk informacji radiowych",
  reviewer: "Weryfikator źródeł i odpowiedzi",
  researcher: "Badacz aktualnych źródeł",
};

function messageText(content: Message["content"]): string {
  if (typeof content === "string") return content;
  return content
    .map((block) => {
      if ("text" in block && typeof block.text === "string") return block.text;
      return "";
    })
    .filter(Boolean)
    .join("\n");
}

function toolCalls(message: Message): AgentToolCall[] {
  if (message.type !== "ai" || !("tool_calls" in message)) return [];
  return (message.tool_calls ?? []).map((call) => ({
    id: call.id,
    name: call.name,
    args: call.args,
  }));
}

function toolLabel(name: string): string {
  return toolLabels[name] ?? name.replace(/_/g, " ");
}

function subagentLabel(name: string | undefined): string {
  if (!name) return "Subagent";
  return subagentLabels[name] ?? name.replace(/_/g, " ");
}

function getAgentActivity(messages: Message[]): AgentActivity[] {
  const completedCalls = new Set<string>();
  for (const message of messages) {
    if (
      message.type === "tool" &&
      "tool_call_id" in message &&
      typeof message.tool_call_id === "string"
    ) {
      completedCalls.add(message.tool_call_id);
    }
  }

  return messages.flatMap(toolCalls).map((call) => ({
    ...call,
    complete: call.id ? completedCalls.has(call.id) : false,
  }));
}

function toolArgsSummary(args: unknown): string {
  if (!args || typeof args !== "object") return "";
  if ("subagent_type" in args && typeof args.subagent_type === "string") {
    const description =
      "description" in args && typeof args.description === "string"
        ? args.description
        : "";
    return [subagentLabel(args.subagent_type), description]
      .filter(Boolean)
      .join(" — ");
  }
  const serialized = JSON.stringify(args);
  return serialized.length > 180
    ? `${serialized.slice(0, 177)}...`
    : serialized;
}

export function OrchestratorChat({
  suggestedPrompt,
  onSuggestedPromptHandled,
  onLoadingChange,
}: {
  suggestedPrompt: string | null;
  onSuggestedPromptHandled: () => void;
  onLoadingChange?: (isLoading: boolean) => void;
}) {
  const stream = useStreamContext();
  const [threadId, setThreadId] = useQueryState("threadId");
  const [draft, setDraft] = useState("");
  const messagesRef = useRef<HTMLDivElement>(null);
  const errorMessage =
    stream.error == null
      ? ""
      : stream.error instanceof Error
        ? stream.error.message
        : String(stream.error);
  const activity = getAgentActivity(stream.messages).slice(-4);
  const activeActivity = [...activity].reverse().find((item) => !item.complete);
  const activeSubagents = stream.activeSubagents;
  const currentSubagent = activeSubagents[activeSubagents.length - 1];
  const statusClass = errorMessage
    ? "is-error"
    : stream.isLoading
      ? "is-working"
      : "";

  const submitMessage = useCallback(
    (text: string): boolean => {
      const normalized = text.trim();
      if (!normalized || stream.isLoading) return false;

      const humanMessage: Message = {
        id: uuidv4(),
        type: "human",
        content: normalized,
      };
      const messages = ensureToolCallsHaveResponses(stream.messages);
      stream.submit(
        { messages: [...messages, humanMessage] },
        {
          streamMode: ["values"],
          streamSubgraphs: true,
          streamResumable: true,
          checkpoint: null,
          optimisticValues: (previous) => ({
            ...previous,
            messages: [...(previous.messages ?? []), ...messages, humanMessage],
          }),
        },
      );
      return true;
    },
    [stream],
  );

  useEffect(() => {
    if (!suggestedPrompt || stream.isLoading) return;
    if (submitMessage(suggestedPrompt)) onSuggestedPromptHandled();
  }, [
    onSuggestedPromptHandled,
    stream.isLoading,
    submitMessage,
    suggestedPrompt,
  ]);

  useEffect(() => {
    const pane = messagesRef.current;
    if (pane) pane.scrollTo({ top: pane.scrollHeight, behavior: "smooth" });
  }, [stream.messages, stream.isLoading]);

  useEffect(() => {
    onLoadingChange?.(stream.isLoading);
  }, [onLoadingChange, stream.isLoading]);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitMessage(draft)) setDraft("");
  };

  return (
    <div className="radio-assistant-chat">
      <div className="radio-chat-toolbar">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-100">
          <MessageSquare
            className="size-4 text-emerald-300"
            aria-hidden="true"
          />
          Rozmowa
        </div>
        <Button
          variant="ghost"
          size="sm"
          className="radio-new-thread"
          onClick={() => setThreadId(null)}
        >
          <Plus
            className="size-4"
            aria-hidden="true"
          />
          Nowy czat
        </Button>
      </div>

      <div
        className={`crisis-agent-status ${statusClass}`}
        aria-live="polite"
      >
        <span
          className="crisis-agent-status-indicator"
          aria-hidden="true"
        />
        <div>
          <strong>
            {errorMessage
              ? "Brak połączenia z orkiestratorem"
              : stream.isLoading
                ? "Orkiestrator pracuje"
                : "Orkiestrator gotowy"}
          </strong>
          <p>
            {errorMessage
              ? "Sprawdź, czy backend orkiestratora jest uruchomiony."
              : stream.isLoading
                ? currentSubagent
                  ? `Kieruje do: ${subagentLabel(currentSubagent.toolCall.args.subagent_type)}`
                  : activeActivity
                    ? toolLabel(activeActivity.name)
                    : "Analizuje zgłoszenie i sprawdza dostępne źródła."
                : "Oczekuje na pytanie. Wybierze właściwego agenta."}
          </p>
        </div>
      </div>

      {activity.length > 0 && (
        <ol
          className="crisis-agent-activity"
          aria-label="Ostatnie działania Crisis Agenta"
        >
          {activity.map((item, index) => {
            const argumentSummary = toolArgsSummary(item.args);
            return (
              <li
                className={`crisis-agent-activity-item ${item.complete ? "is-complete" : ""}`}
                key={item.id ?? `${item.name}-${index}`}
              >
                <span
                  className="crisis-agent-activity-indicator"
                  aria-hidden="true"
                />
                <div>
                  <strong>{toolLabel(item.name)}</strong>
                  {argumentSummary && <p>{argumentSummary}</p>}
                </div>
                <span className="crisis-agent-activity-state">
                  {item.complete
                    ? "Gotowe"
                    : stream.isLoading
                      ? "W toku"
                      : "Oczekuje"}
                </span>
              </li>
            );
          })}
        </ol>
      )}

      {activeSubagents.length > 0 && (
        <div className="crisis-agent-subagent-list">
          <p className="crisis-agent-subagent-heading">Agenci w pracy</p>
          <ol className="crisis-agent-activity">
            {activeSubagents.map((subagent) => (
              <li
                className="crisis-agent-activity-item"
                key={subagent.id}
              >
                <span
                  className="crisis-agent-activity-indicator is-running"
                  aria-hidden="true"
                />
                <div>
                  <strong>
                    {subagentLabel(subagent.toolCall.args.subagent_type)}
                  </strong>
                  {subagent.toolCall.args.description && (
                    <p>{subagent.toolCall.args.description}</p>
                  )}
                </div>
                <span className="crisis-agent-activity-state">Pracuje</span>
              </li>
            ))}
          </ol>
        </div>
      )}

      <div
        className="radio-chat-messages"
        ref={messagesRef}
        aria-live="polite"
      >
        {stream.messages.length === 0 && !stream.isLoading ? (
          <div className="radio-chat-welcome">
            <div className="radio-chat-welcome-icon">
              <MessageSquare
                className="size-5"
                aria-hidden="true"
              />
            </div>
            <h3>Zapytaj orkiestratora</h3>
            <p>
              Orkiestrator skieruje pytanie do Crisis Agenta albo UI Agenta i
              pokaże, nad czym pracują.
            </p>
            <span className="radio-chat-example">
              „Sprawdź, czy w aktualnych alertach jest coś o utrudnieniach”
            </span>
          </div>
        ) : (
          stream.messages.map((message, index) => {
            const text = messageText(message.content);
            const calls = toolCalls(message);
            return (
              <article
                className={`radio-chat-message ${message.type === "human" ? "from-user" : message.type === "tool" ? "from-tool" : "from-agent"}`}
                key={message.id ?? `${message.type}-${index}`}
              >
                <span className="radio-message-role">
                  {message.type === "human"
                    ? "Ty"
                    : message.type === "tool"
                      ? toolLabel(String(message.name || "Narzędzie"))
                      : "Orkiestrator"}
                </span>
                {text && <p>{text}</p>}
                {calls.length > 0 && (
                  <p className="crisis-agent-message-activity">
                    {calls.map((call) => toolLabel(call.name)).join(" · ")}
                  </p>
                )}
              </article>
            );
          })
        )}
        {stream.isLoading && (
          <div
            className="radio-chat-thinking"
            aria-live="polite"
          >
            <LoaderCircle
              className="size-4 animate-spin"
              aria-hidden="true"
            />
            Orkiestrator analizuje…
          </div>
        )}
      </div>

      {errorMessage && (
        <p
          className="radio-chat-error"
          role="alert"
        >
          Błąd połączenia z orkiestratorem: {errorMessage}
        </p>
      )}

      <form
        className="radio-chat-form"
        onSubmit={handleSubmit}
      >
        <Textarea
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (
              event.key === "Enter" &&
              !event.shiftKey &&
              !event.nativeEvent.isComposing
            ) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }}
          placeholder="Zadaj pytanie lub poproś o zmianę widoku…"
          aria-label="Wiadomość do orkiestratora"
          rows={2}
        />
        {stream.isLoading ? (
          <Button
            type="button"
            variant="secondary"
            size="icon"
            aria-label="Zatrzymaj agenta"
            onClick={() => stream.stop()}
          >
            <Square
              className="size-4"
              aria-hidden="true"
            />
          </Button>
        ) : (
          <Button
            type="submit"
            size="icon"
            aria-label="Wyślij wiadomość"
            disabled={!draft.trim()}
          >
            <Send
              className="size-4"
              aria-hidden="true"
            />
          </Button>
        )}
      </form>
      <p className="radio-chat-footnote">
        Podaj źródło lub szczegóły, jeśli je znasz · Enter wysyła · Shift+Enter
        dodaje nową linię
        {threadId ? ` · wątek ${threadId.slice(0, 8)}` : ""}
      </p>
    </div>
  );
}
