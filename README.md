<h1 align="center">
<picture>
  <source media="(prefers-color-scheme: light)" srcset="assets/title-light.svg">
  <img alt="suno-mcp" src="assets/title-dark.svg" width="251">
</picture>
</h1>

<p align="center">An MCP server that makes songs on your own suno.com account by driving the web app through your own signed-in browser, with no reseller and no API key.</p>

<p align="center">
  <a href="#tools">Tools</a>
·
  <a href="#quick-start">Quick start</a>
·
  <a href="#logging-in">Logging in</a>
·
  <a href="#how-it-works">How it works</a>
·
  <a href="#changes-from-upstream">From upstream</a>
</p>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: light) and (max-width: 640px)" srcset="assets/output-light-phone.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/output-light.svg">
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/output-dark-phone.svg">
  <img alt="The seven tools the server offers with their arguments: get_credits, get_recent, generate_song, generate_from_description, check_status, wait_for_songs and download_song." src="assets/output-dark.svg" width="100%">
</picture>
</p>

Suno has no public API. suno-mcp gives an MCP client (Claude Code, Claude Desktop, …) access to your own account anyway: it drives the site through Playwright and reads your library through the same API the site uses, signed in with your own browser session. It is a patched fork of [suno-mcp 0.1.0](https://github.com/David-J-Shibley/suno-mcp) by David Shibley.

> [!WARNING]
> Automating suno.com is against Suno's Terms of Service and can get your account limited or banned. Use it on your own account only, at your own risk.

## Tools

| Tool | What it does |
| :--- | :--- |
| `suno_get_credits` | Credits left, monthly usage, plan, renewal date, downloads left |
| `suno_get_recent` | Your library, newest first, 20 per page; optional `include_lyrics` |
| `suno_generate_song` | Custom mode: your `lyrics` + `style`, optional `vocal` (male/female). Makes 2 songs |
| `suno_generate_from_description` | Simple mode: a `description`, Suno writes lyrics and style. Makes 2 songs |
| `suno_check_status` | One-shot look at song IDs: status, style, duration, lyrics, audio URL |
| `suno_wait_for_songs` | Polls until the songs finish or fail; returns `done: false` on timeout |
| `suno_download_song` | Saves a finished song as MP3; never overwrites unless `overwrite: true` |

A typical run is `suno_generate_song` → `suno_wait_for_songs` → `suno_download_song`. Covers, extends and stems are not supported. Every tool has flat arguments and MCP annotations, and results are trimmed to the fields that matter (a library page is about 19 KB instead of 210 KB).

## Quick start

You need Python 3.10+, a Suno account with credits, and Microsoft Edge (or Chromium via Playwright).

```powershell
git clone https://github.com/Hemiize/suno-mcp.git
cd suno-mcp
python -m venv .venv
.\.venv\Scripts\pip install -e .
.\.venv\Scripts\python -m playwright install chromium
```

On macOS/Linux use `.venv/bin/...`. Then register it:

```powershell
claude mcp add suno --scope user `
  -e SUNO_HEADLESS=false -e SUNO_CDP_URL=http://127.0.0.1:9222 `
  -- C:\path\to\suno-mcp\.venv\Scripts\python.exe -m suno_mcp
```

<details>
<summary><b>Other MCP clients (JSON)</b></summary>

```json
{
  "mcpServers": {
    "suno": {
      "command": "C:\\path\\to\\suno-mcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "suno_mcp"],
      "env": { "SUNO_HEADLESS": "false", "SUNO_CDP_URL": "http://127.0.0.1:9222" }
    }
  }
}
```

</details>

## Logging in

Use attach mode if you sign in to Suno with Google, which refuses browsers that Playwright launches.

1. Run `start-suno-edge.ps1`. It opens Edge with a separate profile in `edge-profile/` and the DevTools port bound to `127.0.0.1:9222` only. Your everyday profile is untouched.
2. Sign in to suno.com in that window.
3. Give the server `SUNO_CDP_URL=http://127.0.0.1:9222`.

> [!IMPORTANT]
> Keep that window open while you use the tools. While it is open, any program on your machine can control it through the debug port, so close it when you are done.

In **launch mode** you leave `SUNO_CDP_URL` unset and the server starts Chromium itself with a persistent profile; email login works there, Google login usually does not.

## How it works

<p align="center">
<picture>
  <source media="(prefers-color-scheme: light) and (max-width: 640px)" srcset="assets/flow-light-phone.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/flow-light.svg">
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="assets/flow-dark-phone.svg">
  <img alt="A request goes from the MCP client through suno-mcp and your own browser to Suno, and the songs come back the same way." src="assets/flow-dark.svg" width="100%">
</picture>
</p>

- **Auth:** the Clerk session JWT comes from the `__session` cookie of the logged-in page, sent as a Bearer token for credits, library, status and audio URLs.
- **Generation:** the lyrics go into Suno's Lexical editor through its own API, one paragraph per line; the style and the optional vocal switch follow.
- **Safety check:** before clicking Create, the server confirms the lyrics, style and editor state really took. If anything is off, it refuses and spends nothing.
- **hCaptcha** is never solved or bypassed by the server. You solve it in the window.

It only talks to `suno.com`, `studio-api.prod.suno.com` and `cdn1.suno.ai`.

<details>
<summary><b>Settings</b></summary>

| Variable | Default | Meaning |
| :--- | :--- | :--- |
| `SUNO_CDP_URL` | unset | Attach to a running browser at this DevTools URL instead of launching one |
| `SUNO_BROWSER_PROFILE_DIR` | `~/.suno-mcp/browser-profile` | Profile folder for launch mode |
| `SUNO_HEADLESS` | `false` | Generation needs a visible Create button, so keep it false |
| `SUNO_DEBUG` | `false` | Log Suno API responses seen during generation |
| `PLAYWRIGHT_BROWSERS_PATH` | Playwright default | Where Playwright looks for its Chromium build |

A `.env` file in the working folder is read too.

</details>

## Changes from upstream

| Area | Change |
| :--- | :--- |
| Login | New attach mode (`SUNO_CDP_URL`) and `start-suno-edge.ps1`, so Google sign-in works |
| Auth | JWT read from the `__session` cookie, since Suno no longer exposes `window.Clerk` |
| Lyrics | Fixed custom mode making instrumentals: lyrics go into the Lexical editor, not the Cowriter prompt |
| Credits | Pre-flight checks before Create, so a form that didn't take your input never costs credits |
| Voice | New optional `vocal` field (male/female) |
| Captcha | One plain click, then a wait for you; the raw CDP click was removed |
| Tools | Flat arguments with limits and examples, annotations, compact results, `done: false` on timeout, safe downloads |
| Deps | Pins `mcp<2` and `playwright==1.65.0` |

## Limits

It breaks whenever Suno changes the `/create` page. Suno limits MP3 downloads per period, separately from credits, and runs DataDome bot protection, which this project makes no attempt to get around.

## License

[MIT](LICENSE). Original work © 2026 David Shibley.
