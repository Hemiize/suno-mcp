<p align="center">
  <img src="assets/banner.svg" alt="suno-mcp: make songs on your own Suno account from Claude or any MCP client" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/MCP-stdio%20server-8a5cf6" alt="MCP stdio server">
  <img src="https://img.shields.io/badge/playwright-1.65-2EAD33?logo=playwright&logoColor=white" alt="Playwright 1.65">
  <img src="https://img.shields.io/badge/license-MIT-f24c8c" alt="MIT license">
  <img src="https://img.shields.io/badge/suno-unofficial-4b4453" alt="Unofficial">
</p>

<p align="center">
  <a href="#tools">Tools</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#logging-in">Logging in</a> ·
  <a href="#settings">Settings</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#changes-from-upstream">Changes from upstream</a>
</p>

---

Suno has no public API. **suno-mcp** gives an MCP client (Claude Code, Claude Desktop, ...) access to your own suno.com account anyway: it drives the web app through Playwright, and reads your library through the same API the site uses, signed in with your own browser session. No third-party reseller and no API key.

It is a patched fork of [suno-mcp 0.1.0](https://github.com/David-J-Shibley/suno-mcp) by David Shibley.

> [!WARNING]
> Automating suno.com is against Suno's Terms of Service and can get your account limited or banned. Use it on your own account only, at your own risk.

## Tools

| Tool | What it does |
| :--- | :--- |
| `suno_get_credits` | Credits left, monthly usage, plan, renewal date, downloads left |
| `suno_get_recent` | Your library, newest first, 20 per page; optional `include_lyrics` |
| `suno_generate_song` | **Custom mode:** your `lyrics` + `style` tags, optional `vocal` (`male` / `female`). Makes 2 songs |
| `suno_generate_from_description` | **Simple mode:** a `description`, Suno writes lyrics and style. Makes 2 songs |
| `suno_check_status` | One-shot look at specific song IDs: status, style, duration, lyrics, audio URL |
| `suno_wait_for_songs` | Polls until the songs finish or fail (`max_wait_seconds`, default 240); returns `done: false` instead of an error on timeout |
| `suno_download_song` | Saves a finished song as MP3 (default `~/Downloads/suno`); never overwrites unless `overwrite: true` |

All arguments are flat (no `params` wrapper), every tool carries MCP annotations (read-only vs. spends credits), and results are trimmed to the fields that matter: a library page is ~19 KB instead of ~210 KB, the credit check ~0.3 KB instead of ~30 KB.

A typical run: `suno_generate_song` → `suno_wait_for_songs` → `suno_download_song`. Covers, extends and stems are not supported.

## Quick start

**You need:** Python 3.10+, a Suno account with credits, and Microsoft Edge (or Chromium via Playwright).

```powershell
git clone https://github.com/Hemiize/suno-mcp.git
cd suno-mcp
python -m venv .venv
.\.venv\Scripts\pip install -e .
.\.venv\Scripts\python -m playwright install chromium   # only needed for launch mode
```

On macOS / Linux, use `.venv/bin/...` instead of `.\.venv\Scripts\...`.

Then register the server with Claude Code:

```powershell
claude mcp add suno --scope user `
  -e SUNO_HEADLESS=false `
  -e SUNO_CDP_URL=http://127.0.0.1:9222 `
  -- C:\path\to\suno-mcp\.venv\Scripts\python.exe -m suno_mcp
```

<details>
<summary><b>Other MCP clients (JSON config)</b></summary>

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

</details>

## Logging in

There are two ways. Attach mode is the one to use if you sign in to Suno with Google.

### Attach mode (recommended)

Google refuses sign-in in browsers that Playwright launches ("this browser may not be secure"). In attach mode, you open a normal Edge window yourself and the server connects to it.

1. Run **`start-suno-edge.ps1`**. It opens Edge with a separate profile in `edge-profile/` and the DevTools port bound to `127.0.0.1:9222` only. Your everyday Edge profile is not touched.
2. Sign in to suno.com in that window.
3. Give the server `SUNO_CDP_URL=http://127.0.0.1:9222`.

> [!IMPORTANT]
> Keep that window open while you use the tools. While it is open, any program on your machine can control it through the debug port, so close it when you are done.

### Launch mode

Leave `SUNO_CDP_URL` unset. The server starts Chromium itself with a persistent profile in `SUNO_BROWSER_PROFILE_DIR`. Sign in once in that window; email login works, Google login usually does not.

## Settings

| Variable | Default | Meaning |
| :--- | :--- | :--- |
| `SUNO_CDP_URL` | *unset* | Attach to a running browser at this DevTools URL instead of launching one |
| `SUNO_BROWSER_PROFILE_DIR` | `~/.suno-mcp/browser-profile` | Profile folder for launch mode |
| `SUNO_HEADLESS` | `false` | Headless launch. Generation needs a visible Create button, so keep it `false` |
| `SUNO_DEBUG` | `false` | Log Suno API responses seen during generation |
| `PLAYWRIGHT_BROWSERS_PATH` | Playwright default | Where Playwright looks for its Chromium build |

A `.env` file in the working folder is read too.

## How it works

```mermaid
sequenceDiagram
    participant C as MCP client
    participant S as suno-mcp
    participant B as Browser (your session)
    participant A as studio-api.prod.suno.com

    C->>S: suno_generate_song(lyrics, style)
    S->>B: read Clerk JWT from __session cookie
    S->>B: fill lyrics editor + style, run checks
    alt every check passed
        S->>B: click Create
        Note over B: solve hCaptcha yourself if one shows (180 s)
        B->>A: POST /api/generate/
        A-->>S: clip IDs (response captured)
    else a check failed
        S-->>C: refused, no credits spent
    end
    C->>S: suno_wait_for_songs(ids)
    S->>A: GET /api/feed/v2 (Bearer JWT)
    A-->>S: audio URLs
```

- **Auth:** the Clerk session JWT comes from the `__session` cookie of the logged-in page (falling back to `window.Clerk`). It is sent as a Bearer token for credits, library, status and audio URLs.
- **Generation:** the lyrics are set in Suno's Lexical lyrics editor through the editor's own API, one paragraph per line. The style goes into the style box and the optional vocal switch is toggled.
- **Safety check:** before clicking Create, the server confirms that the lyrics, the style and the editor state really took. If anything is off, it refuses and spends nothing.
- **Clip IDs** come from the `/api/generate/` response, with a library poll as fallback.
- **hCaptcha** is never solved or bypassed by the server. You solve it in the window.

It only talks to `suno.com`, `studio-api.prod.suno.com` and `cdn1.suno.ai`.

## Changes from upstream

| Area | Change |
| :--- | :--- |
| Login | New attach mode (`SUNO_CDP_URL`) and `start-suno-edge.ps1`, so Google sign-in works |
| Auth | JWT read from the `__session` cookie, since Suno no longer exposes `window.Clerk` |
| Lyrics | Fixed custom mode making instrumentals: lyrics go into the Lexical editor, not the Cowriter prompt or the hidden Speech/Sounds boxes |
| Credits | Pre-flight checks before Create, so a form that didn't take your input never costs credits |
| Voice | New optional `vocal` field (`male` / `female`) |
| Browser | Removed `--disable-blink-features=AutomationControlled` and the fixed debug port on the launched browser |
| Captcha | Removed the raw CDP click and React handler fallback that targeted hCaptcha. Now one plain click, then a wait for you |
| Cookies | The consent banner is rejected instead of accepted |
| Tools | Flat arguments with limits and examples, annotations, server instructions, compact results, `done: false` on timeout, safe downloads |
| Deps | Pins `mcp<2` (mcp 2.x renamed FastMCP) and `playwright==1.65.0` |

## Limits

- It breaks whenever Suno changes the `/create` page.
- Suno limits MP3 downloads per period, separately from credits.
- Suno runs DataDome bot protection. This project makes no attempt to get around it.

## License

[MIT](LICENSE). Original work © 2026 David Shibley.
