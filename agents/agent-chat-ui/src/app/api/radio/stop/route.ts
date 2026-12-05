import { getRadioApiUrl } from "../_upstream";

export async function POST() {
  try {
    const upstream = await fetch(getRadioApiUrl("/radio/stop"), {
      method: "POST",
      cache: "no-store",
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
      { error: "Radio listener service is unavailable", detail },
      { status: 503 },
    );
  }
}
