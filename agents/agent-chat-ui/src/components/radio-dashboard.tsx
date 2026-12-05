"use client";

import {
  Activity,
  AudioLines,
  MessageSquareText,
  Radio,
  TriangleAlert,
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

type TranscriptSegment = {
  id: number;
  ts: number;
  text: string;
};

type RadioEvent = {
  id: number;
  last_ts: number;
  event_type: string;
  location: string | null;
  urgency: number;
  description: string;
  verified: boolean | number;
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

type RadioRecording = {
  name: string;
  label: string;
};

type RadioDashboardData = {
  generated_at: number;
  events: RadioEvent[];
  segments: TranscriptSegment[];
  progress: {
    active: boolean;
    complete: boolean;
    node: string | null;
    stage: string;
    decision: string;
  };
  source: string;
  audio_available: boolean;
  ui_screen: DynamicScreen | null;
  listener?: {
    active: boolean;
    source: string;
    started_at: number | null;
    error: string | null;
  };
};

const graphNodes = [
  { id: "capture", label: "Odbiór audio", x: 138, y: 14, w: 74, h: 27 },
  { id: "transcribe", label: "Transkrypcja", x: 112, y: 63, w: 126, h: 27 },
  { id: "summarize", label: "Podsumowanie", x: 130, y: 147, w: 90, h: 27 },
  { id: "save_notes", label: "Zapis notatek", x: 125, y: 185, w: 100, h: 27 },
  { id: "save_events", label: "Zapis zdarzeń", x: 125, y: 223, w: 100, h: 27 },
  { id: "curate_ui", label: "Wybór widoku", x: 125, y: 261, w: 100, h: 27 },
  { id: "approve", label: "Zgoda operatora", x: 130, y: 299, w: 90, h: 27 },
  { id: "speak", label: "Odczyt TTS", x: 138, y: 337, w: 74, h: 27 },
];

const graphOrder = graphNodes.map(({ id }) => id);

function FlowNode({
  id,
  activeNode,
  complete,
}: {
  id: string;
  activeNode: string | null;
  complete: boolean;
}) {
  const node = graphNodes.find((item) => item.id === id);
  if (!node) return null;
  const current = activeNode === id;
  const past =
    complete ||
    (activeNode !== null &&
      graphOrder.indexOf(id) < graphOrder.indexOf(activeNode));
  return (
    <g
      className={[
        "radio-flow-node",
        current && "is-current",
        !current && past && "is-past",
      ]
        .filter(Boolean)
        .join(" ")}
      aria-current={current ? "step" : undefined}
    >
      <rect
        x={node.x}
        y={node.y}
        width={node.w}
        height={node.h}
        rx="9"
      />
      <circle
        cx={node.x + 14}
        cy={node.y + node.h / 2}
        r="4"
      />
      <text
        x={node.x + 25}
        y={node.y + node.h / 2 + 4}
      >
        {node.label}
      </text>
      <title>{id}</title>
    </g>
  );
}

function FlowGraph({
  activeNode,
  complete,
}: {
  activeNode: string | null;
  complete: boolean;
}) {
  return (
    <div className="radio-flow-graph">
      <svg
        viewBox="0 0 430 400"
        role="img"
        aria-label="Graf LangGraph: odbiór audio, transkrypcja, warunek, podsumowanie, zapis notatek i zdarzeń, wybór widoku, zgoda, odczyt i powrót lub koniec."
      >
        <g transform="translate(40 0) scale(1 0.8)">
          <defs>
            <marker
              id="radio-arrow"
              markerWidth="7"
              markerHeight="7"
              refX="5"
              refY="3.5"
              orient="auto"
            >
              <path d="M0 0 L6 3.5 L0 7" />
            </marker>
          </defs>
          <g className="radio-flow-edges">
            <path
              d="M175 2 V14"
              markerEnd="url(#radio-arrow)"
            />
            <path
              d="M175 41 V63"
              markerEnd="url(#radio-arrow)"
            />
            <path
              d="M157 108 H48 V27 H138"
              markerEnd="url(#radio-arrow)"
            />
            <path
              d="M175 126 V147"
              markerEnd="url(#radio-arrow)"
            />
            <path
              d="M193 108 H306 V463 H212"
              markerEnd="url(#radio-arrow)"
            />
            <path
              d="M175 174 V185"
              markerEnd="url(#radio-arrow)"
            />
            <path
              d="M175 212 V223"
              markerEnd="url(#radio-arrow)"
            />
            <path
              d="M175 250 V261"
              markerEnd="url(#radio-arrow)"
            />
            <path
              d="M175 288 V299"
              markerEnd="url(#radio-arrow)"
            />
            <path
              d="M175 326 V337"
              markerEnd="url(#radio-arrow)"
            />
            <path
              d="M175 364 V378"
              markerEnd="url(#radio-arrow)"
            />
            <path
              d="M193 396 H212 V463"
              markerEnd="url(#radio-arrow)"
            />
            <path
              d="M157 396 H32 V27 H138"
              markerEnd="url(#radio-arrow)"
            />
            <text
              x="54"
              y="103"
            >
              okno trwa
            </text>
            <text
              x="184"
              y="139"
            >
              interwał lub EOF + tekst
            </text>
            <text
              x="225"
              y="101"
            >
              EOF bez tekstu
            </text>
            <text
              x="219"
              y="388"
            >
              EOF
            </text>
            <text
              x="39"
              y="414"
            >
              źródło live · następna porcja
            </text>
          </g>
          <FlowNode
            id="capture"
            activeNode={activeNode}
            complete={complete}
          />
          <FlowNode
            id="transcribe"
            activeNode={activeNode}
            complete={complete}
          />
          <FlowNode
            id="summarize"
            activeNode={activeNode}
            complete={complete}
          />
          <FlowNode
            id="save_notes"
            activeNode={activeNode}
            complete={complete}
          />
          <FlowNode
            id="save_events"
            activeNode={activeNode}
            complete={complete}
          />
          <FlowNode
            id="curate_ui"
            activeNode={activeNode}
            complete={complete}
          />
          <FlowNode
            id="approve"
            activeNode={activeNode}
            complete={complete}
          />
          <FlowNode
            id="speak"
            activeNode={activeNode}
            complete={complete}
          />
          <g className="radio-flow-condition">
            <polygon points="175,90 193,108 175,126 157,108" />
            <text
              x="175"
              y="111"
            >
              okno?
            </text>
          </g>
          <g className="radio-flow-condition">
            <polygon points="175,378 193,396 175,414 157,396" />
            <text
              x="175"
              y="399"
            >
              EOF?
            </text>
          </g>
          <g className={`radio-flow-end${complete ? " is-done" : ""}`}>
            <rect
              x="138"
              y="450"
              width="74"
              height="27"
              rx="9"
            />
            <text
              x="175"
              y="468"
            >
              Koniec
            </text>
          </g>
        </g>
      </svg>
      <div className="radio-flow-legend">
        <span>
          <i className="is-current" /> aktywny węzeł
        </span>
        <span>
          <i className="is-past" /> wykonany
        </span>
      </div>
    </div>
  );
}

function formatTime(timestamp: number): string {
  return new Intl.DateTimeFormat("pl-PL", {
    dateStyle: "short",
    timeStyle: "medium",
  }).format(new Date(timestamp * 1000));
}

function Waveform({ playing }: { playing: boolean }) {
  return (
    <div
      className={["radio-waveform", playing && "is-playing"]
        .filter(Boolean)
        .join(" ")}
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
  const [recordings, setRecordings] = useState<RadioRecording[]>([]);
  const [selectedRecording, setSelectedRecording] = useState("");
  const [isControllingListener, setIsControllingListener] = useState(false);
  const [listenerError, setListenerError] = useState<string | null>(null);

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

  useEffect(() => {
    let disposed = false;
    const loadRecordings = async () => {
      try {
        const response = await fetch("/api/radio/sources", {
          cache: "no-store",
        });
        const result = await response.json();
        if (!response.ok) {
          throw new Error(
            result.detail ?? result.error ?? `HTTP ${response.status}`,
          );
        }
        if (!disposed) {
          const available = result.recordings as RadioRecording[];
          setRecordings(available);
          setSelectedRecording(
            (current) => current || available[0]?.name || "",
          );
        }
      } catch (caught) {
        if (!disposed) {
          setListenerError(
            caught instanceof Error
              ? caught.message
              : "Nie udało się pobrać lokalnych nagrań.",
          );
        }
      }
    };

    void loadRecordings();
    return () => {
      disposed = true;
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

  const controlListener = async () => {
    setIsControllingListener(true);
    setListenerError(null);
    const isActive = data?.listener?.active ?? false;
    try {
      const response = await fetch(
        isActive ? "/api/radio/stop" : "/api/radio/start",
        {
          method: "POST",
          ...(isActive
            ? {}
            : {
                headers: { "content-type": "application/json" },
                body: JSON.stringify({ recording: selectedRecording }),
              }),
        },
      );
      const result = await response.json();
      if (!response.ok) {
        throw new Error(
          result.detail ?? result.error ?? `HTTP ${response.status}`,
        );
      }
      if (result.listener) {
        setData((current) =>
          current ? { ...current, listener: result.listener } : current,
        );
      }
    } catch (caught) {
      setListenerError(
        caught instanceof Error
          ? caught.message
          : "Nie udało się zmienić stanu nasłuchu.",
      );
    } finally {
      setIsControllingListener(false);
    }
  };

  const progress = data?.progress;
  const listenerActive = data?.listener?.active ?? false;
  const importantEvents = (data?.events ?? []).filter(
    (event) => event.urgency >= 4,
  );
  const hasCuratedAlert = data?.ui_screen?.blocks.some(
    (block) => block.kind === "hero_alert",
  );
  const status = error
    ? "Brak połączenia z bazą"
    : listenerActive || progress?.active
      ? "Radio Agent pracuje"
      : progress?.complete
        ? "Plik przetworzony do końca"
        : progress?.stage.includes("diagnostyczny")
          ? "Nasłuch nie został uruchomiony"
          : data
            ? "Oczekiwanie na uruchomienie nasłuchu"
            : "Łączenie z agentem";

  return (
    <div className="radio-dashboard">
      <div
        className={[
          "radio-overview-grid",
          !data?.audio_available && "radio-overview-grid-single",
        ]
          .filter(Boolean)
          .join(" ")}
      >
        <Card
          className={["radio-status-card", progress?.active && "is-active"]
            .filter(Boolean)
            .join(" ")}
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
                className={[
                  "radio-status-dot",
                  progress?.active && "is-active",
                  !progress?.active && progress?.complete && "is-done",
                ]
                  .filter(Boolean)
                  .join(" ")}
                aria-hidden="true"
              />
              <span aria-live="polite">{status}</span>
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-sm text-slate-400">
              {progress?.active || progress?.complete ? "Etap: " : "Stan: "}
              <span className="font-medium text-emerald-200">
                {progress?.active || progress?.complete
                  ? progress.stage
                  : listenerActive
                    ? "Nasłuch uruchomiony"
                    : status}
              </span>
            </p>
            <div className="radio-listener-controls">
              <label className="radio-recording-select">
                <span>Nagranie lokalne</span>
                <select
                  value={selectedRecording}
                  disabled={
                    listenerActive ||
                    isControllingListener ||
                    recordings.length === 0
                  }
                  onChange={(event) => setSelectedRecording(event.target.value)}
                >
                  {recordings.length ? (
                    recordings.map((recording) => (
                      <option
                        key={recording.name}
                        value={recording.name}
                      >
                        {recording.label}
                      </option>
                    ))
                  ) : (
                    <option value="">Brak lokalnych nagrań</option>
                  )}
                </select>
              </label>
              <div className="radio-listener-action">
                <span className={listenerActive ? "is-active" : ""}>
                  {listenerActive
                    ? `Nasłuch trwa · ${data?.listener?.source ?? ""}`
                    : "Nasłuch zatrzymany"}
                </span>
                <Button
                  className={[
                    "radio-listener-button",
                    listenerActive && "is-active",
                  ]
                    .filter(Boolean)
                    .join(" ")}
                  variant="outline"
                  disabled={
                    isControllingListener ||
                    (!listenerActive && !selectedRecording)
                  }
                  onClick={() => void controlListener()}
                >
                  <Radio
                    className="size-4"
                    aria-hidden="true"
                  />
                  {isControllingListener
                    ? "Zmieniam…"
                    : listenerActive
                      ? "Zatrzymaj"
                      : "Uruchom nasłuch"}
                </Button>
              </div>
              {listenerError && (
                <p className="radio-listener-error">{listenerError}</p>
              )}
              {data?.listener?.error && (
                <p className="radio-listener-error">
                  Błąd agenta: {data.listener.error}
                </p>
              )}
            </div>
            <FlowGraph
              activeNode={progress?.active ? progress.node : null}
              complete={progress?.complete ?? false}
            />
            {error && (
              <p className="mt-3 text-xs text-rose-300">
                Nie można odczytać danych: {error}
              </p>
            )}
            {data?.source && (
              <p className="mt-3 truncate text-xs text-slate-500">
                Źródło: {data.source}
              </p>
            )}
          </CardContent>
        </Card>

        {data?.audio_available && (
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
                  className={["radio-audio-badge", playing && "is-playing"]
                    .filter(Boolean)
                    .join(" ")}
                >
                  {playing ? "ODTWARZANIE" : "AUDIO"}
                </span>
              </CardTitle>
              <CardDescription className="truncate text-xs text-slate-400">
                Nagranie lokalne · możesz odsłuchać
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Waveform playing={playing} />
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
            </CardContent>
          </Card>
        )}
      </div>

      <section
        className="radio-dynamic-screen"
        aria-live="polite"
      >
        <div className="radio-section-heading">
          <div>
            <h2>{data?.ui_screen?.headline ?? "Ekran radia"}</h2>
            {data?.ui_screen?.rationale && (
              <p className="mt-1 max-w-2xl text-xs text-slate-500">
                {data.ui_screen.rationale}
              </p>
            )}
          </div>
          <Button
            className="radio-curate-button"
            variant="outline"
            disabled={isCurating || !!error || !data}
            onClick={() => void curateUi()}
          >
            <Activity
              className={["size-4", isCurating && "animate-pulse"]
                .filter(Boolean)
                .join(" ")}
            />
            {isCurating ? "Układam ekran…" : "Odśwież ekran"}
          </Button>
        </div>
        {curateError && (
          <p className="mb-3 text-xs text-rose-300">
            Nie udało się odświeżyć ekranu: {curateError}
          </p>
        )}
        {data &&
        (data.ui_screen?.blocks.length || importantEvents.length > 0) ? (
          <div className="radio-block-list">
            {!hasCuratedAlert &&
              importantEvents.slice(0, 3).map((event) => (
                <Card
                  className={`radio-dynamic-card radio-hero-alert ${event.urgency === 5 ? "urgent" : "warning"}`}
                  key={`event-${event.id}`}
                >
                  <CardContent className="p-5">
                    <p className="radio-eyebrow">
                      <TriangleAlert
                        className="size-4"
                        aria-hidden="true"
                      />
                      Pilne zdarzenie · ważność {event.urgency}/5
                    </p>
                    <h3 className="mt-2 text-lg font-semibold text-white">
                      {event.event_type}
                      {event.location ? ` · ${event.location}` : ""}
                    </h3>
                    <p className="mt-2 text-sm leading-6 text-slate-200">
                      {event.description}
                    </p>
                    {!event.verified && (
                      <p className="mt-2 text-xs text-amber-200">
                        Niepotwierdzone w transkrypcji
                      </p>
                    )}
                  </CardContent>
                </Card>
              ))}
            {data.ui_screen?.blocks.map((block, index) => (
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
              ? "Nie można pobrać ważnych informacji z radia."
              : "Czekam na ważne informacje z audycji."}
          </p>
        )}
      </section>
    </div>
  );
}
