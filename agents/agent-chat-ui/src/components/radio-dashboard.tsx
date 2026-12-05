"use client";

import {
  Activity,
  AudioLines,
  FileAudio2,
  MessageSquareText,
  Radio,
  ShieldCheck,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

type RadioCounts = {
  segments: number;
  digests: number;
  notes: number;
  events: number;
  event_reports: number;
};

type TranscriptSegment = {
  id: number;
  ts: number;
  text: string;
};

type UIItem = {
  title: string;
  detail: string;
  tag?: string;
  importance?: number;
  ask_prompt?: string;
};

type UIBlock = {
  kind:
    | "hero_alert"
    | "summary_brief"
    | "highlight_cards"
    | "live_transcript"
    | "suggested_actions"
    | "quiet_state";
  title?: string;
  body?: string;
  severity?: "info" | "warning" | "urgent";
  items?: UIItem[];
  prompts?: string[];
  max_segments?: number;
};

type DynamicScreen = {
  headline: string;
  mood: "calm" | "active" | "alert";
  rationale: string;
  blocks: UIBlock[];
  updated_at?: number;
};

type RadioDashboardData = {
  generated_at: number;
  counts: RadioCounts;
  segments: TranscriptSegment[];
  progress: {
    active: boolean;
    complete: boolean;
    stage: string;
    decision: string;
  };
  source: string;
  audio_available: boolean;
  ui_screen: DynamicScreen | null;
  ui_prefs: { focus: string; hidden_kinds: string[] };
  audit_integrity: {
    ok: boolean;
    total: number;
    bad_id: number | null;
  };
};

const stages = [
  "Odbieranie audio",
  "Transkrypcja audio",
  "Analiza i podsumowanie",
  "Zapisywanie podsumowania i notatek",
  "Weryfikacja i aktualizacja zdarzeń",
  "Odczyt podsumowania",
];

function formatTime(timestamp: number): string {
  return new Intl.DateTimeFormat("pl-PL", {
    dateStyle: "short",
    timeStyle: "medium",
  }).format(new Date(timestamp * 1000));
}

function StatCard({
  label,
  value,
  icon: Icon,
}: {
  label: string;
  value: number;
  icon: LucideIcon;
}) {
  return (
    <Card className="radio-stat-card">
      <CardContent className="flex items-center justify-between gap-3 p-4">
        <div>
          <div className="text-2xl font-semibold text-white tabular-nums">
            {value}
          </div>
          <div className="mt-1 text-xs text-slate-400">{label}</div>
        </div>
        <Icon
          className="size-5 text-emerald-300/80"
          aria-hidden="true"
        />
      </CardContent>
    </Card>
  );
}

function Waveform({ playing }: { playing: boolean }) {
  return (
    <div
      className={`radio-waveform${playing ? "is-playing" : ""}`}
      aria-hidden="true"
    >
      {Array.from({ length: 28 }, (_, index) => (
        <span key={index} />
      ))}
    </div>
  );
}

function DynamicBlock({
  block,
  segments,
  onSuggestedPrompt,
}: {
  block: UIBlock;
  segments: TranscriptSegment[];
  onSuggestedPrompt: (prompt: string) => void;
}) {
  switch (block.kind) {
    case "hero_alert":
      return (
        <Card
          className={`radio-dynamic-card radio-hero-alert ${block.severity ?? "info"}`}
        >
          <CardContent className="p-5">
            <p className="radio-eyebrow">
              <TriangleAlert
                className="size-4"
                aria-hidden="true"
              />
              {block.severity === "urgent" ? "Pilny alert" : "Ważna informacja"}
            </p>
            <h3 className="mt-2 text-lg font-semibold text-white">
              {block.title}
            </h3>
            <p className="mt-2 text-sm leading-6 text-slate-200">
              {block.body}
            </p>
          </CardContent>
        </Card>
      );
    case "summary_brief":
      return (
        <Card className="radio-dynamic-card radio-summary-card">
          <CardContent className="p-5">
            <CardDescription className="radio-eyebrow">
              <AudioLines
                className="size-4"
                aria-hidden="true"
              />
              Podsumowanie
            </CardDescription>
            <h3 className="mt-2 font-semibold text-white">{block.title}</h3>
            <p className="mt-2 text-sm leading-6 text-slate-300">
              {block.body}
            </p>
          </CardContent>
        </Card>
      );
    case "highlight_cards":
      return (
        <section className="radio-dynamic-block">
          <div className="radio-section-heading">
            <h3>{block.title || "Najważniejsze informacje"}</h3>
            <span>{block.items?.length ?? 0}</span>
          </div>
          <div className="radio-highlight-grid">
            {(block.items ?? []).map((item, index) => (
              <Card
                className="radio-dynamic-card radio-highlight-card"
                key={`${item.title}-${index}`}
              >
                <CardContent className="p-4">
                  <div className="flex items-start justify-between gap-3">
                    <h4 className="font-semibold text-slate-100">
                      {item.title}
                    </h4>
                    {item.tag && (
                      <span className="radio-item-tag">{item.tag}</span>
                    )}
                  </div>
                  <p className="mt-2 text-sm leading-6 text-slate-300">
                    {item.detail}
                  </p>
                  {item.ask_prompt && (
                    <Button
                      className="mt-3 h-auto p-0 text-xs text-emerald-300 hover:bg-transparent hover:text-emerald-200"
                      variant="ghost"
                      onClick={() => onSuggestedPrompt(item.ask_prompt!)}
                    >
                      Zapytaj asystenta
                    </Button>
                  )}
                </CardContent>
              </Card>
            ))}
          </div>
        </section>
      );
    case "live_transcript": {
      const recentSegments = segments.slice(-(block.max_segments ?? 8));
      return (
        <section className="radio-dynamic-block">
          <div className="radio-section-heading">
            <h3>{block.title || "Transkrypcja na żywo"}</h3>
            <span className="radio-live-label">NA ŻYWO</span>
          </div>
          <div
            className="radio-transcript-list"
            aria-live="polite"
          >
            {recentSegments.length ? (
              recentSegments.map((segment) => (
                <Card
                  className="radio-transcript-card"
                  key={segment.id}
                >
                  <CardContent className="p-4">
                    <p className="text-[11px] text-slate-500">
                      Segment #{segment.id} · {formatTime(segment.ts)}
                    </p>
                    <p className="mt-2 text-sm leading-6 whitespace-pre-wrap text-slate-300">
                      {segment.text}
                    </p>
                  </CardContent>
                </Card>
              ))
            ) : (
              <p className="radio-empty-state">Brak segmentów transkrypcji.</p>
            )}
          </div>
        </section>
      );
    }
    case "suggested_actions":
      return (
        <section className="radio-dynamic-block">
          <div className="radio-section-heading">
            <h3>{block.title || "Możesz zapytać"}</h3>
          </div>
          <div className="radio-suggested-actions">
            {(block.prompts ?? []).map((prompt) => (
              <Button
                className="radio-suggested-button"
                key={prompt}
                variant="outline"
                onClick={() => onSuggestedPrompt(prompt)}
              >
                <MessageSquareText
                  className="size-4"
                  aria-hidden="true"
                />
                {prompt}
              </Button>
            ))}
          </div>
        </section>
      );
    case "quiet_state":
      return (
        <Card className="radio-dynamic-card radio-quiet-card">
          <CardContent className="flex items-start gap-3 p-5">
            <Radio
              className="mt-0.5 size-5 text-emerald-300"
              aria-hidden="true"
            />
            <div>
              <h3 className="font-semibold text-white">
                {block.title || "Spokojnie na antenie"}
              </h3>
              <p className="mt-1 text-sm leading-6 text-slate-400">
                {block.body ||
                  "Gdy pojawi się coś istotnego, Radio Agent uaktualni ten ekran."}
              </p>
            </div>
          </CardContent>
        </Card>
      );
  }
}

export function RadioDashboard({
  onSuggestedPrompt,
}: {
  onSuggestedPrompt: (prompt: string) => void;
}) {
  const [data, setData] = useState<RadioDashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [curateError, setCurateError] = useState<string | null>(null);
  const [isCurating, setIsCurating] = useState(false);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;

    const refresh = async () => {
      try {
        const response = await fetch("/api/radio/data", { cache: "no-store" });
        const result = await response.json();
        if (!response.ok) {
          throw new Error(
            result.detail ?? result.error ?? `HTTP ${response.status}`,
          );
        }
        if (!disposed) {
          setData(result as RadioDashboardData);
          setError(null);
        }
      } catch (caught) {
        if (!disposed) {
          setError(
            caught instanceof Error
              ? caught.message
              : "Nie udało się pobrać danych radia.",
          );
        }
      } finally {
        if (!disposed) timer = setTimeout(refresh, 5000);
      }
    };

    void refresh();
    return () => {
      disposed = true;
      clearTimeout(timer);
    };
  }, []);

  const curateUi = async () => {
    setIsCurating(true);
    setCurateError(null);
    try {
      const response = await fetch("/api/radio/curate", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ instruction: "" }),
      });
      const result = await response.json();
      if (!response.ok) {
        throw new Error(
          result.detail ?? result.error ?? `HTTP ${response.status}`,
        );
      }
      setData((current) =>
        current ? { ...current, ui_screen: result.ui_screen } : current,
      );
    } catch (caught) {
      setCurateError(
        caught instanceof Error
          ? caught.message
          : "Nie udało się odświeżyć widoku.",
      );
    } finally {
      setIsCurating(false);
    }
  };

  const progress = data?.progress;
  const currentStage = progress ? stages.indexOf(progress.stage) : -1;
  const status = error
    ? "Brak połączenia z bazą"
    : progress?.active
      ? "Radio Agent pracuje"
      : progress?.complete
        ? "Plik przetworzony"
        : data
          ? "Oczekiwanie na pracę agenta"
          : "Łączenie z agentem";

  return (
    <div className="radio-dashboard">
      <div className="radio-overview-grid">
        <Card
          className={`radio-status-card${progress?.active ? "is-active" : ""}`}
        >
          <CardHeader className="pb-2">
            <CardDescription className="radio-eyebrow">
              <Activity
                className="size-3.5"
                aria-hidden="true"
              />
              Status agenta
            </CardDescription>
            <CardTitle className="flex items-center gap-2 text-base text-white">
              <span
                className={`radio-status-dot${progress?.active ? "is-active" : progress?.complete ? "is-done" : ""}`}
                aria-hidden="true"
              />
              <span aria-live="polite">{status}</span>
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-sm text-slate-400">
              Etap:{" "}
              <span className="font-medium text-emerald-200">
                {progress?.stage ?? "Odczytuję stan agenta…"}
              </span>
            </p>
            <div
              className="radio-stage-list"
              aria-label="Etapy pracy agenta"
            >
              {stages.map((stage, index) => (
                <span
                  className={[
                    "radio-stage",
                    currentStage === index && progress?.active
                      ? "is-current"
                      : currentStage > index || progress?.complete
                        ? "is-past"
                        : "",
                  ]
                    .filter(Boolean)
                    .join(" ")}
                  key={stage}
                >
                  {stage}
                </span>
              ))}
            </div>
            <p className="mt-4 min-h-5 text-xs text-slate-500">
              {error
                ? `Nie można odczytać danych: ${error}`
                : progress?.decision || " "}
            </p>
            <p className="mt-2 truncate text-xs text-slate-400">
              Źródło:{" "}
              <span className="text-slate-200">{data?.source ?? "—"}</span>
            </p>
          </CardContent>
        </Card>

        <Card className="radio-audio-card">
          <CardHeader className="pb-1">
            <CardTitle className="flex items-center justify-between gap-3 text-sm text-white">
              <span className="flex items-center gap-2">
                <AudioLines
                  className="size-4 text-emerald-300"
                  aria-hidden="true"
                />
                Odsłuch audycji / nagrania
              </span>
              <span
                className={`radio-audio-badge${playing ? "is-playing" : ""}`}
              >
                {playing ? "ODTWARZANIE" : "AUDIO"}
              </span>
            </CardTitle>
            <CardDescription className="truncate text-xs text-slate-400">
              {data?.audio_available
                ? "Nagranie lokalne · możesz odsłuchać"
                : "Odtwarzacz pojawi się dla MP3 z katalogu nagrań"}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Waveform playing={playing} />
            {data?.audio_available ? (
              <audio
                key={data.source}
                className="radio-audio-player"
                controls
                preload="none"
                src="/api/radio/media"
                onPlay={() => setPlaying(true)}
                onPause={() => setPlaying(false)}
                onEnded={() => setPlaying(false)}
              >
                Twoja przeglądarka nie obsługuje odtwarzania audio.
              </audio>
            ) : (
              <div className="radio-audio-placeholder">
                <FileAudio2
                  className="size-4"
                  aria-hidden="true"
                />
                Brak dostępnego nagrania
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="radio-stats-grid">
        <StatCard
          label="Segmenty transkrypcji"
          value={data?.counts.segments ?? 0}
          icon={MessageSquareText}
        />
        <StatCard
          label="Podsumowania"
          value={data?.counts.digests ?? 0}
          icon={FileAudio2}
        />
        <StatCard
          label="Zdarzenia"
          value={data?.counts.events ?? 0}
          icon={TriangleAlert}
        />
        <StatCard
          label="Notatki"
          value={data?.counts.notes ?? 0}
          icon={Radio}
        />
      </div>

      <Card className="radio-integrity-card">
        <CardContent className="flex flex-wrap items-center justify-between gap-3 p-3">
          <span className="flex items-center gap-2 text-xs text-slate-400">
            <ShieldCheck
              className="size-4"
              aria-hidden="true"
            />
            Integralność audytu
          </span>
          <span
            className={
              data?.audit_integrity.ok
                ? "text-xs text-emerald-300"
                : "text-xs text-rose-300"
            }
          >
            {data
              ? data.audit_integrity.ok
                ? `OK · ${data.audit_integrity.total} wpisów`
                : `Naruszenie od wpisu #${data.audit_integrity.bad_id}`
              : "Oczekiwanie na dane"}
          </span>
        </CardContent>
      </Card>

      <section
        className="radio-dynamic-screen"
        aria-live="polite"
      >
        <div className="radio-section-heading">
          <div>
            <h2>{data?.ui_screen?.headline ?? "Ekran radia"}</h2>
            <p className="mt-1 max-w-2xl text-xs text-slate-500">
              {data?.ui_screen?.rationale ??
                "Kurator UI wybierze istotne informacje po pierwszej analizie audycji."}
            </p>
          </div>
          <Button
            className="radio-curate-button"
            variant="outline"
            disabled={isCurating || !!error}
            onClick={() => void curateUi()}
          >
            <Activity
              className={`size-4${isCurating ? "animate-pulse" : ""}`}
            />
            {isCurating ? "Układam ekran…" : "Odśwież ekran"}
          </Button>
        </div>
        {curateError && (
          <p className="mb-3 text-xs text-rose-300">
            Nie udało się odświeżyć ekranu: {curateError}
          </p>
        )}
        {data?.ui_screen?.blocks.length ? (
          <div className="radio-block-list">
            {data.ui_screen.blocks.map((block, index) => (
              <DynamicBlock
                block={block}
                segments={data.segments}
                onSuggestedPrompt={onSuggestedPrompt}
                key={`${block.kind}-${index}`}
              />
            ))}
          </div>
        ) : (
          <p className="radio-empty-state">
            {error
              ? "Ekran dynamiczny jest niedostępny."
              : "Brak opublikowanych bloków. Widok uaktualni się po analizie radia."}
          </p>
        )}
      </section>
    </div>
  );
}
