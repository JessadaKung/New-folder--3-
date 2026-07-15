"""ADB bot that sends CookieRun hearts from the friends list."""

from __future__ import annotations

import argparse
import logging
import os
import random
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


PROJECT_DIR = Path(__file__).resolve().parent
STATE_DIR = PROJECT_DIR / "state"
SCREENSHOT_DIR = STATE_DIR / "screenshots"

REFERENCE_SIZE = (1920, 1080)

# Reference crops are from the screenshots in bot send heart/img_origin.
SEND_TEMPLATE_IMAGE = PROJECT_DIR / "img_origin" / "Screenshot_20260713-134819.png"
SEND_BUTTON_CROP = (915, 430, 1078, 527)
SEND_SEARCH_REGION = (850, 390, 1110, 950)

CONFIRM_TEMPLATE_IMAGE = PROJECT_DIR / "img_origin" / "Screenshot_20260713-135355.png"
CONFIRM_BUTTON_CROP = (748, 614, 1169, 759)
CONFIRM_SEARCH_REGION = (430, 240, 1480, 835)

ADB_PATH = os.getenv("ADB_PATH", "").strip()
ADB_SERIAL = os.getenv("ADB_SERIAL", "").strip()
TOUCH_HOLD_MS_RANGE = (45, 95)

LOGGER_NAME = "cookierun_send_heart_bot"


class AdbError(RuntimeError):
    """Raised when adb cannot complete a command."""


class AdbClient:
    """Small ADB wrapper for LDPlayer automation."""

    def __init__(self, adb_path: str | None = None, serial: str | None = None) -> None:
        self.adb_path = adb_path or self.find_adb()
        self.serial = serial if serial is not None else ADB_SERIAL
        self._screen_size: tuple[int, int] | None = None

    @staticmethod
    def find_adb() -> str:
        """Find adb.exe from config, PATH, or common LDPlayer locations."""

        candidates = [
            ADB_PATH,
            shutil.which("adb") or "",
            r"C:\LDPlayer\LDPlayer14\adb.exe",
            r"C:\LDPlayer\LDPlayer9\adb.exe",
            r"C:\LDPlayer\LDPlayer4\adb.exe",
            r"C:\Program Files\LDPlayer\LDPlayer9\adb.exe",
            r"C:\Program Files\dnplayerext2\adb.exe",
        ]

        for candidate in candidates:
            if candidate and Path(candidate).exists():
                return candidate

        raise AdbError("adb.exe not found. Set ADB_PATH or add adb.exe to PATH.")

    def run(self, args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
        """Run an adb command and return the completed process."""

        cmd = [self.adb_path]
        if self.serial:
            cmd.extend(["-s", self.serial])
        cmd.extend(args)

        result = subprocess.run(
            cmd,
            capture_output=True,
            check=False,
            encoding="utf-8",
            errors="replace",
        )
        if check and result.returncode != 0:
            raise AdbError(result.stderr.strip() or result.stdout.strip())
        return result

    def run_bytes(self, args: list[str], *, check: bool = True) -> bytes:
        """Run adb and return stdout bytes."""

        cmd = [self.adb_path]
        if self.serial:
            cmd.extend(["-s", self.serial])
        cmd.extend(args)

        result = subprocess.run(cmd, capture_output=True, check=False)
        if check and result.returncode != 0:
            raise AdbError(result.stderr.decode("utf-8", "replace").strip())
        return result.stdout

    def ensure_device(self) -> str:
        """Return the selected device serial, or raise if none is connected."""

        result = self.run(["devices"], check=True)
        devices = []
        for line in result.stdout.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                devices.append(parts[0])

        if self.serial:
            if self.serial not in devices:
                raise AdbError(f"ADB device {self.serial!r} was not found. Devices: {devices}")
            return self.serial

        if not devices:
            raise AdbError("No adb device found. Start LDPlayer first.")
        if len(devices) > 1:
            raise AdbError(
                "Multiple adb devices found. Set ADB_SERIAL to one of: "
                + ", ".join(devices)
            )

        self.serial = devices[0]
        return self.serial

    def screen_size(self) -> tuple[int, int]:
        """Return emulator screen size as width, height."""

        if self._screen_size:
            return self._screen_size

        result = self.run(["shell", "wm", "size"])
        match = re.search(r"Physical size:\s*(\d+)x(\d+)", result.stdout)
        if not match:
            raise AdbError(f"Cannot parse screen size: {result.stdout!r}")

        self._screen_size = (int(match.group(1)), int(match.group(2)))
        return self._screen_size

    def tap(self, x: int, y: int) -> None:
        """Tap a screen coordinate."""

        hold_ms = random.randint(*TOUCH_HOLD_MS_RANGE)
        self.run(["shell", "input", "swipe", str(x), str(y), str(x), str(y), str(hold_ms)])

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int) -> None:
        """Swipe between two screen coordinates."""

        self.run(
            [
                "shell",
                "input",
                "swipe",
                str(x1),
                str(y1),
                str(x2),
                str(y2),
                str(duration_ms),
            ]
        )

    def screenshot_png(self) -> bytes:
        """Capture a PNG screenshot from the emulator."""

        data = self.run_bytes(["exec-out", "screencap", "-p"])
        if not data.startswith(b"\x89PNG"):
            data = data.replace(b"\r\n", b"\n")
        return data


