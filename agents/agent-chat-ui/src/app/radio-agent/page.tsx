"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Loader2, Radio, Square } from "lucide-react";
import { FlowGraph } from "@/components/radio-dashboard";
import { LangGraphLogoSVG } from "@/components/icons/langgraph";
import {
  stopMicrophoneCapture,
  type MicrophoneSession,
} from "@/lib/radio-microphone";
import { getRadioGraphPhase, type RadioGraphPhase } from "@/lib/radio-graph";

type ListenerState = {
  active: boolean;
  source: string;
  microphone?: boolean;
  started_at?: number | null;
  error?: string | null;
};

type RadioFeed = {
  source?: string;
  generated_at?: number;
  last_summary?: string | null;
  segments?: Array<{
    id: number;
    ts: number;
    text: string;
  }>;
  notes?: Array<{
    id: number;
    ts: number;
    title: string;
    detail: string;
    importance: number;
  }>;
  events?: Array<{
    id: number;
    last_ts: number;
    event_type: string;
    location: string | null;
    urgency: number;
    description: string;
    verified?: boolean;
  }>;
  ui_screen?: {
    headline: string;
    rationale?: string;
    blocks?: Array<{
      kind: string;
      title?: string;
      body?: string;
    }>;
  } | null;
  audit?: Array<{
    id: number;
    ts: number;
    node: string;
    decision: string;
  }>;
  listener?: ListenerState;
  progress?: {
    active: boolean;
    complete: boolean;
    node: string | null;
    stage: string;
  };
};

type ListenSource = "microphone" | "configured_url" | "custom_url";

const radioPhases: RadioGraphPhase[] = [
  "capture",
  "transcribe",
  "analyze",
  "publish",
];

