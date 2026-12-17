"""Browser session management and Suno generation via Playwright."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from playwright.async_api import BrowserContext, Page, async_playwright

from .config import BROWSER_PROFILE_DIR, CDP_URL, DEBUG, HEADLESS, SUNO_CREATE_URL

# Local patch: no automation-hiding flag and no fixed debug port on the logged-in browser.
_LAUNCH_ARGS: list[str] = []

logger = logging.getLogger(__name__)

# Ported from unforced/suno-mcp — fills the form through React state.
_PREPARE_GENERATE_JS = """
async (payload) => {
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));

  function walkUp(el, match, maxDepth = 40) {
    const fkey = Object.keys(el).find(k => k.startsWith('__reactFiber$'));
    if (!fkey) return null;
    let f = el[fkey], d = 0;
    while (f && d < maxDepth) {
      if (match(f)) return f;
      f = f.return; d++;
    }
    return null;
  }

  function setReactValue(el, value) {
    const proto = el instanceof HTMLTextAreaElement
      ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
    setter.call(el, value);
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }

  const anchor = document.querySelector('button[aria-label="Create song"]')
    || document.querySelector('main') || document.body;
  const createFiber = walkUp(anchor, f =>
    f.memoizedProps && typeof f.memoizedProps.onCreateClick === 'function'
  );
  if (!createFiber) {
    return { success: false, error: 'Could not locate generate handler (onCreateClick) in React fiber.' };
  }

  const cp = createFiber.memoizedProps;
  if (cp.isGenerating) {
    return { success: false, error: 'A generation is already in progress. Wait for it to finish.' };
  }
  if (cp.isOutOfCredits) {
    return { success: false, error: 'Out of credits.' };
  }

  const wantMode = payload.mode === 'simple' ? 'simple' : 'custom';
  if (cp.mode && cp.mode !== wantMode) {
    const tabLabel = wantMode === 'simple' ? 'Simple' : 'Advanced';
    const tabBtn = Array.from(document.querySelectorAll('button[role="tab"], [role="tab"]')).find(b => {
      const label = (b.getAttribute('aria-label') || b.textContent || '').trim().toLowerCase();
      return label === tabLabel.toLowerCase();
    });
    if (tabBtn) { tabBtn.click(); await sleep(800); }
  }

  const checks = [];                         // functions that must all be true before Create is clicked
  const reactValue = el => { const pk = Object.keys(el).find(k => k.startsWith('__reactProps$')); return pk ? el[pk].value : undefined; };
  const norm = s => (s || '').replace(/\\s+/g, ' ').trim();
  if (payload.mode === 'custom') {
    // Lyrics live in a Lexical rich-text editor (.lyrics-editor-content). The visible textarea without a maxlength
    // is the "Cowriter prompt" box and the hidden ones belong to the Speech/Sounds tabs: filling those leaves the
    // lyrics empty and Suno makes an instrumental. Set the editor through its own API: one paragraph per line.
    const edEl = document.querySelector('.lyrics-editor-content');
    const ed = edEl && edEl.__lexicalEditor;
    if (!ed) return { success: false, error: 'Lyrics editor (.lyrics-editor-content) not found.' };
    const para = line => ({ children: line ? [{ detail: 0, format: 0, mode: 'normal', style: '', text: line, type: 'text', version: 1 }] : [],
      direction: null, format: '', indent: 0, type: 'paragraph', version: 1, textFormat: 0, textStyle: '' });
    const state = { root: { children: payload.lyrics.split('\\n').map(para), direction: null, format: '', indent: 0, type: 'root', version: 1 } };
    ed.setEditorState(ed.parseEditorState(JSON.stringify(state)));
    await sleep(300);
    checks.push(() => norm(edEl.innerText) === norm(payload.lyrics));
    checks.push(() => !Array.from(document.querySelectorAll('.lyrics-editor-placeholder')).some(p => p.getBoundingClientRect().width > 0));

    const visible = Array.from(document.querySelectorAll('textarea')).filter(t => {
      const r = t.getBoundingClientRect(); return r.width > 0 && r.height > 0;
    });
    const styleArea = visible.find(t => t.getAttribute('maxlength') === '1000');
    if (!styleArea) return { success: false, error: 'Style textarea not found.' };
    setReactValue(styleArea, payload.style);
    checks.push(() => reactValue(styleArea) === payload.style && styleArea.value === payload.style);

    // Undo the old bug's leftovers: our lyrics pasted into the Cowriter prompt or the hidden Speech box.
    for (const t of document.querySelectorAll('textarea')) {
      if (t !== styleArea && t.value === payload.lyrics) setReactValue(t, '');
    }

    if (payload.vocal) {                       // "Male" / "Female" switch in the Advanced panel
      const sw = Array.from(document.querySelectorAll('[role="switch"], button[aria-pressed]')).find(b => {
        const r = b.getBoundingClientRect();
        return r.width > 0 && (b.getAttribute('aria-label') || b.textContent || '').trim().toLowerCase() === payload.vocal;
      });
      const on = sw && (sw.getAttribute('aria-checked') === 'true' || sw.getAttribute('aria-pressed') === 'true');
      if (sw && !on) { sw.click(); await sleep(300); }
    }
  } else {
    const promptArea = document.querySelector('textarea[data-testid="prompt-textarea"]')
      || Array.from(document.querySelectorAll('textarea')).find(t => t.getBoundingClientRect().width > 0 && /describe/i.test(t.placeholder || ''));
    if (!promptArea) return { success: false, error: 'Simple-mode prompt textarea not found.' };
    setReactValue(promptArea, payload.simplePrompt);
    checks.push(() => reactValue(promptArea) === payload.simplePrompt);
  }

  let synced = false;
  for (let i = 0; i < 20 && !synced; i++) { synced = checks.every(c => c()); if (!synced) await sleep(150); }
  if (!synced) {                             // never spend credits on a form that did not take the input
    return { success: false, error: 'Suno did not accept the lyrics/style; nothing was created.',
             failed: checks.map(c => c()) };
  }
  const btnEl = document.querySelector('button[aria-label="Create song"]');
  if (!btnEl) return { success: false, error: 'Create button not in DOM.' };
  btnEl.scrollIntoView({ block: 'center' });
  await sleep(100);
  const r = btnEl.getBoundingClientRect();
  if (r.width === 0 || r.height === 0) {
    return { success: false, error: 'Create button has zero size (not visible). Use SUNO_HEADLESS=false.' };
  }
  return {
    success: true,
    clickX: r.left + r.width / 2,
    clickY: r.top + r.height / 2,
    useDirectHandler: true,
  };
}
"""

_DISMISS_OVERLAYS_JS = """
async () => {
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  let dismissed = 0;
  const reject = document.querySelector('#onetrust-reject-all-handler, .ot-pc-refuse-all-handler');
  if (reject) { reject.click(); dismissed++; await sleep(400); }
  for (const label of ['Reject All', 'Reject all', 'Decline', 'Necessary only', 'Only necessary']) {
    const btn = Array.from(document.querySelectorAll('button')).find(b =>
      (b.textContent || '').trim() === label
    );
    if (btn) { btn.click(); dismissed++; await sleep(300); break; }
  }
  return { dismissed };
}
"""

_GET_TOKEN_JS = """
async () => {
  if (!window.Clerk) return { error: 'Clerk not loaded yet. Open https://suno.com/create and sign in.' };
  if (!window.Clerk.session) return { error: 'Not signed in to Suno. Log in via the browser window.' };
  try {
    const token = await window.Clerk.session.getToken();
    return { ok: true, token };
  } catch (e) {
    return { error: e && e.message || String(e) };
  }
}
"""


class BrowserSession:
    """Manages a persistent Playwright browser with Suno logged in."""

    def __init__(self) -> None:
        self._playwright = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._lock = asyncio.Lock()

    async def get_page(self) -> Page:
        async with self._lock:
            if self._page and not self._page.is_closed():
                return self._page
            await self._ensure_browser()
            assert self._page is not None
            return self._page

    async def _ensure_browser(self) -> None:
        if self._context and self._page and not self._page.is_closed():
            return

        self._playwright = await async_playwright().start()
        BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)

        if CDP_URL:
            browser = await self._playwright.chromium.connect_over_cdp(CDP_URL)
            self._context = browser.contexts[0] if browser.contexts else await browser.new_context()
        else:
            try:
                self._context = await self._playwright.chromium.launch_persistent_context(
                    user_data_dir=str(BROWSER_PROFILE_DIR),
                    headless=HEADLESS,
                    args=_LAUNCH_ARGS,
                    viewport={"width": 1280, "height": 900},
                )
            except Exception as exc:
                if "already in use" in str(exc).lower() or "existing browser session" in str(exc).lower():
                    raise RuntimeError(
                        "Suno browser profile is already open (another suno MCP instance?). "
                        "Close that browser window, then retry."
                    ) from exc
                raise

        pages = self._context.pages
        self._page = pages[0] if pages else await self._context.new_page()

        if "/create" not in self._page.url:
            await self._page.goto(SUNO_CREATE_URL, wait_until="domcontentloaded")
            await asyncio.sleep(2)

        try:
            await self._page.evaluate(_DISMISS_OVERLAYS_JS)
        except Exception:
            pass

    async def get_token(self) -> str:
        page = await self.get_page()
        if "/create" not in page.url:
            await page.goto(SUNO_CREATE_URL, wait_until="domcontentloaded")
            await asyncio.sleep(1.5)

        last_error = "Not signed in to Suno. Log in via the browser window."
        for _ in range(15):
            # Suno no longer exposes window.Clerk; the page keeps Clerk's short-lived JWT
            # fresh in the __session cookie, so read that first.
            token = await self._session_cookie_token(page)
            if token:
                return token
            try:
                result = await page.evaluate(_GET_TOKEN_JS)
            except Exception as exc:  # page navigated mid-call
                last_error = str(exc)
                await asyncio.sleep(1)
                continue
            if result.get("error"):
                last_error = result["error"]
                await asyncio.sleep(1)
                continue
            token = result.get("token")
            if token:
                return token
            await asyncio.sleep(1)

        raise RuntimeError(last_error)

    @staticmethod
    async def _session_cookie_token(page: Page) -> str | None:
        import base64
        import time

        cookies = await page.context.cookies("https://suno.com")
        for name in ("__session",) + tuple(c["name"] for c in cookies if c["name"].startswith("__session_")):
            value = next((c["value"] for c in cookies if c["name"] == name), "")
            if value.count(".") != 2:
                continue
            try:
                part = value.split(".")[1]
                exp = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))["exp"]
            except Exception:
                continue
            if exp > time.time() + 5:
                return value
        return None

    async def _click_create(self, page: Page) -> str:
        await page.locator('button[aria-label="Create song"]').click(timeout=5000)
        return "playwright"

    async def drive_generate(self, *, mode: str, lyrics: str = "", style: str = "", simple_prompt: str = "", vocal: str = "") -> dict[str, Any]:
        page = await self.get_page()
        if "/create" not in page.url:
            await page.goto(SUNO_CREATE_URL, wait_until="domcontentloaded")
            await asyncio.sleep(1.5)

        await page.evaluate(_DISMISS_OVERLAYS_JS)

        payload = {
            "mode": mode,
            "lyrics": lyrics,
            "style": style,
            "simplePrompt": simple_prompt,
            "vocal": (vocal or "").strip().lower(),
        }

        captured_clips: list[dict] = []
        capture_event = asyncio.Event()

        async def on_response(response):
            if "studio-api" not in response.url and "/api/generate/" not in response.url:
                return
            if DEBUG:
                logger.info("Suno API response: %s %s", response.status, response.url)
            if "/api/generate/" not in response.url or response.status != 200:
                return
            try:
                data = await response.json()
                clips = data.get("clips") or (data.get("data") or {}).get("clips")
                if clips:
                    captured_clips.extend(clips)
                    capture_event.set()
            except Exception:
                logger.debug("Failed to parse generate response from %s", response.url, exc_info=True)

        page.on("response", on_response)

        try:
            prep = await page.evaluate(_PREPARE_GENERATE_JS, payload)
            if not prep.get("success"):
                raise RuntimeError(prep.get("error", "Failed to prepare generation"))

            if DEBUG:
                logger.info("Prepared generate: %s", prep)

            click_method = await self._click_create(page)
            # If hCaptcha shows a challenge, the user solves it by hand in the window; wait up to 3 min.
            try:
                await asyncio.wait_for(capture_event.wait(), timeout=180)
            except asyncio.TimeoutError:
                logger.warning("No /api/generate/ response captured within 180s")

            if captured_clips:
                return {
                    "clips": captured_clips,
                    "message": "Song generation started",
                    "click_method": click_method,
                }

            return {
                "clips": [],
                "message": "Create was clicked but no generate API response was captured. "
                "Check the Suno browser window for hCaptcha or UI errors.",
                "prepared": prep,
                "click_method": click_method,
            }
        finally:
            page.remove_listener("response", on_response)

    async def close(self) -> None:
        if self._context:
            await self._context.close()
            self._context = None
            self._page = None
        if self._playwright:
            await self._playwright.stop()
            self._playwright = None


_session: BrowserSession | None = None


def get_browser_session() -> BrowserSession:
    global _session
    if _session is None:
        _session = BrowserSession()
    return _session
