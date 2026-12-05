import { getRadioApiUrl } from "../_upstream";

const MAX_AUDIO_CHUNK_BYTES = 1_048_576;

export async function POST(request: Request) {
  try {
    const body = await request.arrayBuffer();
    if (body.byteLength > MAX_AUDIO_CHUNK_BYTES) {
      return Response.json(
        { error: "Audio chunk is too large" },
        { status: 413 },
      );
    }
    const contentType = request.headers.get("content-type") ?? "";
    const upstream = await fetch(getRadioApiUrl("/radio/audio"), {
      method: "POST",
      cache: "no-store",
      headers: { "content-type": contentType },
      body,
    });
    return new Response(upstream.body, {
      status: upstream.status,
      headers: {
        "content-type":
          upstream.headers.get("content-type") ?? "application/json",
        "cache-control": "no-store",
      },
    });
  } catch (error) {
    const detail =
      error instanceof Error ? error.message : "Unknown connection error";
    return Response.json(
      { error: "Radio microphone service is unavailable", detail },
      { status: 503 },
    );
  }
}
