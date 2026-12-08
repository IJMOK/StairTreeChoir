"""The web service.

Phone (LAN, X-Shared-Secret header):
  POST /api/message            {source, sender, text} -> {id, status, reply, speak}
  POST /api/message/{id}/audio the WAV the phone made of `speak` (Google TTS), raw body
  GET  /api/audio-needed       approved messages still without a voice -> [{id, lines: [{n, character,
                               text, sid, speed}]}], the scene's lines still to record (the phone polls)
  POST /api/message/{id}/line/{n}  one line's WAV (Kokoro on the phone); the last one makes the
                               message's WAV and .fseq (scene.py)
  GET  /api/message/{id}/audio|sequence   download the WAV or rendered .fseq (checking on a PC)
Anyone:
  GET  /health
Review page (Home Assistant ingress only; admin_from in the config):
  GET  /                       the queue, approve/reject, auto-approve on/off
  POST /review/{id}            form field action=approve|reject
  POST /settings               form field auto_approve=1|0

Run locally: python -m uvicorn --factory viewer_messages.app:create_app --port 8099
"""

from __future__ import annotations

import hmac
import threading
import html
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from . import notify, render, scene
from .config import Config
from .fpp import FPP
from .intake import handle, in_show_hours
from .moderation import Moderator, make_moderator
from .voice_gemini import GeminiVoice, VoiceUnavailable, find_line, line_file
from .playback import Player, names
from .store import Store, utcnow

log = logging.getLogger("viewer_messages")
MAX_WAV_BYTES = 5 * 1024 * 1024   # ~2 min of 22 kHz mono; a 120-character message is ~10 s


class Incoming(BaseModel):
    source: str = Field(pattern=r"^(whatsapp|sms|web)$")
    sender: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=2000)


