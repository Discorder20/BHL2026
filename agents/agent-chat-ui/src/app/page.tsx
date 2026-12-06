"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  FileText,
  Loader2,
  MessageSquare,
  Radio,
  RefreshCw,
  X,
} from "lucide-react";
import { OrchestratorChat } from "@/components/orchestrator-chat";
import {
  type TranscriptSegment,
  type UIBlock,
} from "@/components/radio-dashboard";
import { StreamProvider } from "@/providers/Stream";
import { ThreadProvider } from "@/providers/Thread";
import { getRadioGraphPhase, type RadioGraphPhase } from "@/lib/radio-graph";
import {
  formatUiChangePrompt,
  UI_CHANGE_PROMPT_PARAM,
} from "@/lib/ui-change-prompt";

const radioStages: { id: RadioGraphPhase; label: string }[] = [
  { id: "capture", label: "Odbiór" },
  { id: "transcribe", label: "Transkrypcja" },
  { id: "analyze", label: "Analiza i zapis" },
  { id: "publish", label: "Widok i komunikaty" },
];

const uiBlockLabels: Record<UIBlock["kind"], string> = {
  hero_alert: "Alert",
  summary_brief: "Podsumowanie",
  highlight_cards: "Najważniejsze informacje",
  live_transcript: "Transkrypcja na żywo",
  suggested_actions: "Proponowane działania",
  quiet_state: "Spokojny nasłuch",
};

type LiveFeed = {
  source?: string;
  last_summary?: string | null;
  segments?: TranscriptSegment[];
  ui_screen?: {
    headline: string;
    rationale?: string;
    blocks: UIBlock[];
  } | null;
  listener?: {
    active: boolean;
    source?: string;
    microphone?: boolean;
    error?: string | null;
  };
  progress?: {
    active: boolean;
    stage: string;
    node?: string | null;
    complete?: boolean;
  };
};

