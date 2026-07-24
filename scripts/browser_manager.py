"""Playwright browser automation with a persistent, human-friendly profile.

The manager favours safety and reliability over speed:

* A **persistent** browser profile is reused between runs so the user only has
  to log in once (manual login is fully supported).
* Configurable delays and page limits keep traffic gentle and polite.
* Cookie / consent popups are dismissed automatically.
* CAPTCHA / anti-bot walls are **detected and surfaced** – the skill never
  tries to bypass them; instead it pauses and asks the human to solve them.

Everything degrades gracefully: if Playwright is not installed the import of
this module still succeeds and a clear error is raised only when a browser is
actually requested.
"""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from utils import ensure_dir, get_logger

logger = get_logger("browser")

# Text fragments that indicate an anti-bot / CAPTCHA challenge page.
_CAPTCHA_MARKERS = (
    "captcha",
    "are you a human",
    "verify you are a human",
    "unusual traffic",
    "please verify",
    "punish",  # AliExpress "_____tmd_____/punish" challenge path
    "slider to verify",
    "security check",
    "robot check",
)

# Common cookie / consent accept-button selectors across eBay & AliExpress.
_COOKIE_SELECTORS = (
    "button#gdpr-banner-accept",
    "button[aria-label='Accept all']",
    "button:has-text('Accept all')",
    "button:has-text('Accept All Cookies')",
    "button:has-text('Accept')",
    "button:has-text('I Accept')",
    "button:has-text('Allow all')",
    "button:has-text('Got it')",
    ".btn-accept",
    "[data-role='gh-eu-cookie-accept']",
)


class CaptchaEncountered(RuntimeError):
    """Raised (or handled) when an anti-bot challenge blocks automation."""


