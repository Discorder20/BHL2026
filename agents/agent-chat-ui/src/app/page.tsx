"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Radio } from "lucide-react";
import { FlowGraph } from "@/components/radio-dashboard";

type LiveFeed = {
  source?: string;
  last_summary?: string | null;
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

  const listenerActive = feed?.listener?.active ?? false;
  const agentActive = feed?.progress?.active ?? false;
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
  const currentStage = feedError
    ? "Brak połączenia z radiem"
    : agentActive
      ? feed?.progress?.stage || "Agent pracuje"
      : listenerActive
        ? "Odbiór strumienia"
        : feed?.progress?.complete
          ? "Przetwarzanie zakończone"
          : feed?.progress?.stage || "Oczekiwanie na nasłuch";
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
        <p className="agent-home-eyebrow">Radio Radar</p>
        <h1>Na żywo</h1>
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
            <h2>Podsumowanie</h2>
            <p>{liveSummary}</p>
          </div>
          <div className="agent-home-mini-graph">
            <FlowGraph
              activeNode={
                agentActive
                  ? (feed?.progress?.node ?? null)
                  : listenerActive
                    ? "capture"
                    : null
              }
              complete={!listenerActive && (feed?.progress?.complete ?? false)}
            />
            <p className="agent-home-stage">
              <span>Etap</span>
              <strong>{currentStage}</strong>
            </p>
          </div>
        </section>
      </main>
    </div>
  );
}