@dataclass(frozen=True)
class MatchPoint:
    """A matched UI target."""

    x: int
    y: int
    score: float


class UiMatcher:
    """Find send and confirm buttons from screenshots."""

    def __init__(self, screen_size: tuple[int, int]) -> None:
        self.screen_size = screen_size
        self.send_template = self.load_scaled_crop(SEND_TEMPLATE_IMAGE, SEND_BUTTON_CROP)
        self.confirm_template = self.load_scaled_crop(CONFIRM_TEMPLATE_IMAGE, CONFIRM_BUTTON_CROP)
        self.send_region = scale_rect(SEND_SEARCH_REGION, screen_size)
        self.confirm_region = scale_rect(CONFIRM_SEARCH_REGION, screen_size)

    def load_scaled_crop(self, image_path: Path, crop: tuple[int, int, int, int]) -> np.ndarray:
        """Load a reference crop and resize it to the current emulator size."""

        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None:
            raise RuntimeError(f"Cannot read reference image: {image_path}")

        left, top, right, bottom = crop
        template = image[top:bottom, left:right]
        width, height = self.screen_size
        ref_w, ref_h = REFERENCE_SIZE
        scaled_w = max(1, round(template.shape[1] * width / ref_w))
        scaled_h = max(1, round(template.shape[0] * height / ref_h))
        if (scaled_w, scaled_h) == (template.shape[1], template.shape[0]):
            return template
        return cv2.resize(template, (scaled_w, scaled_h), interpolation=cv2.INTER_AREA)

    def find_send_buttons(self, screenshot: np.ndarray, threshold: float) -> list[MatchPoint]:
        """Return visible send-heart buttons from top to bottom."""

        return self.find_template(
            screenshot,
            self.send_template,
            self.send_region,
            threshold=threshold,
            nms_distance=scale_point((90, 60), self.screen_size),
        )

    def find_confirm_button(self, screenshot: np.ndarray, threshold: float) -> MatchPoint | None:
        """Return the visible popup confirm button, if any."""

        matches = self.find_template(
            screenshot,
            self.confirm_template,
            self.confirm_region,
            threshold=threshold,
            nms_distance=scale_point((260, 120), self.screen_size),
        )
        return matches[0] if matches else None

    @staticmethod
    def find_template(
        screenshot: np.ndarray,
        template: np.ndarray,
        region: tuple[int, int, int, int],
        *,
        threshold: float,
        nms_distance: tuple[int, int],
    ) -> list[MatchPoint]:
        """Find one template inside a bounded screen region."""

        left, top, right, bottom = region
        search = screenshot[top:bottom, left:right]
        if search.shape[0] < template.shape[0] or search.shape[1] < template.shape[1]:
            return []

        result = cv2.matchTemplate(search, template, cv2.TM_CCOEFF_NORMED)
        ys, xs = np.where(result >= threshold)
        candidates = sorted(
            (
                MatchPoint(
                    x=left + int(x) + template.shape[1] // 2,
                    y=top + int(y) + template.shape[0] // 2,
                    score=float(result[y, x]),
                )
                for y, x in zip(ys, xs)
            ),
            key=lambda point: point.score,
            reverse=True,
        )

        keep: list[MatchPoint] = []
        nms_x, nms_y = nms_distance
        for point in candidates:
            if all(abs(point.x - kept.x) > nms_x or abs(point.y - kept.y) > nms_y for kept in keep):
                keep.append(point)

        return sorted(keep, key=lambda point: (point.y, point.x))


