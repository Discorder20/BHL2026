import { getRadioApiUrl } from "../_upstream";

export async function POST(request: Request) {
  try {
    const body = await request.text();
    if (body.length > 4096) {
      return Response.json(
        { error: "Request body is too large" },
        { status: 413 },
      );
    }
    const upstream = await fetch(getRadioApiUrl("/radio/start"), {
      method: "POST",
      cache: "no-store",
      headers: { "content-type": "application/json" },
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
      { error: "Radio listener service is unavailable", detail },
      { status: 503 },
    );
  }
}