export default function HomePage() {
  const [feed, setFeed] = useState<LiveFeed | null>(null);
  const [feedError, setFeedError] = useState<string | null>(null);
  const [isUpdatingScreen, setIsUpdatingScreen] = useState(false);
  const [orchestratorPrompt, setOrchestratorPrompt] = useState<string | null>(
    null,
  );
  const [projectMenuOpen, setProjectMenuOpen] = useState(false);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;

    const refresh = async () => {
      try {
        const response = await fetch("/api/radio/data", { cache: "no-store" });
        const result = (await response.json()) as LiveFeed & {
          error?: string;
          detail?: string;
        };
        if (!response.ok) {
          throw new Error(
            result.detail ?? result.error ?? `HTTP ${response.status}`,
          );
        }
        if (active) {
          setFeed(result);
          setFeedError(null);
        }
      } catch (error) {
        if (active) {
          setFeedError(
            error instanceof Error ? error.message : "Nieznany błąd radia.",
          );
        }
      } finally {
        if (active) timer = setTimeout(refresh, 3000);
      }
    };

    void refresh();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, []);

  const updateScreen = (
    instruction = "Przygotuj aktualny ekran na podstawie dostępnych danych z radia.",
  ) => {
    setIsUpdatingScreen(true);
    setOrchestratorPrompt(formatUiChangePrompt(instruction));
  };

  useEffect(() => {
    const url = new URL(window.location.href);
    const instruction = url.searchParams.get(UI_CHANGE_PROMPT_PARAM);
    if (!instruction) return;

    url.searchParams.delete(UI_CHANGE_PROMPT_PARAM);
    window.history.replaceState(
      window.history.state,
      "",
      `${url.pathname}${url.search}${url.hash}`,
    );
    setIsUpdatingScreen(true);
    setOrchestratorPrompt(formatUiChangePrompt(instruction));
  }, []);

  const listenerActive = feed?.listener?.active ?? false;
  const agentActive = feed?.progress?.active ?? false;
  const uiScreen = feed?.ui_screen;
  const activePhase = getRadioGraphPhase(
    agentActive
      ? (feed?.progress?.node ?? null)
      : listenerActive
        ? "capture"
        : null,
  );
  const activePhaseIndex = activePhase
    ? radioStages.findIndex((stage) => stage.id === activePhase)
    : -1;
  const allStagesComplete =
    !listenerActive && (feed?.progress?.complete ?? false);
  const liveStatus = feedError
    ? "Brak połączenia"
    : !feed
      ? "Łączenie z radiem"
      : listenerActive
        ? "Nasłuch na żywo"
        : agentActive
          ? feed.progress?.stage || "Agent pracuje"
          : "Oczekiwanie na nasłuch";
  const liveStatusClass = feedError
    ? "is-error"
    : listenerActive
      ? "is-active"
      : agentActive
        ? "is-working"
        : "";
  const liveSummary = feedError
    ? `Nie można pobrać podsumowania: ${feedError}`
    : !feed
      ? "Pobieram aktualny stan nasłuchu."
      : feed.last_summary ||
        (listenerActive
          ? "Czekam na podsumowanie z bieżącej analizy."
          : "Brak zapisanego podsumowania.");
  const sourceLabel = feed?.listener?.microphone
    ? "Mikrofon"
    : feed?.listener?.source || feed?.source;

  return (
    <div className="agent-page agent-home-page">
      <header className="agent-header">
        <div className="agent-brand">
          <span
            className="agent-brand-mark"
            aria-hidden="true"
          >
            <Radio className="size-4" />
          </span>
          <span className="agent-brand-name">Radio Radar</span>
        </div>
        <nav
          className="agent-home-nav"
          aria-label="Widoki"
        >
          <Link
            href="/radio-agent"
            className="agent-home-listen"
          >
            <Radio
              className="size-3.5"
              aria-hidden="true"
            />
            Nasłuchuj
          </Link>
        </nav>
      </header>

      <main className="agent-home-content">
        <h1 className="sr-only">Radio Radar</h1>
        <div className="agent-home-workspace">
          <div className="agent-home-ui-column">
            <section
              className="agent-home-ui-screen"
              aria-label="Widok UI Agenta"
            >
              <div className="agent-home-ui-heading">
                <div>
                  <p className="agent-home-eyebrow">UI Agent</p>
                  <h2>{uiScreen?.headline ?? "Dynamiczny ekran"}</h2>
                  {uiScreen?.rationale && (
                    <p className="agent-home-ui-rationale">
                      {uiScreen.rationale}
                    </p>
                  )}
                </div>
                <button
                  type="button"
                  className="agent-home-curate"
                  onClick={() => void updateScreen()}
                  disabled={isUpdatingScreen}
                >
                  {isUpdatingScreen ? (
                    <Loader2
                      className="size-3.5 animate-spin"
                      aria-hidden="true"
                    />
                  ) : (
                    <RefreshCw
                      className="size-3.5"
                      aria-hidden="true"
                    />
                  )}
                  {uiScreen ? "Odśwież" : "Utwórz"}
                </button>
              </div>

              {uiScreen?.blocks.length ? (
                <ul className="agent-home-ui-list">
                  {uiScreen.blocks.map((block, index) => (
                    <li
                      className="agent-home-ui-item"
                      key={`${block.kind}-${index}`}
                    >
                      <div className="agent-home-ui-item-heading">
                        <span>{uiBlockLabels[block.kind]}</span>
                        <strong>
                          {block.title || uiBlockLabels[block.kind]}
                        </strong>
                      </div>
                      {block.body && <p>{block.body}</p>}
                      {block.items?.length ? (
                        <ul className="agent-home-ui-sublist">
                          {block.items.map((item, itemIndex) => (
                            <li key={`${item.title}-${itemIndex}`}>
                              <strong>{item.title}</strong>
                              {item.tag && <span>{item.tag}</span>}
                              <p>{item.detail}</p>
                              {item.ask_prompt && (
                                <button
                                  className="agent-home-ui-action"
                                  type="button"
                                  onClick={() =>
                                    void updateScreen(
                                      `${item.title}. ${item.detail}`,
                                    )
                                  }
                                  disabled={isUpdatingScreen}
                                >
                                  Zmień widok
                                </button>
                              )}
                            </li>
                          ))}
                        </ul>
                      ) : null}
                      {block.kind === "live_transcript" && (
                        <ul className="agent-home-ui-sublist">
                          {(feed?.segments ?? [])
                            .slice(-(block.max_segments ?? 4))
                            .map((segment: TranscriptSegment) => (
                              <li key={segment.id}>
                                <p>{segment.text}</p>
                              </li>
                            ))}
                        </ul>
                      )}
                      {block.prompts?.length ? (
                        <div className="agent-home-ui-prompts">
                          {block.prompts.map((prompt, promptIndex) => (
                            <button
                              className="agent-home-ui-action"
                              type="button"
                              key={`${prompt}-${promptIndex}`}
                              onClick={() => void updateScreen(prompt)}
                              disabled={isUpdatingScreen}
                            >
                              {prompt}
                            </button>
                          ))}
                        </div>
                      ) : null}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="agent-home-ui-empty">
                  UI Agent nie opublikował jeszcze ekranu. Możesz poprosić go o
                  przygotowanie widoku przyciskiem powyżej.
                </p>
              )}
            </section>

            <section
              className="agent-home-chat"
              id="orchestrator"
              aria-label="Orkiestrator"
            >
              <h3 className="agent-home-chat-heading">
                <MessageSquare
                  className="size-4"
                  aria-hidden="true"
                />
                Orkiestrator
              </h3>
              <div className="agent-home-chat-panel">
                <ThreadProvider>
                  <StreamProvider>
                    <OrchestratorChat
                      suggestedPrompt={orchestratorPrompt}
                      onSuggestedPromptHandled={() =>
                        setOrchestratorPrompt(null)
                      }
                      onLoadingChange={setIsUpdatingScreen}
                    />
                  </StreamProvider>
                </ThreadProvider>
              </div>
            </section>
          </div>

          <section
            className="agent-home-radio-panel"
            id="radio-radar"
            aria-label="Radio Radar"
          >
            <h2 className="agent-home-radio-heading">Radio Radar</h2>
            <section
              className={`agent-home-live ${liveStatusClass}`}
              aria-label="Bieżący stan radia"
              aria-live="polite"
            >
              <div className="agent-home-live-heading">
                <span
                  className={`agent-home-live-dot ${liveStatusClass}`}
                  aria-hidden="true"
                />
                <strong>{liveStatus}</strong>
                {sourceLabel && <span>{sourceLabel}</span>}
              </div>
              <div className="agent-home-summary">
                <h3>Podsumowanie</h3>
                <p>{liveSummary}</p>
              </div>
              <div className="agent-home-mini-graph">
                <ol
                  className="agent-home-stages"
                  aria-label="Etapy pracy agenta"
                >
                  {radioStages.map((stage, index) => {
                    const isCurrent = stage.id === activePhase;
                    const isComplete =
                      allStagesComplete ||
                      (activePhaseIndex >= 0 && activePhaseIndex > index);
                    return (
                      <li
                        className={[
                          "agent-home-stage-item",
                          isCurrent && "is-current",
                          isComplete && "is-complete",
                        ]
                          .filter(Boolean)
                          .join(" ")}
                        key={stage.id}
                      >
                        <span
                          className="agent-home-stage-indicator"
                          aria-hidden="true"
                        />
                        <span>{stage.label}</span>
                        {isCurrent && <small>Teraz</small>}
                        {isComplete && !isCurrent && <small>Gotowe</small>}
                      </li>
                    );
                  })}
                </ol>
              </div>
            </section>
          </section>
        </div>
      </main>
      <div className="agent-project-shortcuts">
        {projectMenuOpen && (
          <nav
            className="agent-project-shortcuts-menu"
            id="agent-project-shortcuts-menu"
            aria-label="Skróty Radio Radar"
          >
            <p className="agent-project-shortcuts-title">Skróty Radio Radar</p>
            <Link
              className="agent-project-shortcuts-item"
              href="/radio-agent"
              onClick={() => setProjectMenuOpen(false)}
            >
              <Radio
                className="size-4"
                aria-hidden="true"
              />
              <span className="agent-project-shortcuts-copy">
                <strong>Otwórz nasłuch</strong>
                <small>Przejdź do sterowania radiem</small>
              </span>
            </Link>
            <a
              className="agent-project-shortcuts-item"
              href="http://localhost:8765"
              target="_blank"
              rel="noopener noreferrer"
            >
              <FileText
                className="size-4"
                aria-hidden="true"
              />
              <span className="agent-project-shortcuts-copy">
                <strong>Panel procedur</strong>
                <small>Otwórz rysunkowe kroki procedury</small>
              </span>
            </a>
            <button
              className="agent-project-shortcuts-item"
              type="button"
              disabled={isUpdatingScreen}
              onClick={() => {
                setProjectMenuOpen(false);
                updateScreen();
              }}
            >
              <RefreshCw
                className="size-4"
                aria-hidden="true"
              />
              <span className="agent-project-shortcuts-copy">
                <strong>
                  {uiScreen
                    ? "Odśwież dynamiczny ekran"
                    : "Utwórz dynamiczny ekran"}
                </strong>
                <small>Poproś UI Agenta o aktualizację</small>
              </span>
            </button>
            <a
              className="agent-project-shortcuts-item"
              href="#orchestrator"
              onClick={() => setProjectMenuOpen(false)}
            >
              <MessageSquare
                className="size-4"
                aria-hidden="true"
              />
              <span className="agent-project-shortcuts-copy">
                <strong>Czat z Orkiestratorem</strong>
                <small>Zadaj pytanie lub wydaj polecenie</small>
              </span>
            </a>
            <a
              className="agent-project-shortcuts-item"
              href="#radio-radar"
              onClick={() => setProjectMenuOpen(false)}
            >
              <Radio
                className="size-4"
                aria-hidden="true"
              />
              <span className="agent-project-shortcuts-copy">
                <strong>Podsumowanie radia</strong>
                <small>Sprawdź status i etapy analizy</small>
              </span>
            </a>
          </nav>
        )}
        <button
          className="agent-project-shortcuts-trigger"
          type="button"
          aria-label={
            projectMenuOpen
              ? "Zamknij skróty Radio Radar"
              : "Skróty Radio Radar"
          }
          aria-expanded={projectMenuOpen}
          aria-controls="agent-project-shortcuts-menu"
          onClick={() => setProjectMenuOpen((open) => !open)}
        >
          {projectMenuOpen ? (
            <X
              className="size-5"
              aria-hidden="true"
            />
          ) : (
            <Radio
              className="size-5"
              aria-hidden="true"
            />
          )}
        </button>
      </div>
    </div>
  );
}
