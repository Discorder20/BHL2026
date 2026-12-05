import { getRadioApiUrl } from "../_upstream";

export async function GET(request: Request) {
  try {
    const range = request.headers.get("range");
    const upstream = await fetch(getRadioApiUrl("/radio/media"), {
      cache: "no-store",
      headers: range ? { range } : undefined,
    });
    const headers = new Headers({ "cache-control": "no-store" });
    for (const name of [
      "accept-ranges",
      "content-length",
      "content-range",
      "content-type",
    ]) {
      const value = upstream.headers.get(name);
      if (value) headers.set(name, value);
    }
    return new Response(upstream.body, {
      status: upstream.status,
      headers,
    });
  } catch (error) {
    const detail =
      error instanceof Error ? error.message : "Unknown connection error";
    return Response.json(
      { error: "Radio media service is unavailable", detail },
      { status: 503 },
    );
  }
}
