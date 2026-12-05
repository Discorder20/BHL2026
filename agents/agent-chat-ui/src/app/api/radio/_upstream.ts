const radioApiBase = process.env.RADIO_AGENT_API_URL ?? "http://127.0.0.1:2025";

export function getRadioApiUrl(
  path:
    | "/radio/feed"
    | "/radio/ui/curate"
    | "/radio/media"
    | "/radio/sources"
    | "/radio/audio"
    | "/radio/start"
    | "/radio/stop",
): URL {
  return new URL(path, radioApiBase);
}
