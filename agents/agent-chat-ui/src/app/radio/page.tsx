"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowLeft, ArrowRight, Loader2, Radio } from "lucide-react";
import {
  DynamicBlock,
  type TranscriptSegment,
  type UIBlock,
} from "@/components/radio-dashboard";
import { LangGraphLogoSVG } from "@/components/icons/langgraph";

type RadioListener = {
  active: boolean;
  source?: string;
  microphone?: boolean;
  error?: string | null;
};

type RadioFeed = {
  segments?: TranscriptSegment[];
  ui_screen?: {
    headline: string;
    rationale?: string;
    updated_at?: number;
    blocks: UIBlock[];
  } | null;
  listener?: RadioListener;
  progress?: {
    active: boolean;
    stage: string;
  };
};

export default function RadioViewPage() {
  const [radioState, setRadioState] = useState<RadioFeed | null>(null);
  const [radioError, setRadioError] = useState<string | null>(null);
  const [screenError, setScreenError] = useState<string | null>(null);
  const [isUpdatingScreen, setIsUpdatingScreen] = useState(false);
  const pageStartedAt = useRef<number | null>(null);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    pageStartedAt.current = Date.now() / 1000;

    const fetchRadioState = async () => {
      try {
        const response = await fetch("/api/radio/data", { cache: "no-store" });
        const result = (await response.json()) as RadioFeed & {
          error?: string;
          detail?: string;
        };
        if (!response.ok) {
          throw new Error(
            result.detail ?? result.error ?? `HTTP ${response.status}`,
          );
        }
        if (active) {
          setRadioState(result);
          setRadioError(null);
        }
      } catch (error) {
        if (active) {
          setRadioError(
            error instanceof Error ? error.message : "Nieznany błąd radia",
          );
        }
      } finally {
        if (active) timer = setTimeout(fetchRadioState, 5000);
      }
    };

    void fetchRadioState();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, []);

  const updateScreen = async (instruction: string) => {
    setIsUpdatingScreen(true);
    setScreenError(null);
    try {
      const response = await fetch("/api/radio/curate", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ instruction }),
      });
      const result = (await response.json()) as {
        ui_screen?: RadioFeed["ui_screen"];
        error?: string;
        detail?: string;
      };
      if (!response.ok) {
        throw new Error(
          result.detail ?? result.error ?? `HTTP ${response.status}`,
        );
      }
      if (!result.ui_screen) {
        throw new Error("Agent nie zwrócił nowego widoku.");
      }
      setRadioState((current) => ({
        ...current,
        ui_screen: result.ui_screen,
      }));
    } catch (error) {
      setScreenError(
        error instanceof Error
          ? error.message
          : "Nie udało się zmienić widoku.",
      );
    } finally {
      setIsUpdatingScreen(false);
    }
  };

  const activity =
    radioState?.progress?.active || isUpdatingScreen
      ? { label: "Agent aktualizuje widok", kind: "is-working" }
      : radioError || radioState?.listener?.error || screenError
        ? { label: "Brak połączenia z radiem", kind: "is-error" }
        : null;
  const candidateScreen = radioState?.ui_screen;
  const screen =
    candidateScreen?.updated_at != null &&
    pageStartedAt.current != null &&
    candidateScreen.updated_at > pageStartedAt.current
      ? candidateScreen
      : null;

  return (
    <div className="agent-page">
      <header className="agent-header">
        <div className="agent-brand">
          <span
            className="agent-brand-mark"
            aria-hidden="true"
          >
            <Radio className="size-4" />
          </span>
          <span className="agent-brand-name">Radio Radar</span>
          <span
            className="agent-brand-divider"
            aria-hidden="true"
          />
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
        <div className="agent-header-actions">
          <Link
            href="/"
            className="agent-radio-page-link"
          >
            <ArrowLeft
              className="size-3.5"
              aria-hidden="true"
            />
            Widoki
          </Link>
          {activity && (
            <span className={`agent-top-status ${activity.kind}`}>
              {activity.kind === "is-working" && (
                <Loader2 className="size-3.5 animate-spin" />
              )}
              {activity.label}
            </span>
          )}
          <Link
            href="/radio-agent"
            className="agent-radio-page-link"
          >
            Radio Agent
            <ArrowRight
              className="size-3.5"
              aria-hidden="true"
            />
          </Link>
        </div>
      </header>

      {(radioError || radioState?.listener?.error || screenError) && (
        <div
          className="agent-control-error"
          role="alert"
        >
          {screenError ?? radioState?.listener?.error ?? radioError}
        </div>
      )}

      <div className="agent-layout">
        <main className="agent-main">
          <section className="agent-screen">
            {screen && (
              <div className="agent-screen-heading">
                <div>
                  <h1>{screen.headline}</h1>
                  {screen.rationale && <p>{screen.rationale}</p>}
                </div>
              </div>
            )}
            <div className="agent-screen-content">
              {screen?.blocks.map((block, index) => (
                <DynamicBlock
                  key={`${block.kind}-${index}`}
                  block={block}
                  segments={radioState?.segments ?? []}
                  onSuggestedPrompt={(instruction) =>
                    void updateScreen(instruction)
                  }
                />
              ))}
            </div>
          </section>
        </main>
      </div>
    </div>
  );
}