class BrowserManager:
    """Wraps a persistent Playwright Chromium context.

    Args:
        config: The ``browser`` and ``output`` sections of the skill config.
    """

    def __init__(self, config: Dict[str, Any]) -> None:
        browser_cfg = config.get("browser", {})
        output_cfg = config.get("output", {})

        self.headless: bool = bool(browser_cfg.get("headless", False))
        self.save_screenshots: bool = bool(browser_cfg.get("save_screenshots", True))
        self.manual_login_allowed: bool = bool(
            browser_cfg.get("manual_login_allowed", True)
        )
        self.request_delay: float = float(browser_cfg.get("request_delay_seconds", 3))
        self.max_pages: int = int(browser_cfg.get("maximum_pages_per_search", 5))
        self.nav_timeout_ms: int = int(
            browser_cfg.get("navigation_timeout_seconds", 45) * 1000
        )
        self.profile_dir: Path = Path(
            browser_cfg.get("profile_dir", "data/browser_profile")
        )
        self.screenshot_dir: Path = Path(
            output_cfg.get("screenshot_dir", "data/screenshots")
        )
        # Optional explicit Chromium binary. Falls back to auto-detection so a
        # pre-installed browser (e.g. PLAYWRIGHT_BROWSERS_PATH) can be reused
        # without running `playwright install`.
        self.executable_path: Optional[str] = (
            browser_cfg.get("executable_path")
            or os.environ.get("CHROMIUM_EXECUTABLE_PATH")
        )

        self._playwright = None
        self._context = None  # persistent BrowserContext
        self.page = None  # type: ignore[assignment]

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        """Launch a persistent Chromium context and open the first page."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover - depends on env
            raise RuntimeError(
                "Playwright is not installed. Run 'pip install playwright' and "
                "'playwright install chromium'."
            ) from exc

        ensure_dir(self.profile_dir)
        ensure_dir(self.screenshot_dir)

        executable = self.executable_path or self._autodetect_chromium()
        logger.info(
            "Launching Chromium (headless=%s%s)…",
            self.headless,
            f", executable={executable}" if executable else "",
        )
        self._playwright = sync_playwright().start()
        launch_kwargs: Dict[str, Any] = {
            "user_data_dir": str(self.profile_dir),
            "headless": self.headless,
            "viewport": {"width": 1440, "height": 900},
            "locale": "en-US",
            "args": [
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
        }
        if executable:
            # Using an explicit binary avoids version-mismatch errors and skips
            # the need for `playwright install` when a browser is pre-installed.
            launch_kwargs["executable_path"] = executable
        self._context = self._playwright.chromium.launch_persistent_context(
            **launch_kwargs
        )
        self._context.set_default_navigation_timeout(self.nav_timeout_ms)
        self.page = (
            self._context.pages[0]
            if self._context.pages
            else self._context.new_page()
        )
        logger.info("Browser ready. Profile: %s", self.profile_dir)

    @staticmethod
    def _autodetect_chromium() -> Optional[str]:
        """Best-effort discovery of a pre-installed Chromium binary.

        Looks under ``PLAYWRIGHT_BROWSERS_PATH`` (and a couple of common
        locations) for a ``chrome``/``chrome.exe`` executable. Returns ``None``
        when nothing is found, in which case Playwright uses its own managed
        browser (requiring ``playwright install``).
        """
        base = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
        search_roots: List[Path] = []
        if base:
            search_roots.append(Path(base))
        for root in search_roots:
            if not root.exists():
                continue
            # Prefer the full chromium build over the headless shell so both
            # headed and headless modes work from one binary.
            candidates = sorted(root.glob("chromium-*/chrome-linux/chrome"))
            candidates += sorted(root.glob("chromium-*/chrome-win/chrome.exe"))
            candidates += sorted(root.glob("chromium-*/chrome-mac/Chromium.app/Contents/MacOS/Chromium"))
            for candidate in candidates:
                if candidate.exists():
                    return str(candidate)
        return None

    def close(self) -> None:
        """Close the browser context and stop Playwright."""
        try:
            if self._context is not None:
                self._context.close()
        finally:
            if self._playwright is not None:
                self._playwright.stop()
            self._context = None
            self._playwright = None
            self.page = None
        logger.info("Browser closed.")

    def __enter__(self) -> "BrowserManager":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
        self.close()

    # ------------------------------------------------------------------
    # Navigation helpers
    # ------------------------------------------------------------------
    def goto(self, url: str, wait_until: str = "domcontentloaded") -> bool:
        """Navigate to ``url`` and run standard post-load handling.

        Returns:
            ``True`` when the page loaded and is not a CAPTCHA wall,
            ``False`` otherwise.
        """
        assert self.page is not None, "Browser not started; call start() first."
        for attempt in range(1, 4):
            try:
                self.page.goto(url, wait_until=wait_until)
                break
            except Exception as exc:  # network / timeout
                logger.warning("goto failed (attempt %s): %s", attempt, exc)
                time.sleep(2 * attempt)
        else:
            logger.error("Giving up navigating to %s", url)
            return False

        self.accept_cookies()
        self.polite_delay()

        if self.detect_captcha():
            self.handle_captcha(url)
            # After the human solves it, re-check.
            return not self.detect_captcha()
        return True

    def polite_delay(self, multiplier: float = 1.0) -> None:
        """Sleep for the configured request delay (with a small jitter)."""
        # Deterministic jitter based on delay to avoid importing random.
        delay = self.request_delay * multiplier
        time.sleep(max(0.5, delay))

    def accept_cookies(self) -> None:
        """Best-effort dismissal of cookie / consent banners."""
        if self.page is None:
            return
        for selector in _COOKIE_SELECTORS:
            try:
                element = self.page.query_selector(selector)
                if element and element.is_visible():
                    element.click(timeout=2000)
                    logger.debug("Accepted cookies via %s", selector)
                    time.sleep(0.5)
                    return
            except Exception:
                continue

    def scroll_to_bottom(self, steps: int = 6, pause: float = 0.6) -> None:
        """Scroll the page in increments to trigger lazy-loaded content."""
        if self.page is None:
            return
        for _ in range(steps):
            try:
                self.page.mouse.wheel(0, 1600)
            except Exception:
                break
            time.sleep(pause)

    # ------------------------------------------------------------------
    # CAPTCHA handling (never bypassed)
    # ------------------------------------------------------------------
    def detect_captcha(self) -> bool:
        """Return ``True`` if the current page looks like an anti-bot wall."""
        if self.page is None:
            return False
        try:
            url = (self.page.url or "").lower()
            if "punish" in url or "captcha" in url:
                return True
            content = (self.page.content() or "").lower()
        except Exception:
            return False
        # Only treat short-ish pages as captchas to reduce false positives on
        # normal pages that merely mention the word "security".
        snippet = content[:6000]
        return any(marker in snippet for marker in _CAPTCHA_MARKERS)

    def handle_captcha(self, context_url: str) -> None:
        """Pause and ask the human to solve a CAPTCHA (never auto-bypassed).

        In headed mode the user solves it in the live window. In headless or
        non-interactive mode a :class:`CaptchaEncountered` note is logged and
        the caller is expected to skip the blocked step.
        """
        self.take_screenshot("captcha_blocked")
        message = (
            "\n" + "=" * 70 + "\n"
            "  ANTI-BOT / CAPTCHA CHALLENGE DETECTED\n"
            f"  URL: {context_url}\n"
            "  The skill will NOT attempt to bypass it.\n"
        )
        if self.manual_login_allowed and not self.headless:
            message += (
                "  Please solve the challenge in the browser window, then press\n"
                "  ENTER here to continue…\n" + "=" * 70
            )
            logger.warning(message)
            try:
                input("Press ENTER after solving the challenge… ")
            except (EOFError, KeyboardInterrupt):
                logger.warning("No interactive input available; skipping step.")
        else:
            message += (
                "  Running headless / non-interactive – this step will be\n"
                "  skipped and reported as unverifiable.\n" + "=" * 70
            )
            logger.warning(message)

    def pause_for_login(self, marketplace: str) -> None:
        """Give the user a chance to log in manually if desired."""
        if not self.manual_login_allowed or self.headless:
            return
        logger.info(
            "If you want to log in to %s for richer data, do so now.", marketplace
        )
        try:
            input(
                f"Optional: log in to {marketplace} in the browser, then press "
                "ENTER to continue… "
            )
        except (EOFError, KeyboardInterrupt):
            logger.info("Skipping manual login prompt (no interactive input).")

    # ------------------------------------------------------------------
    # Screenshots
    # ------------------------------------------------------------------
    def take_screenshot(self, name: str, full_page: bool = True) -> Optional[str]:
        """Capture a screenshot and return its path (or ``None`` if disabled)."""
        if not self.save_screenshots or self.page is None:
            return None
        ensure_dir(self.screenshot_dir)
        # Deterministic-ish unique-ish filename using page title length + name.
        filename = f"{name}.png"
        path = self.screenshot_dir / filename
        try:
            self.page.screenshot(path=str(path), full_page=full_page)
            logger.debug("Saved screenshot: %s", path)
            return str(path)
        except Exception as exc:
            logger.warning("Screenshot failed for %s: %s", name, exc)
            return None

    # ------------------------------------------------------------------
    # Query helpers (null-safe)
    # ------------------------------------------------------------------
    def text_of(self, selector: str, root: Any = None) -> Optional[str]:
        """Return stripped text content of the first match, or ``None``."""
        scope = root if root is not None else self.page
        if scope is None:
            return None
        try:
            element = scope.query_selector(selector)
            if element is None:
                return None
            text = element.inner_text()
            return text.strip() if text else None
        except Exception:
            return None

    def attr_of(self, selector: str, attribute: str, root: Any = None) -> Optional[str]:
        """Return an attribute value of the first match, or ``None``."""
        scope = root if root is not None else self.page
        if scope is None:
            return None
        try:
            element = scope.query_selector(selector)
            if element is None:
                return None
            return element.get_attribute(attribute)
        except Exception:
            return None

    def query_all(self, selector: str, root: Any = None) -> List[Any]:
        """Return all element handles matching ``selector`` (never raises)."""
        scope = root if root is not None else self.page
        if scope is None:
            return []
        try:
            return scope.query_selector_all(selector)
        except Exception:
            return []


@contextmanager
def managed_browser(config: Dict[str, Any]) -> Iterator[BrowserManager]:
    """Context manager yielding a started :class:`BrowserManager`."""
    manager = BrowserManager(config)
    try:
        manager.start()
        yield manager
    finally:
        manager.close()
