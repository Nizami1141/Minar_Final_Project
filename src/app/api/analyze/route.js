import { NextResponse } from 'next/server';

// Thin server-side proxy to the FastAPI backend. The Gemini key lives only in the backend's
// environment; the browser talks to this route and never sees it.
const BACKEND_URL = process.env.BACKEND_URL || 'http://127.0.0.1:8000';

const isNum = (v) => typeof v === 'number' && Number.isFinite(v);

export async function POST(req) {
    let body;
    try {
        body = await req.json();
    }
    catch {
        return NextResponse.json({ error: 'Request body must be JSON.' }, { status: 400 });
    }
    const b = body?.bbox;
    if (!b || ![b.west, b.south, b.east, b.north].every(isNum)) {
        return NextResponse.json({ error: 'bbox {west, south, east, north} is required.' }, { status: 400 });
    }

    try {
        const res = await fetch(`${BACKEND_URL}/api/analyze`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ bbox: { west: b.west, south: b.south, east: b.east, north: b.north } }),
            signal: AbortSignal.timeout(45000),
            cache: 'no-store',
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            // FastAPI validation errors arrive as { detail: [{ msg }] } or { detail: "..." }
            const detail = Array.isArray(data.detail)
                ? data.detail.map((d) => String(d.msg).replace(/^Value error, /, '')).join('; ')
                : data.detail;
            return NextResponse.json({ error: detail || 'Analysis failed.' }, { status: res.status });
        }
        return NextResponse.json(data);
    }
    catch (error) {
        console.error('Backend unreachable:', error);
        return NextResponse.json(
            { error: 'Analysis service is offline. Start the backend (see README) and try again.' },
            { status: 503 },
        );
    }
}