class HeartSenderBot:
    """Automate sending hearts from the current CookieRun friends list."""

    def __init__(self, adb: AdbClient, args: argparse.Namespace, logger: logging.Logger) -> None:
        self.adb = adb
        self.args = args
        self.logger = logger
        self.screen_size = adb.screen_size()
        self.matcher = UiMatcher(self.screen_size)

    def run(self) -> int:
        """Send hearts until no send buttons are found after several scrolls."""

        if self.args.dry_run:
            return self.preview_current_screen()

        sent = 0
        empty_scrolls = 0

        self.dismiss_possible_popup()
        while self.args.max_sends <= 0 or sent < self.args.max_sends:
            screenshot = self.capture_screen()
            confirm = self.matcher.find_confirm_button(screenshot, self.args.confirm_threshold)
            if confirm:
                self.tap(confirm.x, confirm.y, "confirm")
                time.sleep(self.args.after_confirm_delay)
                continue

            buttons = self.matcher.find_send_buttons(screenshot, self.args.send_threshold)
            if buttons:
                empty_scrolls = 0
                target = buttons[0]
                self.tap(target.x, target.y, f"send heart score={target.score:.3f}")
                sent += 1
                self.confirm_send_flow()
                self.logger.info("Sent hearts: %s", sent)
                continue

            empty_scrolls += 1
            if empty_scrolls > self.args.max_empty_scrolls:
                break

            self.logger.info("No send button visible. Scrolling down (%s/%s)", empty_scrolls, self.args.max_empty_scrolls)
            self.scroll_down()
            time.sleep(self.args.after_scroll_delay)

        self.logger.info("Done. Total sent: %s", sent)
        return sent

    def preview_current_screen(self) -> int:
        """Log what the bot sees on the current screen without touching it."""

        screenshot = self.capture_screen()
        confirm = self.matcher.find_confirm_button(screenshot, self.args.confirm_threshold)
        buttons = self.matcher.find_send_buttons(screenshot, self.args.send_threshold)
        if confirm:
            self.logger.info("DRY RUN: confirm button visible at %s,%s score=%.3f", confirm.x, confirm.y, confirm.score)
        for button in buttons:
            self.logger.info("DRY RUN: send button visible at %s,%s score=%.3f", button.x, button.y, button.score)
        if not confirm and not buttons:
            self.logger.info("DRY RUN: no send or confirm button found on the current screen")
        return 0

    def confirm_send_flow(self) -> None:
        """Confirm the send dialog and the message-sent dialog when they appear."""

        deadline = time.monotonic() + self.args.confirm_timeout
        confirmed = 0
        time.sleep(self.args.after_send_tap_delay)

        while time.monotonic() < deadline and confirmed < 2:
            screenshot = self.capture_screen()
            button = self.matcher.find_confirm_button(screenshot, self.args.confirm_threshold)
            if not button:
                time.sleep(0.25)
                continue

            self.tap(button.x, button.y, "confirm popup")
            confirmed += 1
            time.sleep(self.args.after_confirm_delay)

    def dismiss_possible_popup(self) -> None:
        """Close a leftover confirm popup from a previous interrupted run."""

        for _ in range(2):
            screenshot = self.capture_screen()
            button = self.matcher.find_confirm_button(screenshot, self.args.confirm_threshold)
            if not button:
                return
            self.tap(button.x, button.y, "dismiss popup")
            time.sleep(self.args.after_confirm_delay)

    def scroll_down(self) -> None:
        """Swipe the friends list down to reveal lower rows."""

        x1, y1 = scale_point((650, 875), self.screen_size)
        x2, y2 = scale_point((650, 455), self.screen_size)
        self.logger.debug("swipe %s,%s -> %s,%s", x1, y1, x2, y2)
        if not self.args.dry_run:
            self.adb.swipe(x1, y1, x2, y2, self.args.swipe_duration_ms)

    def tap(self, x: int, y: int, label: str) -> None:
        """Tap unless dry-run mode is enabled."""

        self.logger.info("Tap %s at %s,%s", label, x, y)
        if not self.args.dry_run:
            self.adb.tap(x, y)

    def capture_screen(self) -> np.ndarray:
        """Capture and decode the current emulator screenshot."""

        data = self.adb.screenshot_png()
        if self.args.save_screenshots:
            SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
            path = SCREENSHOT_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns()}.png"
            path.write_bytes(data)

        array = np.frombuffer(data, dtype=np.uint8)
        screenshot = cv2.imdecode(array, cv2.IMREAD_COLOR)
        if screenshot is None:
            raise RuntimeError("Cannot decode adb screenshot")
        return screenshot


