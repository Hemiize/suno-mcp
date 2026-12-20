"""Suno MCP Server — uses your suno.com account via browser session."""

import atexit
import asyncio
import json
import os
import sys
from typing import Annotated, Any, Literal

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from .client import get_client, summarize_clip

load_dotenv()

mcp = FastMCP(
    "suno_mcp",
    instructions=(
        "Makes songs with the user's own suno.com account through their signed-in browser. "
        "Typical flow: suno_get_credits (each generation costs credits and makes 2 songs) -> "
        "suno_generate_song or suno_generate_from_description -> suno_wait_for_songs with the returned song_ids -> "
        "suno_download_song for each song worth keeping. suno_check_status is a one-shot status/lyrics lookup; "
        "suno_get_recent browses the library to find song IDs."
    ),
)

SongId = Annotated[str, Field(description="Suno song (clip) ID, a UUID such as '66171d14-c684-44fb-862a-1f01f2174466'.", min_length=8)]
SongIds = Annotated[
    list[SongId],
    Field(description="One or more song IDs, as returned in song_ids by the generate tools or in id by suno_get_recent.", min_length=1, max_length=20),
]

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)
SPEND = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True)


def _json(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, default=str)


def _started(result: dict[str, Any]) -> str:
    clips = result.get("clips") or []
    return _json({
        "message": result.get("message"),
        "song_ids": [c["id"] for c in clips if c.get("id")],
        "songs": [summarize_clip(c) for c in clips if c.get("id")],
        "next": "Call suno_wait_for_songs with song_ids; songs take about 1-3 minutes.",
    })


@mcp.tool(name="suno_get_credits", title="Get credit balance", annotations=READ)
async def suno_get_credits() -> str:
    """Show how many Suno credits are left on the user's account, plus plan, renewal date and download quota.

    Use before generating: each generation costs credits (about 10 per pair of songs on current models).
    Read-only; returns credits_left, monthly_usage/monthly_limit, plan, renews_on and downloads_left.
    """
    info = await get_client().get_credits()
    plan = info.get("plan") or {}
    dl = info.get("download_usage") or {}
    return _json({
        "credits_left": info.get("total_credits_left", info.get("credits")),
        "monthly_usage": info.get("monthly_usage"),
        "monthly_limit": info.get("monthly_limit"),
        "plan": plan.get("name"),
        "subscription_active": info.get("is_active"),
        "renews_on": info.get("renews_on"),
        "cancel_on": info.get("cancel_on"),
        "downloads_left": (dl.get("current_period_downloads_limit") or 0) - (dl.get("current_period_downloads_used") or 0) if dl else None,
        "default_model": next((m.get("name") for m in info.get("models") or [] if m.get("is_default_model")), None),
    })


