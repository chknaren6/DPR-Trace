#!/usr/bin/env python3
"""Record demo.mp4 — a real screen capture of the web console.

Drives headless Chrome through the console's live views via the DevTools
Protocol (scrolling, expanding findings, fix previews) while capturing
Page.startScreencast frames, then assembles an H.264 MP4 with ffmpeg:
PIL-rendered title cards in the console's own design language plus
per-scene caption overlays.

Requires: google-chrome, ffmpeg, Pillow, websockets.
The console must be serving the target run: uvicorn dpr_trace.server:app

Usage:  python scripts/record_demo.py [--out submission_assets/demo.mp4]
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets
from PIL import Image, ImageDraw, ImageFont

CHROME = "google-chrome"
BASE = "http://127.0.0.1:8000"
W, H, FPS = 1500, 950, 30
FINDING_PUP = "finding_9df584bcfcf24371a7a0284d8830934b"
FINDING_BOQ = "finding_d7d657016f1c4803b16fa2b4e88dbc25"

INK, MUTED, FAINT = (232, 237, 233), (143, 155, 147), (93, 106, 99)
BG, PANEL, ACC, PASS_C, FIND_C = (10, 13, 12), (18, 23, 21), (217, 168, 82), (62, 191, 124), (224, 112, 59)
MONO = "/usr/share/fonts/jetbrains-mono-fonts/JetBrainsMono-Regular.otf"
MONO_B = "/usr/share/fonts/jetbrains-mono-fonts/JetBrainsMono-Bold.otf"

SCROLL_JS = """async (dy, ms) => {
  const t0 = performance.now();
  const y0 = window.scrollY;
  await new Promise(r => {
    const step = t => {
      const k = Math.min(1, (t - t0) / ms);
      const e = k < .5 ? 2 * k * k : 1 - ((-2 * k + 2) ** 2) / 2;
      window.scrollTo(0, y0 + dy * e);
      k < 1 ? requestAnimationFrame(step) : r();
    };
    requestAnimationFrame(step);
  });
}"""

# (scene caption, [ (js|None, hold_seconds) ... ]) — js runs async via awaitPromise
BEATS = [
    ("dashboard", f"{BASE}/#/dashboard", [
        (None, 2.4),
        (f"({SCROLL_JS})(1300, 5200)", 5.6),
        ("document.querySelector('.fcard .head')?.click()", 0.9),
        (f"({SCROLL_JS})(700, 4200)", 4.6),
    ], "Dashboard — 150 checks / 138 pass / 12 findings · every finding cites its source rows"),
    ("finding_pup", f"{BASE}/#/findings?id={FINDING_PUP}", [
        (None, 2.2),
        (f"({SCROLL_JS})(800, 4600)", 5.0),
    ], "Internal contradiction — the report declares 11 PUP, its own detail rows list 12"),
    ("finding_boq", f"{BASE}/#/findings?id={FINDING_BOQ}", [
        (None, 2.0),
        (f"({SCROLL_JS})(800, 4400)", 4.8),
    ], "BOQ integrity — stated total off by 2 paise vs recomputed sum · integer-paise math"),
    ("deviation", f"{BASE}/#/deviation", [
        (None, 2.4),
        (f"({SCROLL_JS})(900, 4800)", 5.2),
        ("document.querySelector('details.exp summary')?.click()", 0.8),
        (f"({SCROLL_JS})(600, 3600)", 4.0),
    ], "Deviation intelligence — 3 systemic patterns cover 11 of 12 findings · verified LLM narration"),
    ("copilot", f"{BASE}/#/copilot?q=What%20is%20the%20BOQ%20stated-total%20error%3F", [
        (None, 7.5),
        (f"({SCROLL_JS})(500, 3600)", 4.0),
    ], "Copilot — citation-only answers; the verifier strips any claim not in evidence"),
    ("docs", f"{BASE}/docs.html", [
        (None, 2.0),
        (f"({SCROLL_JS})(1400, 6200)", 6.6),
    ], "Methodology — rule catalog, coverage accounting, reconciliation funnel, provenance"),
    ("export", f"{BASE}/#/export", [
        (None, 3.2),
        (f"({SCROLL_JS})(500, 3000)", 3.4),
    ], "Export — schema-validated JSON/PDF + demo proof pack for audit"),
]


def render_card(lines: list[tuple[str, tuple]], out: Path) -> None:
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W - 1, H - 1], outline=(34, 43, 38))
    d.line([90, H - 150, 200, H - 150], fill=ACC, width=3)
    y = 300
    for text, (size, font_path, color) in lines:
        f = ImageFont.truetype(font_path, size)
        d.text((90, y), text, font=f, fill=color)
        y += size + 26
    im.convert("RGB").save(out, quality=92)


async def record(out_path: Path, keep_frames: bool) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="dpr_demo_"))
    port = 9223
    chrome = subprocess.Popen(
        [CHROME, "--headless=new", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--window-size={W},{H}",
         f"--remote-debugging-port={port}", "--user-data-dir=" + str(tmp / "prof"),
         "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        ws_url = None
        for _ in range(60):
            try:
                ws_url = json.load(urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/json/version"))["webSocketDebuggerUrl"]
                break
            except Exception:
                time.sleep(0.25)
        if not ws_url:
            raise RuntimeError("chrome CDP did not come up")

        frames: list[tuple[float, bytes]] = []
        scene_marks: dict[str, tuple[float, float]] = {}

        async with websockets.connect(ws_url, max_size=64 * 1024 * 1024) as ws:
            mid = 0
            pending: dict[int, asyncio.Future] = {}

            async def send(method: str, params=None, session=None):
                nonlocal mid
                mid += 1
                msg = {"id": mid, "method": method, "params": params or {}}
                if session:
                    msg["sessionId"] = session
                fut = asyncio.get_event_loop().create_future()
                pending[mid] = fut
                await ws.send(json.dumps(msg))
                return await fut

            async def events():
                async for raw in ws:
                    m = json.loads(raw)
                    if "id" in m and m["id"] in pending:
                        pending.pop(m["id"]).set_result(m)
                    elif m.get("method") == "Page.screencastFrame":
                        p = m["params"]
                        frames.append((time.monotonic(),
                                       base64.b64decode(p["data"])))
                        await ws.send(json.dumps({
                            "id": 90000 + len(frames),
                            "method": "Page.screencastFrameAck",
                            "params": {"sessionId": p["sessionId"]},
                            "sessionId": m.get("sessionId"),
                        }))

            ev = asyncio.ensure_future(events())
            tgt = await send("Target.createTarget", {"url": "about:blank"})
            tid = tgt["result"]["targetId"]
            att = await send("Target.attachToTarget", {"targetId": tid, "flatten": True})
            sess = att["result"]["sessionId"]

            await send("Page.enable", session=sess)
            await send("Emulation.setDeviceMetricsOverride",
                       {"width": W, "height": H, "deviceScaleFactor": 1, "mobile": False},
                       session=sess)
            await send("Page.startScreencast",
                       {"format": "jpeg", "quality": 78, "maxWidth": W, "maxHeight": H,
                        "everyNthFrame": 1}, session=sess)

            async def js(expr: str):
                await send("Runtime.evaluate",
                           {"expression": expr, "awaitPromise": True, "returnByValue": True},
                           session=sess)

            for name, url, actions, _cap in BEATS:
                n0 = len(frames)
                # location.href handles every case: full load when the doc
                # differs, hashchange when only the fragment does — plus a
                # guarded router() belt for coalesced hashchange events.
                await js(f"location.href = {json.dumps(url)}")
                await js("typeof router === 'function' && router()")
                for expr, hold in actions:
                    if expr:
                        await js(expr)
                    await asyncio.sleep(hold)
                print(f"beat {name}: +{len(frames) - n0} frames "
                      f"(t={frames[-1][0] - frames[0][0]:.1f}s)" if frames else "none")
                # scene window: first frame captured after nav → last frame now
                start_ts = frames[n0][0] if len(frames) > n0 else (
                    frames[-1][0] if frames else 0.0)
                scene_marks[name] = (start_ts, frames[-1][0] if frames else start_ts)

            await send("Page.stopScreencast", session=sess)
            ev.cancel()

        print(f"captured {len(frames)} frames")
        if len(frames) < 30:
            raise RuntimeError("too few frames — screencast produced nothing")

        # ---- assemble -----------------------------------------------------
        # Emit one image per output tick through image2pipe — deterministic
        # CFR timeline, no reliance on concat-demuxer duration handling.
        base_ts = frames[0][0]
        rec_dur = frames[-1][0] - base_ts + 0.2
        TITLE_S, END_S = 3.2, 3.4
        total_s = TITLE_S + rec_dur + END_S

        end_card = tmp / "end.jpg"
        render_card([
            ("DPR TRACE", (15, MONO, FAINT)),
            ("150 checks  ·  138 pass  ·  12 findings cited", (30, MONO_B, INK)),
            ("100% seeded-defect recall · 100% precision · 9.7s / 138 pages", (18, MONO, MUTED)),
            ("every number reproducible from cited evidence", (16, MONO, ACC)),
        ], end_card)
        title_card = tmp / "title.jpg"
        render_card([
            ("DPR TRACE", (15, MONO, FAINT)),
            ("Evidence-linked DPR validation", (34, MONO_B, INK)),
            ("NH-753B · Main Report + Schedule B + cost estimate", (17, MONO, MUTED)),
            ("every result reproducible from cited source evidence", (16, MONO, ACC)),
        ], title_card)
        title_b, end_b = title_card.read_bytes(), end_card.read_bytes()

        # caption windows in output seconds
        draws = []
        for name, _url, _a, cap in BEATS:
            a, b = scene_marks.get(name, (None, None))
            if a is None or b - a < 0.5:
                continue
            txt = tmp / f"cap_{name}.txt"
            txt.write_text(cap)
            draws.append(
                f"drawtext=fontfile='{MONO}':textfile='{txt}':fontsize=21:"
                f"fontcolor=white:box=1:boxcolor=black@0.62:boxborderw=14:"
                f"x=300:y=h-64:enable='between(t,"
                f"{a - base_ts + TITLE_S:.3f},{b - base_ts + TITLE_S:.3f})'"
            )
        vf = f"scale={W}:{H}," + (",".join(draws) + "," if draws else "") + "format=yuv420p"

        out_path.parent.mkdir(parents=True, exist_ok=True)
        n_ticks = int(total_s * FPS)
        fi = 0
        with subprocess.Popen(
            ["ffmpeg", "-y", "-f", "mjpeg", "-framerate", str(FPS), "-i", "-",
             "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "21",
             "-movflags", "+faststart", str(out_path)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ) as ff:
            for n in range(n_ticks):
                t = n / FPS
                if t < TITLE_S:
                    blob = title_b
                elif t >= TITLE_S + rec_dur:
                    blob = end_b
                else:
                    ft = t - TITLE_S + base_ts
                    while fi + 1 < len(frames) and frames[fi + 1][0] <= ft:
                        fi += 1
                    blob = frames[fi][1]
                try:
                    ff.stdin.write(blob)
                except BrokenPipeError:
                    break
            ff.stdin.close()
            ff.wait()

        dur = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(out_path)], capture_output=True, text=True).stdout.strip()
        print(f"wrote {out_path} ({float(dur):.0f}s)")
        if keep_frames:
            keep = Path("submission_assets/_frames")
            keep.mkdir(exist_ok=True)
            for i, (_t, blob) in enumerate(frames):
                (keep / f"f{i:05d}.jpg").write_bytes(blob)
    finally:
        chrome.kill()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="submission_assets/demo.mp4")
    ap.add_argument("--keep-frames", action="store_true")
    args = ap.parse_args()
    asyncio.run(record(Path(args.out), args.keep_frames))
    return 0


if __name__ == "__main__":
    sys.exit(main())