def scale_point(point: tuple[int, int], size: tuple[int, int]) -> tuple[int, int]:
    """Scale a 1920x1080 point to the current screen size."""

    ref_w, ref_h = REFERENCE_SIZE
    width, height = size
    return round(point[0] * width / ref_w), round(point[1] * height / ref_h)


def scale_rect(rect: tuple[int, int, int, int], size: tuple[int, int]) -> tuple[int, int, int, int]:
    """Scale a 1920x1080 rectangle to the current screen size."""

    left, top = scale_point((rect[0], rect[1]), size)
    right, bottom = scale_point((rect[2], rect[3]), size)
    return left, top, right, bottom


def setup_logging(verbose: bool) -> logging.Logger:
    """Configure console and file logging."""

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    logger.addHandler(console)

    file_handler = logging.FileHandler(STATE_DIR / "bot.log", encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    return logger


def parse_args() -> argparse.Namespace:
    """Parse command-line options."""

    parser = argparse.ArgumentParser(description="Send CookieRun hearts from the friends list.")
    parser.add_argument("--dry-run", action="store_true", help="detect and log actions without tapping")
    parser.add_argument("--verbose", action="store_true", help="show debug logs")
    parser.add_argument("--save-screenshots", action="store_true", help="save adb screenshots under state/screenshots")
    parser.add_argument("--max-sends", type=int, default=int(os.getenv("MAX_SENDS", "0")), help="0 means unlimited")
    parser.add_argument("--max-empty-scrolls", type=int, default=int(os.getenv("MAX_EMPTY_SCROLLS", "4")))
    parser.add_argument("--send-threshold", type=float, default=float(os.getenv("SEND_THRESHOLD", "0.82")))
    parser.add_argument("--confirm-threshold", type=float, default=float(os.getenv("CONFIRM_THRESHOLD", "0.86")))
    parser.add_argument("--after-send-tap-delay", type=float, default=float(os.getenv("AFTER_SEND_TAP_DELAY", "0.65")))
    parser.add_argument("--after-confirm-delay", type=float, default=float(os.getenv("AFTER_CONFIRM_DELAY", "0.75")))
    parser.add_argument("--after-scroll-delay", type=float, default=float(os.getenv("AFTER_SCROLL_DELAY", "0.9")))
    parser.add_argument("--confirm-timeout", type=float, default=float(os.getenv("CONFIRM_TIMEOUT", "5.0")))
    parser.add_argument("--swipe-duration-ms", type=int, default=int(os.getenv("SWIPE_DURATION_MS", "450")))
    return parser.parse_args()


def main() -> int:
    """Run the send-heart bot."""

    args = parse_args()
    logger = setup_logging(args.verbose)

    try:
        adb = AdbClient()
        serial = adb.ensure_device()
        logger.info("Using adb: %s", adb.adb_path)
        logger.info("Using device: %s", serial)
        logger.info("Screen size: %sx%s", *adb.screen_size())
        if args.dry_run:
            logger.info("DRY RUN: no taps or swipes will be sent")

        bot = HeartSenderBot(adb, args, logger)
        bot.run()
        return 0
    except KeyboardInterrupt:
        logger.warning("Interrupted")
        return 130
    except (AdbError, RuntimeError, OSError) as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