@mcp.tool(name="suno_get_recent", title="List library songs", annotations=READ)
async def suno_get_recent(
    page: Annotated[int, Field(ge=1, description="Library page, 20 songs per page, newest first. Page 1 = most recent.")] = 1,
    include_lyrics: Annotated[bool, Field(description="Also return each song's full lyrics (makes the result much longer).")] = False,
) -> str:
    """Browse the user's Suno library (their own songs, newest first) to find song IDs, titles, styles and status.

    Use this to find a song made earlier or outside this conversation. To follow songs you just
    generated, use suno_wait_for_songs instead; for a few known IDs use suno_check_status.
    Read-only; returns total_songs, page, pages and a compact list of songs.
    """
    data = await get_client().get_recent_songs(page=page)
    entries = data.get("project_clips") or []
    clips = [e.get("clip") or e for e in entries]
    total = data.get("clip_count")
    return _json({
        "total_songs": total,
        "page": page,
        "pages": -(-total // 20) if isinstance(total, int) else None,
        "songs": [summarize_clip(c, lyrics=include_lyrics) for c in clips if isinstance(c, dict)],
    })


@mcp.tool(name="suno_generate_song", title="Generate song from lyrics", annotations=SPEND)
async def suno_generate_song(
    lyrics: Annotated[str, Field(min_length=1, max_length=5000, description="Full lyrics with section tags on their own lines, e.g. '[Verse]', '[Chorus]', '[Bridge]'. Max 5000 characters.")],
    style: Annotated[str, Field(min_length=1, max_length=1000, description="Comma-separated style tags: genre, mood, tempo, instruments, voice, e.g. 'indie folk, acoustic guitar, warm, 90 BPM, male vocals'. Max 1000 characters.")],
    vocal: Annotated[Literal["", "male", "female"], Field(description="Optional vocal gender switch in Suno's form. Empty leaves the form as it is.")] = "",
) -> str:
    """Generate songs from your own lyrics and style (Suno Custom Mode). Spends credits and creates 2 songs.

    Use when the user has written or approved lyrics. If they only describe an idea, use
    suno_generate_from_description. Drives the signed-in suno.com browser; no title is set
    (Suno picks one). Returns song_ids immediately while the audio is still rendering:
    pass them to suno_wait_for_songs. Fails with a message if out of credits or a generation is already running.
    """
    return _started(await get_client().generate_song(lyrics=lyrics, style=style, vocal=vocal))


@mcp.tool(name="suno_generate_from_description", title="Generate song from description", annotations=SPEND)
async def suno_generate_from_description(
    description: Annotated[str, Field(min_length=1, max_length=3000, description="Plain-language idea for the song: topic, genre, mood, language, e.g. 'upbeat German hyperpop song about missing the last train'. Max 3000 characters.")],
) -> str:
    """Generate songs from a short description; Suno writes the lyrics and style itself (Simple Mode). Spends credits and creates 2 songs.

    Use when the user has an idea but no lyrics. For exact lyrics or style, use suno_generate_song.
    Returns song_ids immediately while the audio is still rendering: pass them to suno_wait_for_songs.
    """
    return _started(await get_client().generate_from_description(description))


@mcp.tool(name="suno_check_status", title="Check songs once", annotations=READ)
async def suno_check_status(
    song_ids: SongIds,
    include_lyrics: Annotated[bool, Field(description="Also return each song's full lyrics.")] = True,
) -> str:
    """Look up the current state of specific songs once, without waiting: status, title, style, duration, lyrics and audio URL.

    status is one of: submitted/queued (waiting), streaming (playable, still finishing),
    complete (final, downloadable) or error (failed; see error). Use it to inspect songs or read
    their lyrics. To block until fresh generations finish, use suno_wait_for_songs instead.
    Read-only.
    """
    client = get_client()
    clips = client.clips_from_status(await client.get_song_status(song_ids))
    found = {c["id"] for c in clips}
    return _json({
        "songs": [summarize_clip(c, lyrics=include_lyrics) for c in clips],
        "not_found": [i for i in song_ids if i not in found] or None,
    })


@mcp.tool(name="suno_wait_for_songs", title="Wait for songs to finish", annotations=READ)
async def suno_wait_for_songs(
    song_ids: SongIds,
    max_wait_seconds: Annotated[int, Field(ge=10, le=600, description="Give up after this many seconds. Generation usually takes 60-180 s.")] = 240,
) -> str:
    """Poll specific songs every 5 seconds until all are finished (streaming or complete) or failed, or the time runs out.

    Use right after suno_generate_song / suno_generate_from_description with their song_ids.
    Never errors on timeout: returns done=false and the latest status, so you can call it again.
    Returns done plus a compact entry per song with audio_url and suno_url once playable.
    Read-only.
    """
    return _json(await get_client().wait_for_songs(song_ids, max_wait=max_wait_seconds))


@mcp.tool(
    name="suno_download_song",
    title="Download song as MP3",
    annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True),
)
async def suno_download_song(
    song_id: SongId,
    folder: Annotated[str, Field(description="Local folder to save into; created if missing. '~' is expanded.")] = "~/Downloads/suno",
    filename: Annotated[str | None, Field(description="File name without '.mp3'. Default: the song's title.")] = None,
    overwrite: Annotated[bool, Field(description="Replace an existing file of the same name. Default false adds '-2', '-3', ...")] = False,
) -> str:
    """Save one finished song (status complete) as an MP3 file on this computer.

    Only works once the song is complete; call suno_wait_for_songs first. Writes a file and never
    overwrites unless overwrite=true. Returns the saved path and size.
    """
    return _json(await get_client().download_song(song_id, folder, filename, overwrite))


def main() -> None:
    if os.getenv("SUNO_HEADLESS", "false").lower() in ("1", "true", "yes"):
        print(
            "Warning: SUNO_HEADLESS=true may break generation (Create button must be visible).",
            file=sys.stderr,
        )

    def _cleanup():
        try:
            client = get_client()
            asyncio.get_event_loop().run_until_complete(client.close())
        except Exception:
            pass

    atexit.register(_cleanup)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