def create_app(cfg: Config | None = None, store: Store | None = None,
               moderator: Moderator | None = None, audio_dir: Path | None = None,
               voice: GeminiVoice | None = None) -> FastAPI:
    cfg = cfg or Config.load()
    if not logging.getLogger().handlers:      # uvicorn sets up only its own loggers: show ours (info and up)
        logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s: %(message)s")
    store = store or Store(cfg.db_path)
    moderator = moderator or make_moderator(cfg)
    if audio_dir is None and cfg.db_path != ":memory:":
        audio_dir = Path(cfg.db_path).parent / "audio"
    cast = scene.load_cast()
    if voice is None and cfg.gemini_voices and cfg.gemini_api_key:
        voice = GeminiVoice(cfg.gemini_api_key)
    own_lines = Path(cfg.db_path).parent / "gemini-lines" if cfg.db_path != ":memory:" else None
    gemini_busy: set[int] = set()      # being voiced by Gemini now: not offered to the phone
    gemini_tried: set[int] = set()     # tried (done or failed): the phone does the rest
    player = Player(cfg, store, FPP(cfg.fpp_host, cfg.fpp_password), audio_dir) if audio_dir else None

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if cfg.fpp_enabled and player:
            log.info("FPP playback ON (%s)", cfg.fpp_host)
            player.start()
        else:
            log.info("FPP playback off")
        yield
        if player:
            player.stop()

    app = FastAPI(title="Stair Tree Choir messages", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)

    def phone_only(x_shared_secret: str = Header(default="")) -> None:
        if not cfg.shared_secret or not hmac.compare_digest(x_shared_secret, cfg.shared_secret):
            raise HTTPException(status_code=401, detail="bad secret")

    def admin_only(request: Request) -> None:
        host = request.client.host if request.client else ""
        if host not in cfg.admin_from:
            raise HTTPException(status_code=403, detail="open this page from Home Assistant")

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "show_hours": in_show_hours(cfg, utcnow()),
                "waiting": store.count_status("approved"), "held": store.count_status("pending"),
                "fpp_playback": cfg.fpp_enabled,
                "in_flight": player.inflight.msg_id if player and player.inflight else None}

    @app.post("/api/message", dependencies=[Depends(phone_only)])
    def message(msg: Incoming) -> dict:
        out = handle(cfg, store, moderator, source=msg.source, sender=msg.sender, text=msg.text)
        if out.status == "pending" and out.id is not None:
            notify.held(cfg.notify_service, out.id, store.get(out.id)["text"], out.reason)
        log.info("message %s from %s: %s (%s)", out.id, msg.source, out.status, out.reason)  # no sender, no text
        if out.status == "approved" and out.id is not None:
            start_gemini(out.id)
        return {"id": out.id, "status": out.status, "reply": out.reply, "speak": out.speak}

    @app.post("/api/message/{msg_id}/audio", dependencies=[Depends(phone_only)])
    async def audio(msg_id: int, request: Request) -> dict:
        row = store.get(msg_id)
        if row is None or row["status"] != "approved":
            raise HTTPException(status_code=409, detail="not an approved message")
        body = await request.body()
        if len(body) > MAX_WAV_BYTES or body[:4] != b"RIFF" or body[8:12] != b"WAVE":
            raise HTTPException(status_code=400, detail="expected a WAV file under 5 MB")
        if audio_dir is None:
            return {"ok": True}
        audio_dir.mkdir(parents=True, exist_ok=True)
        wav = audio_dir / f"{msg_id}.wav"
        wav.write_bytes(body)
        try:
            ms = render.render(row["text"], wav, audio_dir / f"{msg_id}.fseq", names(msg_id)[2], seed=msg_id)
        except Exception as e:
            log.error("render of message %s failed: %s", msg_id, e)
            raise HTTPException(status_code=422, detail="couldn't read that WAV")
        log.info("audio for message %s: %d bytes, sequence %.1f s", msg_id, len(body), ms / 1000)
        return {"ok": True, "seconds": ms / 1000}

    def line_wav(msg_id: int, n: int) -> Path:
        return audio_dir / f"{msg_id}.line{n}.wav"

    @app.get("/api/audio-needed", dependencies=[Depends(phone_only)])
    def audio_needed() -> list[dict]:
        """Approved messages with no voice yet: the scene lines the phone still has to record."""
        if audio_dir is None:
            return []
        out = []
        for r in store.db.execute("SELECT id, text FROM messages WHERE status = 'approved' ORDER BY id LIMIT 20"):
            if (audio_dir / f"{r['id']}.wav").exists() or r["id"] in gemini_busy:
                continue
            todo = [ln for ln in scene.lines(r["id"], r["text"], cast) if not line_wav(r["id"], ln["n"]).exists()]
            out.append({"id": r["id"], "lines": todo})
        return out[:3]

    @app.post("/api/message/{msg_id}/line/{n}", dependencies=[Depends(phone_only)])
    async def line_audio(msg_id: int, n: int, request: Request) -> dict:
        row = store.get(msg_id)
        if row is None or row["status"] != "approved" or audio_dir is None:
            raise HTTPException(status_code=409, detail="not an approved message")
        script = scene.lines(msg_id, row["text"], cast)
        if not 0 <= n < len(script):
            raise HTTPException(status_code=404, detail="no such line")
        body = await request.body()
        if len(body) > MAX_WAV_BYTES or body[:4] != b"RIFF" or body[8:12] != b"WAVE":
            raise HTTPException(status_code=400, detail="expected a WAV file under 5 MB")
        audio_dir.mkdir(parents=True, exist_ok=True)
        line_wav(msg_id, n).write_bytes(body)
        paths = [line_wav(msg_id, ln["n"]) for ln in script]
        if not all(p.exists() for p in paths):
            return {"ok": True, "complete": False}
        try:
            ms = finish_scene(msg_id, script, paths, pitched=True, by="phone (Kokoro)")
        except Exception:
            line_wav(msg_id, n).unlink(missing_ok=True)
            raise HTTPException(status_code=422, detail="couldn't read that WAV")
        return {"ok": True, "complete": True, "seconds": ms / 1000}

    def finish_scene(msg_id: int, script: list[dict], paths: list[Path], pitched: bool, by: str) -> int:
        """Join the line WAVs into the scene and render its sequence; tidy the pieces away."""
        wav, seq = audio_dir / f"{msg_id}.wav", audio_dir / f"{msg_id}.fseq"
        try:
            tracks = scene.assemble(script, paths, wav, cast, render.LEAD_IN_MS, render.STEP_MS, render.SLOTS,
                                    pitched=pitched)
            ms = render.render_tracks(tracks, seq, names(msg_id)[2], seed=msg_id)
        except Exception as e:
            log.error("scene for message %s failed: %s", msg_id, e)
            wav.unlink(missing_ok=True)
            raise
        for p in paths:
            p.unlink(missing_ok=True)
        log.info("scene for message %s by %s: %d lines, sequence %.1f s", msg_id, by, len(script), ms / 1000)
        return ms

    def start_gemini(msg_id: int) -> threading.Thread | None:
        """Voice an approved message's scene with Gemini on a thread; the phone does it if this can't."""
        if voice is None or audio_dir is None or msg_id in gemini_tried or not voice.available():
            return None
        gemini_busy.add(msg_id)          # before returning, so the phone's next poll skips it
        t = threading.Thread(target=voice_with_gemini, args=(msg_id,), name=f"gemini-{msg_id}", daemon=True)
        t.start()
        return t

    def voice_with_gemini(msg_id: int) -> None:
        row = store.get(msg_id)
        try:
            if row is None or row["status"] != "approved":
                return
            script = scene.lines(msg_id, row["text"], cast)
            if not all(cast[ln["character"]].gemini_voice for ln in script):
                raise VoiceUnavailable("a character has no Gemini voice")
            audio_dir.mkdir(parents=True, exist_ok=True)
            paths, live = [], 0
            for ln in script:
                v = cast[ln["character"]]
                out = line_wav(msg_id, ln["n"])
                kept = None if ln["n"] == 1 else find_line(ln["character"], ln["text"], own_lines)
                if kept:
                    out.write_bytes(kept.read_bytes())
                else:
                    wav = voice.speak(ln["text"], v.gemini_voice, v.gemini_style)
                    live += 1
                    out.write_bytes(wav)
                    if ln["n"] != 1 and own_lines is not None:      # a fixed line: keep it for next time
                        own_lines.mkdir(parents=True, exist_ok=True)
                        (own_lines / line_file(ln["character"], ln["text"])).write_bytes(wav)
                paths.append(out)
            finish_scene(msg_id, script, paths, pitched=False, by=f"Gemini ({live} voiced live)")
        except VoiceUnavailable as e:
            log.info("message %s: Gemini can't voice it (%s), the phone will (Kokoro)", msg_id, e)
            for ln in scene.lines(msg_id, row["text"], cast) if row else []:
                line_wav(msg_id, ln["n"]).unlink(missing_ok=True)
        except Exception as e:
            log.error("message %s: Gemini voicing failed: %s", msg_id, e)
            for ln in scene.lines(msg_id, row["text"], cast) if row else []:
                line_wav(msg_id, ln["n"]).unlink(missing_ok=True)
        finally:
            gemini_tried.add(msg_id)
            gemini_busy.discard(msg_id)

    app.state.start_gemini = start_gemini      # for the tests

    @app.get("/api/message/{msg_id}/{kind}", dependencies=[Depends(phone_only)])
    def download(msg_id: int, kind: str) -> FileResponse:
        """The WAV the phone made, or the rendered sequence, for checking on a PC."""
        ext = {"audio": "wav", "sequence": "fseq"}.get(kind)
        path = audio_dir / f"{msg_id}.{ext}" if audio_dir and ext else None
        if path is None or not path.exists():
            raise HTTPException(status_code=404)
        return FileResponse(path, filename=names(msg_id)[2 if ext == "wav" else 1])

    @app.get("/", response_class=HTMLResponse, dependencies=[Depends(admin_only)])
    def review() -> str:
        auto = store.get_setting("auto_approve", "1" if cfg.auto_approve else "0") == "1"
        rows = []
        for r in store.recent(150):
            buttons = ""
            if r["status"] in ("pending", "approved"):  # not "playing": FPP already has it
                buttons += f'<button name="action" value="reject">Reject</button>'
            if r["status"] in ("pending", "rejected"):
                buttons += f'<button name="action" value="approve">Approve</button>'
            rows.append(
                f'<tr class="{r["status"]}"><td>{r["id"]}</td><td>{html.escape(r["received_at"][11:16])}</td>'
                f'<td>{html.escape(r["source"])}</td><td>{html.escape(r["text"])}'
                + (f'<div class="raw">sent: {html.escape(r["raw"])}</div>' if r["raw"].strip() != r["text"] else "")
                + f'</td><td>{r["status"]}</td><td>{html.escape(r["decided_by"])}: {html.escape(r["reason"])}</td>'
                f'<td><form method="post" action="review/{r["id"]}">{buttons}</form></td></tr>')
        return PAGE.format(
            auto="on" if auto else "off", flip="0" if auto else "1",
            flip_label="Hold every message for me" if auto else "Auto-approve after the filters",
            held=store.count_status("pending"), waiting=store.count_status("approved"),
            rows="\n".join(rows) or '<tr><td colspan="7">No messages yet.</td></tr>')

    @app.post("/review/{msg_id}", dependencies=[Depends(admin_only)])
    def decide(msg_id: int, action: str = Form(...)) -> RedirectResponse:
        if action not in ("approve", "reject"):
            raise HTTPException(status_code=400)
        if not store.set_status(msg_id, "approved" if action == "approve" else "rejected", "by hand", "rob"):
            raise HTTPException(status_code=404)
        if action == "approve":
            start_gemini(msg_id)
        return RedirectResponse("../", status_code=303)

    @app.post("/settings", dependencies=[Depends(admin_only)])
    def settings(auto_approve: str = Form(...)) -> RedirectResponse:
        store.set_setting("auto_approve", "1" if auto_approve == "1" else "0")
        return RedirectResponse("./", status_code=303)

    return app


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tree messages</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 1rem; color: #1b1b1b; }}
table {{ border-collapse: collapse; width: 100%; }}
td, th {{ border-bottom: 1px solid #ddd; padding: .4rem; text-align: left; vertical-align: top; }}
tr.rejected td {{ color: #888; }} tr.pending td {{ background: #fff6d6; }} tr.approved td {{ background: #e8f6ea; }}
.raw {{ font-size: .8em; color: #777; }} button {{ margin-right: .3rem; }}
</style></head><body>
<h1>Tree messages</h1>
<p>Auto-approve is <b>{auto}</b>. Held for you: <b>{held}</b>. Waiting to be spoken: <b>{waiting}</b>.</p>
<form method="post" action="settings"><input type="hidden" name="auto_approve" value="{flip}">
<button>{flip_label}</button></form>
<table><tr><th>#</th><th>UTC</th><th>From</th><th>Message</th><th>Status</th><th>Why</th><th></th></tr>
{rows}
</table></body></html>"""
