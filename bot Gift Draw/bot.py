"""ADB bot that automates CookieRun Gift Draw.

Start from the Gift Draw popup. The bot detects the visible Gift Draw screen,
taps Draw, picks a random gift box, and either draws again or confirms the
reward depending on available controls and the configured draw limit.
"""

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
REFERENCE_DIR = PROJECT_DIR / "Gift Draw origin"
REFERENCE_SIZE = (1920, 1080)

ADB_PATH = os.getenv("ADB_PATH", "").strip()
ADB_SERIAL = os.getenv("ADB_SERIAL", "").strip()
TOUCH_HOLD_MS_RANGE = (45, 95)

LOGGER_NAME = "cookierun_gift_draw_bot"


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
            timeout=15,
        )
        if check and result.returncode != 0:
            raise AdbError(result.stderr.strip() or result.stdout.strip())
        return result

    def run_bytes(self, args: list[str], *, check: bool = True) -> bytes:
        cmd = [self.adb_path]
        if self.serial:
            cmd.extend(["-s", self.serial])
        cmd.extend(args)

        result = subprocess.run(cmd, capture_output=True, check=False, timeout=15)
        if check and result.returncode != 0:
            raise AdbError(result.stderr.decode("utf-8", "replace").strip())
        return result.stdout

    def ensure_device(self) -> str:
        result = self.run(["devices"], check=True)
        devices: list[str] = []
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
            raise AdbError("Multiple adb devices found. Set ADB_SERIAL to one of: " + ", ".join(devices))

        self.serial = devices[0]
        return self.serial

    def screen_size(self) -> tuple[int, int]:
        if self._screen_size:
            return self._screen_size

        result = self.run(["shell", "wm", "size"])
        match = re.search(r"Physical size:\s*(\d+)x(\d+)", result.stdout)
        if not match:
            raise AdbError(f"Cannot parse screen size: {result.stdout!r}")
        self._screen_size = (int(match.group(1)), int(match.group(2)))
        return self._screen_size

    def tap(self, x: int, y: int) -> None:
        hold_ms = random.randint(*TOUCH_HOLD_MS_RANGE)
        self.run(["shell", "input", "swipe", str(x), str(y), str(x), str(y), str(hold_ms)])

    def screenshot_png(self) -> bytes:
        data = self.run_bytes(["exec-out", "screencap", "-p"])
        if not data.startswith(b"\x89PNG"):
            data = data.replace(b"\r\n", b"\n")
        return data


@dataclass(frozen=True)
class ClickRect:
    left: int
    top: int
    right: int
    bottom: int

    def random_point(self, screen_size: tuple[int, int]) -> tuple[int, int]:
        x = random.randint(min(self.left, self.right), max(self.left, self.right))
        y = random.randint(min(self.top, self.bottom), max(self.top, self.bottom))
        return scale_point((x, y), screen_size)


@dataclass(frozen=True)
class UiStep:
    step_id: str
    name: str
    image: str
    template_crop: tuple[int, int, int, int]
    search_region: tuple[int, int, int, int]
    click_rects: tuple[ClickRect, ...]
    threshold: float
    after_delay: float
    priority: int


@dataclass(frozen=True)
class Match:
    step: UiStep
    x: int
    y: int
    score: float


STEPS: tuple[UiStep, ...] = (
    UiStep(
        "result_draw_again",
        "Result: Draw again",
        "3.png",
        (1010, 790, 1385, 925),
        (900, 700, 1480, 980),
        (ClickRect(990, 790, 1405, 930),),
        0.82,
        1.0,
        120,
    ),
    UiStep(
        "pick_box",
        "Pick a gift box",
        "2.png",
        (760, 230, 1150, 315),
        (650, 170, 1270, 370),
        (
            ClickRect(360, 380, 630, 620),
            ClickRect(860, 370, 1065, 630),
            ClickRect(1285, 390, 1560, 625),
            ClickRect(610, 720, 855, 955),
            ClickRect(1030, 790, 1350, 925),
        ),
        0.82,
        1.6,
        110,
    ),
    UiStep(
        "result_confirm",
        "Result: Confirm",
        "4.png",
        (760, 795, 1165, 930),
        (640, 720, 1280, 980),
        (ClickRect(760, 795, 1165, 930),),
        0.82,
        1.0,
        90,
    ),
    UiStep(
        "main_draw",
        "Gift Draw: Draw",
        "1.png",
        (1220, 850, 1545, 985),
        (1080, 760, 1660, 1030),
        (ClickRect(1205, 850, 1605, 985),),
        0.82,
        1.2,
        80,
    ),
)