function formatTime(timestamp: number): string {
  return new Intl.DateTimeFormat("pl-PL", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(new Date(timestamp * 1000));
}

async function readApiResponse<T>(response: Response): Promise<T | null> {
  const body = await response.text();
  if (!body && response.ok) return null;
  let result: {
    error?: string;
    detail?: string;
  } & T;
  try {
    result = JSON.parse(body) as typeof result;
  } catch {
    throw new Error(body || `HTTP ${response.status}`);
  }
  if (!response.ok) {
    throw new Error(result.detail ?? result.error ?? `HTTP ${response.status}`);
  }
  return result;
}

export default function RadioAgentPage() {
  const [feed, setFeed] = useState<RadioFeed | null>(null);
  const [feedError, setFeedError] = useState<string | null>(null);
  const [controlError, setControlError] = useState<string | null>(null);
  const [sourceDialogOpen, setSourceDialogOpen] = useState(false);
  const [source, setSource] = useState<ListenSource>("configured_url");
  const [customUrl, setCustomUrl] = useState("");
  const [isStarting, setIsStarting] = useState(false);
  const [isStopping, setIsStopping] = useState(false);
  const microphoneSession = useRef<MicrophoneSession | null>(null);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;

    const refresh = async () => {
      try {
        const response = await fetch("/api/radio/data", { cache: "no-store" });
        const result = await readApiResponse<RadioFeed>(response);
        if (!result) throw new Error("Radio feed returned an empty response.");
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

  useEffect(
    () => () => {
      const session = microphoneSession.current;
      if (!session) return;
      microphoneSession.current = null;
      void (async () => {
        let captureError: unknown;
        try {
          await stopMicrophoneCapture(session);
        } catch (error) {
          captureError = error;
        }
        const response = await fetch("/api/radio/stop", { method: "POST" });
        await readApiResponse(response);
        if (captureError) throw captureError;
      })().catch((error: unknown) => {
        console.error("Błąd podczas zamykania nasłuchu mikrofonowego:", error);
      });
    },
    [],
  );

  const startListening = async () => {
    setIsStarting(true);
    setControlError(null);
    let stream: MediaStream | null = null;
    let listenerStarted = false;

    try {
      let payload: Record<string, unknown>;
      let mimeType: string | null = null;

      if (source === "microphone") {
        if (!navigator.mediaDevices?.getUserMedia) {
          throw new Error("Ta przeglądarka nie udostępnia mikrofonu.");
        }
        if (typeof MediaRecorder === "undefined") {
          throw new Error("Ta przeglądarka nie obsługuje nagrywania audio.");
        }
        mimeType =
          ["audio/webm;codecs=opus", "audio/webm"].find((candidate) =>
            MediaRecorder.isTypeSupported(candidate),
          ) ?? null;
        if (!mimeType) {
          throw new Error("Przeglądarka nie obsługuje nagrywania WebM.");
        }
        stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
        });
        payload = { microphone: true, mime_type: mimeType };
      } else if (source === "configured_url") {
        payload = { stream: true };
      } else {
        let url: URL;
        try {
          url = new URL(customUrl.trim());
        } catch {
          throw new Error("Podaj poprawny URL strumienia.");
        }
        if (
          !["http:", "https:", "rtmp:", "icecast:"].includes(url.protocol) ||
          url.username ||
          url.password
        ) {
          throw new Error("Podaj adres strumienia bez danych logowania.");
        }
        payload = { stream_url: url.toString() };
      }

      const response = await fetch("/api/radio/start", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(payload),
      });
      const result = await readApiResponse<{ listener?: ListenerState }>(
        response,
      );
      if (!result?.listener) {
        throw new Error("Serwer nie zwrócił stanu nasłuchu.");
      }
      listenerStarted = true;

      if (stream && mimeType) {
        const recorder = new MediaRecorder(stream, { mimeType });
        const session: MicrophoneSession = {
          stream,
          recorder,
          pendingUploads: Promise.resolve(),
          uploadError: null,
        };
        recorder.addEventListener("dataavailable", (event) => {
          if (!event.data.size) return;
          session.pendingUploads = session.pendingUploads
            .then(async () => {
              if (session.uploadError) return;
              const upload = await fetch("/api/radio/audio", {
                method: "POST",
                headers: { "content-type": mimeType },
                body: event.data,
              });
              await readApiResponse(upload);
            })
            .catch((error: unknown) => {
              session.uploadError =
                error instanceof Error
                  ? error.message
                  : "Nieznany błąd przesyłania audio.";
              setControlError(session.uploadError);
            });
        });
        microphoneSession.current = session;
        recorder.start(1000);
      }

      setFeed((current) => ({ ...current, listener: result.listener }));
      setSourceDialogOpen(false);
    } catch (error) {
      stream?.getTracks().forEach((track) => track.stop());
      if (microphoneSession.current?.stream === stream) {
        microphoneSession.current = null;
      }
      let cleanupError: string | null = null;
      if (listenerStarted) {
        try {
          const stopResponse = await fetch("/api/radio/stop", {
            method: "POST",
          });
          await readApiResponse(stopResponse);
        } catch (stopError) {
          cleanupError =
            stopError instanceof Error
              ? stopError.message
              : "Nie udało się zatrzymać uruchomionego nasłuchu.";
        }
      }
      setControlError(
        [
          error instanceof Error
            ? error.message
            : "Nie udało się uruchomić nasłuchu.",
          cleanupError,
        ]
          .filter(Boolean)
          .join(" "),
      );
    } finally {
      setIsStarting(false);
    }
  };

  const stopListening = async () => {
    setIsStopping(true);
    setControlError(null);
    let captureError: unknown;
    let uploadError: string | null = null;

    const session = microphoneSession.current;
    microphoneSession.current = null;
    if (session) {
      try {
        await stopMicrophoneCapture(session);
      } catch (error) {
        captureError = error;
      }
      uploadError = session.uploadError;
    }

    try {
      const response = await fetch("/api/radio/stop", { method: "POST" });
      const result = await readApiResponse<{ listener?: ListenerState }>(
        response,
      );
      if (!result?.listener) {
        throw new Error("Serwer nie zwrócił stanu nasłuchu.");
      }
      setFeed((current) => ({ ...current, listener: result.listener }));
      if (uploadError) {
        throw new Error(`Nie udało się przesłać części audio: ${uploadError}`);
      }
      if (captureError) throw captureError;
    } catch (error) {
      setControlError(
        error instanceof Error
          ? error.message
          : "Nie udało się zatrzymać nasłuchu.",
      );
    } finally {
      setIsStopping(false);
    }
  };

  const listenerActive = feed?.listener?.active ?? false;
  const progress = feed?.progress;
  const activePhase = progress?.active
    ? getRadioGraphPhase(progress.node)
    : null;
  const activePhaseIndex = activePhase ? radioPhases.indexOf(activePhase) : -1;
  const phaseState = (phase: RadioGraphPhase) => {
    const phaseIndex = radioPhases.indexOf(phase);
    if (progress?.complete || activePhaseIndex > phaseIndex) {
      return { label: "Gotowe", className: "is-complete" };
    }
    if (activePhase === phase) {
      return { label: "Teraz", className: "is-current" };
    }
    if (activePhaseIndex >= 0 && phaseIndex === activePhaseIndex + 1) {
      return { label: "Następny", className: "is-next" };
    }
    return { label: "Oczekuje", className: "" };
  };
  const recentSegments = [...(feed?.segments ?? [])].slice(-8).reverse();
  const recentNotes = (feed?.notes ?? []).slice(0, 5);
  const recentEvents = (feed?.events ?? [])
    .filter((event) => event.urgency >= 4)
    .sort((left, right) => right.last_ts - left.last_ts)
    .slice(0, 5);
  const featuredEvent = recentEvents[0];
  const featuredNote = recentNotes[0];
  const status = feedError
    ? "Brak połączenia z agentem"
    : feed?.listener?.error
      ? "Agent zgłosił błąd"
      : progress?.active
        ? "Graf pracuje"
        : listenerActive
          ? "Nasłuch aktywny"
          : "Agent oczekuje";

  return (
    <div className="agent-page radio-agent-page">
      <header className="agent-header">
        <Link
          href="/"
          className="radio-agent-back"
        >
          <ArrowLeft
            className="size-4"
            aria-hidden="true"
          />
          Radio Radar
        </Link>
        <div className="agent-brand">
          <span className="agent-brand-mark">
            <Radio className="size-4" />
          </span>
          <span className="agent-brand-name">Radio Agent</span>
          <span className="agent-brand-divider" />
          <span
            className="agent-graph-logo"
            aria-label="LangGraph"
          >
            <LangGraphLogoSVG
              width={82}
              height={16}
            />
          </span>
        </div>
        <div className="radio-agent-controls">
          <span
            className={`agent-listener-status ${listenerActive ? "is-active" : ""}`}
          >
            {status}
          </span>
          {listenerActive ? (
            <button
              type="button"
              className="agent-listener-button is-active"
              onClick={() => void stopListening()}
              disabled={isStopping}
            >
              {isStopping ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Square className="size-3" />
              )}
              Zatrzymaj
            </button>
          ) : (
            <button
              type="button"
              className="agent-listener-button"
              onClick={() => setSourceDialogOpen(true)}
              disabled={isStarting}
            >
              {isStarting ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Radio className="size-3.5" />
              )}
              Nasłuchuj
            </button>
          )}
        </div>
      </header>

      {(feedError || feed?.listener?.error || controlError) && (
        <div
          className="agent-control-error"
          role="alert"
        >
          {controlError ?? feed?.listener?.error ?? feedError}
        </div>
      )}

      <main className="radio-agent-main">
        <section className="radio-agent-graph-panel">
          <div className="radio-agent-heading">
            <h1>Nasłuch radia</h1>
            <p>{progress?.stage ?? status}</p>
          </div>
          <FlowGraph
            activeNode={progress?.active ? progress.node : null}
            complete={progress?.complete ?? false}
          />
        </section>

        <aside
          className="radio-agent-sidebar"
          aria-label="Bieżące informacje o pracy agenta"
        >
          <section
            className="radio-agent-insights"
            aria-live="polite"
            aria-labelledby="radio-agent-insights-title"
          >
            <div className="radio-agent-insights-heading">
              <div>
                <h2 id="radio-agent-insights-title">Co ustalił agent</h2>
                <p>
                  {progress?.active
                    ? `Teraz: ${progress.stage}`
                    : "Ostatni wynik analizy"}
                </p>
              </div>
              <span
                className={`radio-agent-insights-status${progress?.active ? "is-active" : ""}`}
              >
                {progress?.active ? "Praca na żywo" : "Zapisane"}
              </span>
            </div>
            {feed?.last_summary && (
              <p className="radio-agent-insights-summary">
                {feed.last_summary}
              </p>
            )}
            {featuredEvent && (
              <article className="radio-agent-insight">
                <div className="radio-agent-insight-meta">
                  <strong>
                    {featuredEvent.event_type || "Wykryte zdarzenie"}
                    {featuredEvent.location
                      ? ` · ${featuredEvent.location}`
                      : ""}
                  </strong>
                  <span>
                    {featuredEvent.verified === false
                      ? "Do weryfikacji"
                      : featuredEvent.verified
                        ? "Potwierdzone"
                        : "Komunikat"}
                  </span>
                </div>
                <p>{featuredEvent.description}</p>
              </article>
            )}
            {!feed?.last_summary && !featuredEvent && featuredNote && (
              <article className="radio-agent-insight">
                <div className="radio-agent-insight-meta">
                  <strong>{featuredNote.title}</strong>
                  <span>Notatka</span>
                </div>
                <p>{featuredNote.detail}</p>
              </article>
            )}
            {!feed?.last_summary && !featuredEvent && !featuredNote && (
              <p className="radio-agent-insights-empty">
                Wynik pojawi się po zebraniu i przeanalizowaniu materiału audio.
              </p>
            )}
          </section>

          <section className="radio-agent-details">
            <details
              className={`radio-agent-detail ${phaseState("capture").className}`}
              open={activePhase === "capture"}
            >
              <summary>
                <span>Odbiór strumienia</span>
                <span className="radio-agent-phase-state">
                  {phaseState("capture").label}
                </span>
              </summary>
              <p>
                Źródło:{" "}
                {feed?.listener?.source || feed?.source || "Nieustalone"}
              </p>
              <p>
                {feed?.listener?.started_at
                  ? `Nasłuch rozpoczęto o ${formatTime(feed.listener.started_at)}.`
                  : "Agent oczekuje na uruchomienie nasłuchu."}
              </p>
            </details>

            <details
              className={`radio-agent-detail ${phaseState("transcribe").className}`}
              open={
                activePhase === "transcribe" ||
                (!progress?.active && !progress?.complete)
              }
            >
              <summary>
                <span>Transkrypcja</span>
                <span className="radio-agent-phase-state">
                  {phaseState("transcribe").label}
                </span>
              </summary>
              <p>{feed?.segments?.length ?? 0} zapisanych segmentów</p>
              {recentSegments.length ? (
                <ol className="radio-agent-transcript">
                  {recentSegments.map((segment) => (
                    <li key={segment.id}>
                      <time>{formatTime(segment.ts)}</time>
                      <p>{segment.text}</p>
                    </li>
                  ))}
                </ol>
              ) : (
                <p>Brak segmentów transkrypcji.</p>
              )}
            </details>

            <details
              className={`radio-agent-detail ${phaseState("analyze").className}`}
              open={activePhase === "analyze"}
            >
              <summary>
                <span>Analiza i zapis</span>
                <span className="radio-agent-phase-state">
                  {phaseState("analyze").label}
                </span>
              </summary>
              {feed?.last_summary && (
                <p className="radio-agent-summary">{feed.last_summary}</p>
              )}
              <ul className="radio-agent-output-list">
                {recentEvents.map((event) => (
                  <li key={`event-${event.id}`}>
                    <strong>{event.event_type}</strong>
                    <span>
                      {event.location ? `${event.location} · ` : ""}
                      {event.description}
                    </span>
                  </li>
                ))}
                {recentNotes.map((note) => (
                  <li key={`note-${note.id}`}>
                    <strong>{note.title}</strong>
                    <span>{note.detail}</span>
                  </li>
                ))}
              </ul>
              {!recentNotes.length && !recentEvents.length && (
                <p>Brak nowych notatek ani zdarzeń.</p>
              )}
            </details>

            <details
              className={`radio-agent-detail ${phaseState("publish").className}`}
              open={activePhase === "publish" || progress?.complete}
            >
              <summary>
                <span>Widok i komunikaty</span>
                <span className="radio-agent-phase-state">
                  {phaseState("publish").label}
                </span>
              </summary>
              {feed?.ui_screen ? (
                <>
                  <p className="radio-agent-summary">
                    {feed.ui_screen.headline}
                  </p>
                  {feed.ui_screen.rationale && (
                    <p>{feed.ui_screen.rationale}</p>
                  )}
                  <ul className="radio-agent-output-list">
                    {feed.ui_screen.blocks?.map((block, index) => (
                      <li key={`${block.kind}-${index}`}>
                        <strong>{block.title || block.kind}</strong>
                        {block.body && <span>{block.body}</span>}
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <p>Agent nie opublikował jeszcze widoku.</p>
              )}
            </details>
          </section>
        </aside>
      </main>

      {sourceDialogOpen && (
        <div className="radio-source-backdrop">
          <section
            className="radio-source-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="radio-source-title"
          >
            <div className="radio-source-dialog-heading">
              <div>
                <span className="radio-source-overline">Radio Agent</span>
                <h2 id="radio-source-title">Wybierz źródło nasłuchu</h2>
              </div>
              <button
                type="button"
                className="radio-source-cancel"
                onClick={() => setSourceDialogOpen(false)}
              >
                Anuluj
              </button>
            </div>

            <fieldset className="radio-source-options">
              <legend className="sr-only">Źródło audio</legend>
              <label>
                <input
                  type="radio"
                  name="radio-source"
                  checked={source === "microphone"}
                  onChange={() => setSource("microphone")}
                />
                <span>
                  <strong>Mikrofon</strong>
                  <small>Nasłuchuj dźwięku z urządzenia</small>
                </span>
              </label>
              <label>
                <input
                  type="radio"
                  name="radio-source"
                  checked={source === "configured_url"}
                  onChange={() => setSource("configured_url")}
                />
                <span>
                  <strong>Skonfigurowany strumień</strong>
                  <small>Użyj adresu RADIO_URL</small>
                </span>
              </label>
              <label>
                <input
                  type="radio"
                  name="radio-source"
                  checked={source === "custom_url"}
                  onChange={() => setSource("custom_url")}
                />
                <span>
                  <strong>Własny URL</strong>
                  <small>Wklej adres strumienia audio</small>
                </span>
              </label>
            </fieldset>

            {source === "custom_url" && (
              <label className="radio-custom-url">
                <span>Adres strumienia</span>
                <input
                  type="url"
                  value={customUrl}
                  onChange={(event) => setCustomUrl(event.target.value)}
                  placeholder="https://radio.example/stream"
                  autoFocus
                  required
                />
              </label>
            )}

            <div className="radio-source-dialog-actions">
              <button
                type="button"
                className="agent-listener-button"
                onClick={() => void startListening()}
                disabled={
                  isStarting || (source === "custom_url" && !customUrl.trim())
                }
              >
                {isStarting && <Loader2 className="size-3.5 animate-spin" />}
                Uruchom nasłuch
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
