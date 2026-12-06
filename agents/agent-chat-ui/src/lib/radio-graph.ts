export type RadioGraphPhase = "capture" | "transcribe" | "analyze" | "publish";

const graphPhaseByNode: Record<string, RadioGraphPhase> = {
  capture: "capture",
  transcribe: "transcribe",
  summarize: "analyze",
  save_notes: "analyze",
  save_events: "analyze",
  curate_ui: "publish",
  approve: "publish",
  speak: "publish",
};

export function getRadioGraphPhase(
  activeNode: string | null,
): RadioGraphPhase | null {
  return activeNode ? (graphPhaseByNode[activeNode] ?? null) : null;
}