class GiftDrawMatcher:
    """Match Gift Draw controls against the current emulator screenshot."""

    def __init__(self, screen_size: tuple[int, int]) -> None:
        self.screen_size = screen_size
        self.templates: dict[str, np.ndarray] = {}
        for step in STEPS:
            image = cv2.imread(str(REFERENCE_DIR / step.image), cv2.IMREAD_COLOR)
            if image is None:
                raise RuntimeError(f"Cannot read reference image: {REFERENCE_DIR / step.image}")
            left, top, right, bottom = step.template_crop
            crop = image[top:bottom, left:right]
            width, height = screen_size
            scaled_w = max(1, round(crop.shape[1] * width / REFERENCE_SIZE[0]))
            scaled_h = max(1, round(crop.shape[0] * height / REFERENCE_SIZE[1]))
            self.templates[step.step_id] = cv2.resize(crop, (scaled_w, scaled_h), interpolation=cv2.INTER_AREA)

    def scores(self, screenshot: np.ndarray) -> list[Match]:
        matches: list[Match] = []
        for step in STEPS:
            score = self.score_step(step, screenshot)
            x, y = step.click_rects[0].random_point(self.screen_size)
            matches.append(Match(step, x, y, score))
        return matches

    def best_match(self, screenshot: np.ndarray) -> Match | None:
        candidates = [match for match in self.scores(screenshot) if match.score >= match.step.threshold]
        if not candidates:
            return None
        return sorted(candidates, key=lambda match: (match.step.priority, match.score), reverse=True)[0]

    def score_step(self, step: UiStep, screenshot: np.ndarray) -> float:
        template = self.templates[step.step_id]
        left, top, right, bottom = scale_rect(step.search_region, self.screen_size)
        left = max(0, left)
        top = max(0, top)
        right = min(screenshot.shape[1], right)
        bottom = min(screenshot.shape[0], bottom)
        search = screenshot[top:bottom, left:right]
        if search.shape[0] < template.shape[0] or search.shape[1] < template.shape[1]:
            return 0.0

        result = cv2.matchTemplate(search, template, cv2.TM_CCOEFF_NORMED)
        return float(result.max())

    def random_click_for(self, step: UiStep) -> tuple[int, int]:
        return random.choice(step.click_rects).random_point(self.screen_size)


class GiftDrawBot:
    """Automate the Gift Draw popup."""

    def __init__(self, adb: AdbClient, args: argparse.Namespace, logger: logging.Logger) -> None:
        self.adb = adb
        self.args = args
        self.logger = logger
        self.screen_size = adb.screen_size()
        self.matcher = GiftDrawMatcher(self.screen_size)

    def run(self) -> int:
        if self.args.dry_run:
            return self.preview_current_screen()

        draws_started = 0
        idle_scans = 0

        while self.args.max_draws <= 0 or draws_started < self.args.max_draws:
            screenshot = self.capture_screen()
            match = self.matcher.best_match(screenshot)
            if not match:
                idle_scans += 1
                self.logger.info("No Gift Draw control found (%s/%s)", idle_scans, self.args.max_idle_scans)
                if idle_scans >= self.args.max_idle_scans:
                    break
                time.sleep(self.args.scan_interval)
                continue

            idle_scans = 0
            step = match.step

            if step.step_id == "result_draw_again" and self.reached_max_draws(draws_started):
                confirm = self.find_named_step(screenshot, "result_confirm")
                if confirm:
                    self.tap_step(confirm.step, f"{confirm.step.name} score={confirm.score:.3f}")
                break

            if step.step_id == "main_draw" and self.reached_max_draws(draws_started):
                break

            self.tap_step(step, f"{step.name} score={match.score:.3f}")
            if step.step_id in {"main_draw", "result_draw_again"}:
                draws_started += 1
                self.logger.info("Draws started: %s", draws_started)

            time.sleep(step.after_delay)

        self.logger.info("Done. Draws started: %s", draws_started)
        return draws_started

    def preview_current_screen(self) -> int:
        screenshot = self.capture_screen()
        matches = sorted(self.matcher.scores(screenshot), key=lambda match: match.score, reverse=True)
        for match in matches:
            marker = "MATCH" if match.score >= match.step.threshold else "score"
            self.logger.info(
                "DRY RUN: %s %s=%.3f threshold=%.2f",
                match.step.name,
                marker,
                match.score,
                match.step.threshold,
            )
        best = self.matcher.best_match(screenshot)
        if best:
            x, y = self.matcher.random_click_for(best.step)
            self.logger.info("DRY RUN: would tap %s at %s,%s", best.step.name, x, y)
        else:
            self.logger.info("DRY RUN: no Gift Draw screen matched")
        return 0

    def reached_max_draws(self, draws_started: int) -> bool:
        return self.args.max_draws > 0 and draws_started >= self.args.max_draws

    def find_named_step(self, screenshot: np.ndarray, step_id: str) -> Match | None:
        for match in self.matcher.scores(screenshot):
            if match.step.step_id == step_id and match.score >= match.step.threshold:
                return match
        return None

    def tap_step(self, step: UiStep, label: str) -> None:
        x, y = self.matcher.random_click_for(step)
        self.logger.info("Tap %s at %s,%s", label, x, y)
        self.adb.tap(x, y)

    def capture_screen(self) -> np.ndarray:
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
    ref_w, ref_h = REFERENCE_SIZE
    width, height = size
    return round(point[0] * width / ref_w), round(point[1] * height / ref_h)


