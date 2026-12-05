import { getRadioApiUrl } from "../_upstream";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const upstream = await fetch(getRadioApiUrl("/radio/sources"), {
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
      { error: "Radio source service is unavailable", detail },
      { status: 503 },
    );
  }
}
