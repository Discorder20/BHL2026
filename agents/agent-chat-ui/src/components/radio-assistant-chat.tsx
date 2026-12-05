"use client";

import { ensureToolCallsHaveResponses } from "@/lib/ensure-tool-responses";
import { useStreamContext } from "@/providers/Stream";
import type { Message } from "@langchain/langgraph-sdk";
import { LoaderCircle, MessageSquare, Plus, Send, Square } from "lucide-react";
import { useQueryState } from "nuqs";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { v4 as uuidv4 } from "uuid";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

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

function toolCalls(message: Message): { name: string; args: unknown }[] {
  if (message.type !== "ai" || !("tool_calls" in message)) return [];
  return (message.tool_calls ?? []).map((call) => ({
    name: call.name,
    args: call.args,
  }));
}

export function RadioAssistantChat({
  suggestedPrompt,
  onSuggestedPromptHandled,
}: {
  suggestedPrompt: string | null;
  onSuggestedPromptHandled: () => void;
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

  useEffect(() => {
    if (!suggestedPrompt) return;
    setDraft(suggestedPrompt);
    onSuggestedPromptHandled();
  }, [suggestedPrompt, onSuggestedPromptHandled]);

  useEffect(() => {
    const pane = messagesRef.current;
    if (pane) pane.scrollTo({ top: pane.scrollHeight, behavior: "smooth" });
  }, [stream.messages, stream.isLoading]);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const text = draft.trim();
    if (!text || stream.isLoading) return;

    const humanMessage: Message = {
      id: uuidv4(),
      type: "human",
      content: text,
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
    setDraft("");
  };

  return (
    <div className="radio-assistant-chat">
      <div className="radio-chat-toolbar">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-100">
          <MessageSquare
            className="size-4 text-emerald-300"
            aria-hidden="true"
          />
          Asystent Radia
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
            <h3>Zapytaj o to, co słychać na antenie</h3>
            <p>
              Możesz pytać o zdarzenia i transkrypcję albo poprosić asystenta o
              zmianę widoku po lewej.
            </p>
            <span className="radio-chat-example">
              „Pokaż tylko informacje drogowe i ukryj transkrypcję”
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
                      ? String(message.name || "Narzędzie")
                      : "Asystent"}
                </span>
                {text && <p>{text}</p>}
                {calls.length > 0 && (
                  <details className="radio-tool-details">
                    <summary>
                      Agent wykonuje {calls.length}{" "}
                      {calls.length === 1 ? "działanie" : "działania"}
                    </summary>
                    {calls.map((call, callIndex) => (
                      <div
                        className="radio-tool-call"
                        key={`${call.name}-${callIndex}`}
                      >
                        <strong>{call.name}</strong>
                        <code>{JSON.stringify(call.args)}</code>
                      </div>
                    ))}
                  </details>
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
            Agent analizuje…
          </div>
        )}
      </div>

      {errorMessage && (
        <p
          className="radio-chat-error"
          role="alert"
        >
          Błąd połączenia z agentem: {errorMessage}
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
          placeholder="Napisz wiadomość lub poproś o zmianę widoku…"
          aria-label="Wiadomość do Asystenta Radia"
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
        Enter wysyła · Shift+Enter dodaje nową linię
        {threadId ? ` · wątek ${threadId.slice(0, 8)}` : ""}
      </p>
    </div>
  );
}