def scale_rect(rect: tuple[int, int, int, int], size: tuple[int, int]) -> tuple[int, int, int, int]:
    left, top = scale_point((rect[0], rect[1]), size)
    right, bottom = scale_point((rect[2], rect[3]), size)
    return left, top, right, bottom


def decode_image(path: Path) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise RuntimeError(f"Cannot read image: {path}")
    return image


def test_reference_images(logger: logging.Logger) -> int:
    matcher = GiftDrawMatcher(REFERENCE_SIZE)
    expected = {
        "1.png": "main_draw",
        "2.png": "pick_box",
        "3.png": "result_draw_again",
        "4.png": "result_confirm",
    }

    failures = 0
    for image_name, expected_step_id in expected.items():
        screenshot = decode_image(REFERENCE_DIR / image_name)
        best = matcher.best_match(screenshot)
        if not best:
            logger.error("%s -> no match, expected %s", image_name, expected_step_id)
            failures += 1
            continue
        logger.info("%s -> %s score=%.3f", image_name, best.step.step_id, best.score)
        if best.step.step_id != expected_step_id:
            failures += 1

    if failures:
        logger.error("Reference test failed: %s mismatch(es)", failures)
        return 1
    logger.info("Reference test passed.")
    return 0


def setup_logging(verbose: bool) -> logging.Logger:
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
    parser = argparse.ArgumentParser(description="Automate CookieRun Gift Draw from the Gift Draw popup.")
    parser.add_argument("--dry-run", action="store_true", help="detect and log actions without tapping")
    parser.add_argument("--verbose", action="store_true", help="show debug logs")
    parser.add_argument("--save-screenshots", action="store_true", help="save adb screenshots under state/screenshots")
    parser.add_argument("--test-images", action="store_true", help="test matching against bundled reference screenshots")
    parser.add_argument("--max-draws", type=int, default=int(os.getenv("MAX_DRAWS", "0")), help="0 means unlimited")
    parser.add_argument("--max-idle-scans", type=int, default=int(os.getenv("MAX_IDLE_SCANS", "8")))
    parser.add_argument("--scan-interval", type=float, default=float(os.getenv("SCAN_INTERVAL", "0.6")))
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logger = setup_logging(args.verbose)

    try:
        if args.test_images:
            return test_reference_images(logger)

        adb = AdbClient()
        serial = adb.ensure_device()
        logger.info("Using adb: %s", adb.adb_path)
        logger.info("Using device: %s", serial)
        logger.info("Screen size: %sx%s", *adb.screen_size())
        if args.dry_run:
            logger.info("DRY RUN: no taps will be sent")

        bot = GiftDrawBot(adb, args, logger)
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
