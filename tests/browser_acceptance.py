"""Run separately from unit discovery against the production frontend in frontend/out."""

from contextlib import suppress
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from playwright.sync_api import Error, expect, sync_playwright

from band2score.gui import main
from synthetic_projects import archive, project


async def _pick(destination=None):
    # Only the native dialog is replaced. The API still validates paths and issues IDs.
    return Path.cwd() / ("Chosen.musicxml" if destination else "Song.band")


class BrowserAcceptance(unittest.TestCase):
    """Run each scenario in its own launcher process group and temporary home."""

    def setUp(self):
        """Start the production launcher and allow only its loopback origin."""
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.env = dict(os.environ, HOME=str(self.root), TMPDIR=str(self.root))
        self.server = subprocess.Popen(
            [sys.executable, Path(__file__).resolve(), "--no-browser"],
            cwd=self.root, env=self.env, start_new_session=True, stdout=subprocess.PIPE, text=True,
        )
        self.addCleanup(self._stop)
        if not select.select([self.server.stdout], [], [], 20)[0]:
            self.fail("Launcher did not become ready")
        origin, _, token = self.server.stdout.readline().strip().partition("/#")
        if not origin.startswith("http://127.0.0.1:") or not token:
            self.fail("Launcher did not supply a session")

        playwright = self.enterContext(sync_playwright())
        browser = playwright.chromium.launch()
        self.addCleanup(browser.close)
        self.page = browser.new_page(service_workers="block")
        self.page.set_default_timeout(10000)
        self.external = []

        def local_only(route):
            if route.request.url.startswith(origin + "/"):
                route.continue_()
            else:
                self.external.append(route.request.resource_type)
                route.abort()

        self.page.context.route("**/*", local_only)
        # Playwright navigation errors include the URL, which contains the session token.
        try:
            self.page.goto(origin + "/#" + token, wait_until="networkidle")
        except Error:
            raise AssertionError("Could not open the local session") from None
        self.convert = self.page.get_by_role("button", name="Convert to MusicXML")

    def _stop(self):
        # Kill the whole group even if a failing launcher left a worker behind.
        with suppress(ProcessLookupError):
            os.killpg(self.server.pid, signal.SIGKILL)
        self.server.wait(timeout=5)
        self.server.stdout.close()

    def _quit(self):
        self.page.get_by_role("button", name="Quit").click()
        expect(self.page.get_by_text("band2score has quit.", exact=False)).to_be_visible()
        self.assertEqual(self.server.wait(timeout=10), 0)
        with self.assertRaises(ProcessLookupError):
            os.killpg(self.server.pid, 0)
        self.assertEqual(list(self.root.glob("band2score-*")), [])
        self.assertEqual(self.external, [])

    def _drop(self, path):
        # Chromium's native drag store supplies webkitGetAsEntry for real directories.
        zone = self.page.locator(".drop")
        zone.scroll_into_view_if_needed()
        rect = zone.bounding_box()
        session = self.page.context.new_cdp_session(self.page)
        for event in ("dragEnter", "dragOver", "drop"):
            session.send("Input.dispatchDragEvent", {
                "type": event, "x": rect["x"] + 20, "y": rect["y"] + 20,
                "data": {"items": [], "files": [str(path)], "dragOperationsMask": 1},
            })
        session.detach()
        expect(zone.locator("h2")).to_have_text(path.name)

    def _compare(self, source, output, *flags):
        expect(self.page.get_by_text("MusicXML saved")).to_be_visible(timeout=15000)
        baseline = self.root / ("baseline-" + output.name)
        subprocess.run([sys.executable, "-m", "band2score.cli", "convert", source, "-o", baseline, *flags],
                       cwd=self.root, env=self.env, check=True, timeout=30, capture_output=True)
        self.assertTrue(output.read_bytes() == baseline.read_bytes(), "Browser and CLI MusicXML differ")

    def test_drop_retry_and_quit(self):
        """Recover from unavailable percussion after real ZIP and package drops."""
        source = project(self.root, cached=False)
        zipped = archive(source)
        self._drop(zipped)
        self.page.get_by_label("Start at").select_option("auto")
        self.convert.click()
        expect(self.page.get_by_role("status").get_by_role("alert")).to_contain_text("Playback is unresolved")
        self.page.get_by_label("Start at").select_option("measure")
        self.page.get_by_label("Original measure").fill("2")
        self.convert.click()
        expect(self.page.get_by_role("status").get_by_role("alert")).to_contain_text("Drummer track is unavailable")
        self.page.get_by_text("Advanced settings", exact=True).click()
        self.page.get_by_label("Skip unavailable Drummer tracks").check()
        self.convert.click()
        self._compare(zipped, self.root / "Music/band2score/Song.musicxml",
                      "--start-measure", "2", "--omit-unavailable-drums")
        self._drop(source)
        expect(self.page.get_by_label("Start at")).to_have_value("beginning")
        expect(self.page.get_by_label("Skip unavailable Drummer tracks")).not_to_be_checked()
        self.page.get_by_label("Include Drummer tracks").uncheck()
        self.convert.click()
        self.page.get_by_role("button", name="Use Song (2).musicxml").click()
        self.convert.click()
        self._compare(source, self.root / "Music/band2score/Song (2).musicxml", "--pitched-only")
        self.assertTrue(list(self.root.glob("band2score-*")))
        self._quit()

    def test_keyboard_settings_and_conflict(self):
        """Check narrow layout, JSON editing, native picker boundaries and overwrite protection."""
        source = project(self.root)
        page = self.page
        page.set_viewport_size({"width": 360, "height": 760})
        page.keyboard.press("Tab")
        expect(page.get_by_role("button", name="Quit")).to_be_focused()
        page.keyboard.press("Tab")
        expect(page.get_by_role("button", name="Browse…")).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.get_by_role("heading", name="Song.band")).to_be_visible()
        original = self.root / "Chosen.musicxml"
        original.write_text("keep")
        page.get_by_role("button", name="Change…", exact=True).click()
        expect(page.locator(".output")).to_contain_text(str(original))
        page.get_by_label("Start at").select_option("measure")
        page.get_by_label("Original measure").fill("2")
        page.get_by_label("Export dynamics and hairpins").uncheck()
        page.get_by_text("Advanced settings", exact=True).click()
        page.get_by_label("Rhythm grid").select_option("1/8")
        page.locator("summary").filter(has_text="Staff layouts").click()
        staff = page.get_by_label("Staff layouts JSON", exact=True)
        staff.fill("{")
        expect(staff).to_have_attribute("aria-invalid", "true")
        expect(self.convert).to_be_disabled()
        config = self.root / "staff.json"
        config.write_text('{"Piano":"grand"}')
        with page.expect_file_chooser() as chooser:
            page.get_by_role("button", name="Choose…").click()
        chooser.value.set_files(config)
        expect(staff).to_have_value(config.read_text())
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        self.convert.press("Enter")
        suggestion = page.get_by_role("button", name="Use Chosen (2).musicxml")
        expect(suggestion).to_be_focused()
        page.keyboard.press("Enter")
        self.convert.click()
        self._compare(source, self.root / "Chosen (2).musicxml", "--start-measure", "2",
                      "--dynamics=False", "--quantize", "1/8", "--staff-overrides", config)
        self.assertEqual(original.read_text(), "keep")
        self._quit()


if __name__ == "__main__":
    if "--no-browser" in sys.argv:
        with patch("band2score.gui.server._choose", _pick):
            main()
    else:
        unittest.main()
