"use client";

import {
  Activity,
  AudioLines,
  PanelsTopLeft,
  Radio,
  TriangleAlert,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

export type TranscriptSegment = {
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

export type UIBlock = {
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

const CONFIGURED_STREAM_SOURCE = "__configured_stream__";
const MICROPHONE_SOURCE = "__microphone__";

type MicrophoneSession = {
  stream: MediaStream;
  recorder: MediaRecorder;
  pendingUploads: Promise<void>;
  uploadError: string | null;
};

async function stopMicrophoneCapture(
  session: MicrophoneSession,
): Promise<void> {
  try {
    if (session.recorder.state !== "inactive") {
      await new Promise<void>((resolve) => {
        session.recorder.addEventListener("stop", () => resolve(), {
          once: true,
        });
        session.recorder.stop();
      });
    }
    await session.pendingUploads;
  } finally {
    session.stream.getTracks().forEach((track) => track.stop());
  }
}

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
    microphone?: boolean;
    started_at: number | null;
    error: string | null;
  };
};

const graphNodes = [
  { id: "capture", label: "Odbiór strumienia", x: 75, y: 15, w: 210, h: 34 },
  { id: "transcribe", label: "Transkrypcja", x: 75, y: 72, w: 210, h: 34 },
  { id: "analyze", label: "Analiza i zapis", x: 75, y: 135, w: 210, h: 34 },
  { id: "publish", label: "Widok i komunikaty", x: 75, y: 198, w: 210, h: 34 },
];

const graphOrder = graphNodes.map(({ id }) => id);
const graphPhaseByNode: Record<string, string> = {
  capture: "capture",
  transcribe: "transcribe",
  summarize: "analyze",
  save_notes: "analyze",
  save_events: "analyze",
  curate_ui: "publish",
  approve: "publish",
  speak: "publish",
};

function FlowNode({
  id,
  activePhase,
  complete,
}: {
  id: string;
  activePhase: string | null;
  complete: boolean;
}) {
  const node = graphNodes.find((item) => item.id === id);
  if (!node) return null;
  const current = activePhase === id;
  const activeIndex = activePhase ? graphOrder.indexOf(activePhase) : -1;
  const past =
    complete || (activeIndex >= 0 && graphOrder.indexOf(id) < activeIndex);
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
  const activePhase = activeNode
    ? (graphPhaseByNode[activeNode] ?? null)
    : null;

  return (
    <div className="radio-flow-graph">
      <svg
        viewBox="0 0 400 250"
        role="img"
        aria-label="Graf procesu: odbiór strumienia, transkrypcja, analiza i zapis, widok i komunikaty."
      >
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
            d="M180 49 V70"
            markerEnd="url(#radio-arrow)"
          />
          <path
            d="M180 106 V133"
            markerEnd="url(#radio-arrow)"
          />
          <path
            d="M180 169 V196"
            markerEnd="url(#radio-arrow)"
          />
          <path
            d="M285 215 H340 V32 H288"
            markerEnd="url(#radio-arrow)"
          />
          <text
            x="354"
            y="130"
            transform="rotate(90 354 130)"
          >
            kolejna porcja
          </text>
        </g>
        {graphNodes.map((node) => (
          <FlowNode
            key={node.id}
            id={node.id}
            activePhase={activePhase}
            complete={complete}
          />
        ))}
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

export function DynamicBlock({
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
                      Zmień widok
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
            <h3>{block.title || "Zmień widok"}</h3>
          </div>
          <div className="radio-suggested-actions">
            {(block.prompts ?? []).map((prompt) => (
              <Button
                className="radio-suggested-button"
                key={prompt}
                variant="outline"
                onClick={() => onSuggestedPrompt(prompt)}
              >
                <PanelsTopLeft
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
  const [streamAvailable, setStreamAvailable] = useState(false);
  const [streamLabel, setStreamLabel] = useState("Strumień z RADIO_URL");
  const [selectedSource, setSelectedSource] = useState("");
  const [isControllingListener, setIsControllingListener] = useState(false);
  const [listenerError, setListenerError] = useState<string | null>(null);
  const microphoneSession = useRef<MicrophoneSession | null>(null);
  const shouldReleaseMicrophone =
    !!data?.listener && !data.listener.active && !!data.listener.microphone;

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
          const hasStream = result.stream_available === true;
          setRecordings(available);
          setStreamAvailable(hasStream);
          if (typeof result.stream_label === "string") {
            setStreamLabel(result.stream_label);
          }
          setSelectedSource(
            (current) =>
              current ||
              (hasStream
                ? CONFIGURED_STREAM_SOURCE
                : available[0]?.name || MICROPHONE_SOURCE),
          );
        }
      } catch (caught) {
        if (!disposed) {
          setListenerError(
            caught instanceof Error
              ? caught.message
              : "Nie udało się pobrać dostępnych źródeł radia.",
          );
        }
      }
    };

    void loadRecordings();
    return () => {
      disposed = true;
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
        } catch (caught) {
          captureError = caught;
        }
        const response = await fetch("/api/radio/stop", { method: "POST" });
        if (!response.ok) {
          throw new Error(
            `Nie udało się zatrzymać nasłuchu (${response.status})`,
          );
        }
        if (captureError) throw captureError;
      })().catch((caught: unknown) => {
        console.error("Błąd podczas zamykania nasłuchu mikrofonowego:", caught);
      });
    },
    [],
  );

  useEffect(() => {
    if (!shouldReleaseMicrophone) return;
    const session = microphoneSession.current;
    if (!session) return;
    microphoneSession.current = null;
    void stopMicrophoneCapture(session).catch((caught: unknown) => {
      console.error("Błąd podczas zamykania mikrofonu:", caught);
    });
  }, [shouldReleaseMicrophone]);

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
      if (isActive && data?.listener?.microphone) {
        const session = microphoneSession.current;
        microphoneSession.current = null;
        let uploadError: string | null = null;
        let captureError: unknown;
        if (session) {
          try {
            await stopMicrophoneCapture(session);
          } catch (caught) {
            captureError = caught;
          }
          uploadError = session.uploadError;
        }
        const response = await fetch("/api/radio/stop", { method: "POST" });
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
        if (uploadError) {
          throw new Error(
            `Nie udało się przesłać części audio: ${uploadError}`,
          );
        }
        if (captureError) throw captureError;
        return;
      }

      if (!isActive && selectedSource === MICROPHONE_SOURCE) {
        if (!navigator.mediaDevices?.getUserMedia) {
          throw new Error("Ta przeglądarka nie udostępnia mikrofonu.");
        }
        if (typeof MediaRecorder === "undefined") {
          throw new Error("Ta przeglądarka nie obsługuje nagrywania audio.");
        }
        const mimeType = ["audio/webm;codecs=opus", "audio/webm"].find(
          (candidate) => MediaRecorder.isTypeSupported(candidate),
        );
        if (!mimeType) {
          throw new Error("Przeglądarka nie obsługuje nagrywania audio WebM.");
        }
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
        });
        let listenerStarted = false;
        try {
          const response = await fetch("/api/radio/start", {
            method: "POST",
            headers: { "content-type": "application/json" },
            body: JSON.stringify({ microphone: true, mime_type: mimeType }),
          });
          const result = await response.json();
          if (!response.ok) {
            throw new Error(
              result.detail ?? result.error ?? `HTTP ${response.status}`,
            );
          }
          listenerStarted = true;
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
                if (!upload.ok) {
                  const detail = await upload.json();
                  throw new Error(
                    detail.detail ?? detail.error ?? `HTTP ${upload.status}`,
                  );
                }
              })
              .catch((caught: unknown) => {
                session.uploadError =
                  caught instanceof Error
                    ? caught.message
                    : "Nieznany błąd przesyłania audio.";
              });
          });
          microphoneSession.current = session;
          recorder.start(1000);
          if (result.listener) {
            setData((current) =>
              current ? { ...current, listener: result.listener } : current,
            );
          }
        } catch (caught) {
          microphoneSession.current = null;
          stream.getTracks().forEach((track) => track.stop());
          if (listenerStarted) {
            const stopResponse = await fetch("/api/radio/stop", {
              method: "POST",
            });
            if (!stopResponse.ok) {
              throw new Error(
                "Nie udało się uruchomić nagrywania ani zatrzymać agenta.",
              );
            }
          }
          throw caught;
        }
        return;
      }

      const response = await fetch(
        isActive ? "/api/radio/stop" : "/api/radio/start",
        {
          method: "POST",
          ...(isActive
            ? {}
            : {
                headers: { "content-type": "application/json" },
                body: JSON.stringify(
                  selectedSource === CONFIGURED_STREAM_SOURCE
                    ? { stream: true }
                    : { recording: selectedSource },
                ),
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
                <span>Źródło nasłuchu</span>
                <select
                  value={selectedSource}
                  disabled={listenerActive || isControllingListener}
                  onChange={(event) => setSelectedSource(event.target.value)}
                >
                  <option value={MICROPHONE_SOURCE}>Mikrofon urządzenia</option>
                  {streamAvailable && (
                    <option value={CONFIGURED_STREAM_SOURCE}>
                      {streamLabel}
                    </option>
                  )}
                  {recordings.length ? (
                    recordings.map((recording) => (
                      <option
                        key={recording.name}
                        value={recording.name}
                      >
                        {recording.label}
                      </option>
                    ))
                  ) : !streamAvailable ? (
                    <option value="">Brak skonfigurowanego źródła</option>
                  ) : null}
                </select>
              </label>
              {selectedSource === MICROPHONE_SOURCE && (
                <p className="text-sm text-slate-400">
                  Po uruchomieniu przeglądarka poprosi o dostęp do mikrofonu.
                  Audio będzie przesyłane do agenta do czasu zatrzymania.
                </p>
              )}
              {selectedSource !== MICROPHONE_SOURCE &&
                !streamAvailable &&
                recordings.length === 0 && (
                  <p className="text-sm text-slate-400">
                    Ustaw adres strumienia HTTP(S), RTMP lub Icecast w
                    RADIO_URL.
                  </p>
                )}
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
                    (!listenerActive && !selectedSource)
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
