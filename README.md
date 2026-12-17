# suno-mcp (patched)

An MCP server that lets an MCP client (Claude Code, Claude Desktop, ...) create and fetch songs with **your own suno.com account**. Suno has no public API, so the server drives the suno.com web app through Playwright and reads your library through the same API the site uses, authenticated with your logged-in browser session.

This is a patched copy of [suno-mcp 0.1.0](https://github.com/David-J-Shibley/suno-mcp) by David Shibley (MIT). See [Changes from upstream](#changes-from-upstream).

> **Note:** automating suno.com is against Suno's Terms of Service. Using this can get your account limited or banned. Use it at your own risk, on your own account only.

## Tools

| Tool | What it does |
| --- | --- |
| `suno_get_credits` | Credit balance and plan info |
| `suno_get_recent` | Recent songs in your library (paged) |
| `suno_generate_song` | Custom mode: your lyrics + style tags, optional `vocal` (`male` / `female`) |
| `suno_generate_from_description` | Simple mode: a description, Suno writes the lyrics |
| `suno_check_status` | Status of one or more clip IDs |
| `suno_wait_for_songs` | Waits up to 3 minutes until clips are done, returns audio URLs |
| `suno_download_song` | Saves a finished clip as MP3 (default `~/Downloads/suno`) |

Generation fills the form on `suno.com/create` and clicks **Create**. Covers, extends and stems are not supported.

## Requirements

- Python 3.10+
- A Chromium browser for Playwright (`playwright install chromium`), or Microsoft Edge / Chrome if you use attach mode
- A Suno account with credits

## Install

```powershell
git clone https://github.com/Hemiize/suno-mcp.git
cd suno-mcp
python -m venv .venv
.\.venv\Scripts\pip install -e .
.\.venv\Scripts\python -m playwright install chromium
```

On macOS / Linux use `.venv/bin/...` instead of `.\.venv\Scripts\...`.

## Two ways to log in

### A. Attach to your own browser window (recommended)

Google sign-in refuses Playwright-launched browsers ("this browser may not be secure"). Attach mode avoids that: you open a normal Edge window with a separate profile and a local debug port, sign in yourself, and the server connects to it.

1. Run `start-suno-edge.ps1`. It opens Edge with its own profile in `edge-profile/` and the DevTools port bound to `127.0.0.1:9222` only. Your normal Edge profile is not touched.
2. Sign in to suno.com in that window.
3. Set `SUNO_CDP_URL=http://127.0.0.1:9222` for the server.

Keep that window open while you use the tools. Anything on your machine can talk to the debug port while it is open, so close the window when you are done.

### B. Let the server launch its own browser

Leave `SUNO_CDP_URL` unset. The server starts Chromium with a persistent profile in `SUNO_BROWSER_PROFILE_DIR`. Sign in once in that window (email login works; Google login usually does not).

## Register with Claude Code

```powershell
claude mcp add suno --scope user `
  -e SUNO_HEADLESS=false `
  -e SUNO_CDP_URL=http://127.0.0.1:9222 `
  -- C:\path\to\suno-mcp\.venv\Scripts\python.exe -m suno_mcp
```

Or in any MCP client config:

```json
{
  "mcpServers": {
    "suno": {
      "command": "C:\\path\\to\\suno-mcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "suno_mcp"],
      "env": {
        "SUNO_HEADLESS": "false",
        "SUNO_CDP_URL": "http://127.0.0.1:9222"
      }
    }
  }
}
```

## Settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `SUNO_CDP_URL` | unset | Attach to a running browser at this DevTools URL instead of launching one |
| `SUNO_BROWSER_PROFILE_DIR` | `~/.suno-mcp/browser-profile` | Profile folder when the server launches its own browser |
| `SUNO_HEADLESS` | `false` | Headless launch. Generation needs a visible Create button, so keep it `false` |
| `SUNO_DEBUG` | `false` | Log Suno API responses seen during generation |
| `PLAYWRIGHT_BROWSERS_PATH` | Playwright default | Where Playwright looks for its Chromium build |

A `.env` file in the working folder is read too.

## How it works

- **Auth:** the Clerk session JWT is read from the `__session` cookie of the logged-in page (falls back to `window.Clerk`), then used as a Bearer token against `studio-api.prod.suno.com` for credits, library, status and audio URLs.
- **Generation:** the lyrics are set in Suno's Lexical lyrics editor through its own API (one paragraph per line), the style goes into the style textarea, and the optional vocal switch is toggled. Before clicking Create, the server checks that the lyrics, the style and the editor state really took. If any check fails, it refuses and no credits are spent.
- **Clip IDs** come from the `/api/generate/` response, with a library poll as fallback.
- **hCaptcha:** if Suno shows a challenge after Create, solve it yourself in the window. The server waits up to 180 seconds. It does not solve or bypass CAPTCHAs.

It only talks to `suno.com`, `studio-api.prod.suno.com` and `cdn1.suno.ai`.

## Changes from upstream

- Removed `--disable-blink-features=AutomationControlled` and the fixed `--remote-debugging-port=9222` on the launched, logged-in browser.
- Added attach mode (`SUNO_CDP_URL`) and `start-suno-edge.ps1`.
- The cookie banner is rejected instead of accepted.
- Removed the raw CDP click and the direct React `onCreateClick` fallback that targeted hCaptcha. Now there is one plain click and a wait for you to solve any challenge.
- Token from the `__session` cookie, since Suno no longer exposes `window.Clerk`.
- Fixed custom mode making instrumentals: lyrics go into the Lexical editor, not the Cowriter prompt or the hidden Speech/Sounds textareas.
- Pre-flight checks before Create, new optional `vocal` field.
- Pins `mcp<2` (mcp 2.x renamed FastMCP) and `playwright==1.65.0`.

## Limits

- It breaks whenever Suno changes the `/create` page.
- Suno limits MP3 downloads per period separately from credits.
- Suno runs DataDome bot protection. This project makes no attempt to get around it.

## License

MIT. Original work © 2026 David Shibley; see [LICENSE](LICENSE).
