"""PySide6 GUI for CookieRun farm tapping through ADB.

The bot detects known game screens from reference screenshots and taps a
random point inside the configured target area for that screen.
"""

from __future__ import annotations

import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import csv
import traceback
import warnings
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PySide6.QtCore import QLocale, QObject, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


PROJECT_DIR = Path(__file__).resolve().parent
WORKSPACE_DIR = PROJECT_DIR.parent.parent
SEND_HEART_DIR = WORKSPACE_DIR / "bot send heart"
GIFT_DRAW_DIR = WORKSPACE_DIR / "bot Gift Draw"
RELIC_DIR = WORKSPACE_DIR / "relic"
RELIC_ORIGIN_DIR = WORKSPACE_DIR / "relic_origin"
RECONNECTION_DIR = WORKSPACE_DIR / "reconnection"
RECONNECTION_ORIGIN_DIR = WORKSPACE_DIR / "reconnection_origin"
STATE_DIR = PROJECT_DIR / "state"
CONFIG_PATH = STATE_DIR / "farm_gui_config.json"
ORIGIN_DIR = PROJECT_DIR / "img_farm_origin"
ANNOTATED_DIR = PROJECT_DIR / "img_farm"
REFERENCE_SIZE = (1920, 1080)
APP_LOCALE = QLocale(QLocale.English, QLocale.UnitedStates)
RESULT_DIR = STATE_DIR / "results"
RESULT_CSV = STATE_DIR / "results.csv"
RESULT_SUMMARY = STATE_DIR / "results.md"
RESULT_CROPS = {
    "score": (620, 285, 1320, 430),
    "mystery_box": (1570, 300, 1710, 410),
    "coins": (1450, 560, 1715, 655),
    "xp": (1500, 685, 1715, 780),
}
APP_LOG = STATE_DIR / "farm_gui.log"
OCR_READER: Any | None = None
OCR_IMPORT_ERROR_LOGGED = False
CRYSTAL_PROGRESS_CROP = (710, 95, 890, 205)
RELIC_OPEN_TARGET_RECT = (645, 105, 735, 190)
RELIC_AFTER_OPEN_SCREENSHOT = STATE_DIR / "relic_after_open.png"
RELIC_AFTER_CLAIM_SCREENSHOT = STATE_DIR / "relic_after_claim.png"
RELIC_AFTER_OPEN_SAVE_DELAY = 1.5
RELIC_AFTER_OPEN_BACK_DELAY = 8.0
RELIC_AFTER_CLAIM_SAVE_DELAY = 1.5
RELIC_AFTER_CLAIM_BACK_DELAY = 10.0
RELIC_OPEN_FLOW_STEP_IDS = {
    "relic_claim",
    "relic_reward_confirm",
    "box_confirm",
    "challenge_reward_confirm",
    "level_up_confirm",
}
RELIC_AFTER_CLAIM_STEP_IDS = {
    "relic_reward_confirm",
    "box_confirm",
    "challenge_reward_confirm",
    "level_up_confirm",
}
RELIC_CLOSE_STEP_IDS = {"relic_close"}
CRYSTAL_CHECK_SCREEN_IDS = {
    "main_play",
    "boost_item",
    "multi",
    "multi_buy",
    "boost_ready_play",
}
BLOCKING_POPUP_STEP_IDS = {
    "friend_info_close",
    "fortune_bakery_close",
    "send_life_cancel",
    "mailbox_close",
    "challenge_reward_confirm",
    "level_up_confirm",
    "reconnection_restart_confirm",
    "reconnection_retry_confirm",
    "previous_results_confirm",
}
RELAY_SOFT_THRESHOLD = 0.5
DESKTOP_RELAY_THRESHOLD = 0.62
VIDEO_RELAY_THRESHOLD = 0.58
DESKTOP_RELAY_SLOW_SCAN_INTERVAL = 1.0
DESKTOP_RELAY_POLL_INTERVAL = 0.03
TOUCH_HOLD_MS_RANGE = (45, 95)
RELAY_TOUCH_HOLD_MS_RANGE = (35, 65)
RECONNECT_INITIAL_DELAY = 1.0
RECONNECT_MAX_DELAY = 8.0
RECONNECT_LOG_INTERVAL = 5.0

warnings.filterwarnings(
    "ignore",
    message="'pin_memory' argument is set as true but no accelerator is found.*",
    category=UserWarning,
)


def write_app_log(message: str) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        with APP_LOG.open("a", encoding="utf-8") as log_file:
            log_file.write(message + "\n")
    except OSError:
        pass


def log_unhandled_exception(exc_type: type[BaseException], exc: BaseException, tb: Any) -> None:
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    write_app_log(text.rstrip())
    sys.__excepthook__(exc_type, exc, tb)


class AdbError(RuntimeError):
    """Raised when adb cannot complete a command."""


class AdbClient:
    """Small ADB wrapper for LDPlayer automation."""

    def __init__(self, adb_path: str | None = None, serial: str | None = None) -> None:
        self.adb_path = adb_path or self.find_adb()
        self.serial = serial or os.getenv("ADB_SERIAL", "").strip()
        self._screen_size: tuple[int, int] | None = None

    @staticmethod
    def find_adb() -> str:
        candidates = [
            os.getenv("ADB_PATH", "").strip(),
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
        raise AdbError("adb.exe not found. Set ADB_PATH or choose adb.exe in the GUI.")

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
            raise AdbError("Multiple adb devices found. Put one serial in the Serial box.")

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

    def tap(self, x: int, y: int, hold_range: tuple[int, int] | None = None) -> None:
        hold_min, hold_max = hold_range or TOUCH_HOLD_MS_RANGE
        hold_ms = random.randint(hold_min, hold_max)
        self.run(
            [
                "shell",
                "input",
                "swipe",
                str(x),
                str(y),
                str(x),
                str(y),
                str(hold_ms),
            ]
        )

    def screenshot_png(self) -> bytes:
        data = self.run_bytes(["exec-out", "screencap", "-p"])
        if not data.startswith(b"\x89PNG"):
            data = data.replace(b"\r\n", b"\n")
        return data


@dataclass
class ClickArea:
    kind: str
    x1: int
    y1: int
    x2: int
    y2: int

    def random_point(self, screen_size: tuple[int, int]) -> tuple[int, int]:
        if self.kind == "circle":
            cx, cy, radius = self.x1, self.y1, max(1, self.x2)
            angle = random.random() * math.tau
            distance = math.sqrt(random.random()) * radius
            x = cx + math.cos(angle) * distance
            y = cy + math.sin(angle) * distance
            return scale_point((round(x), round(y)), screen_size)

        x = random.randint(min(self.x1, self.x2), max(self.x1, self.x2))
        y = random.randint(min(self.y1, self.y2), max(self.y1, self.y2))
        return scale_point((x, y), screen_size)

    def label(self) -> str:
        if self.kind == "circle":
            return f"circle cx={self.x1}, cy={self.y1}, r={self.x2}"
        return f"rect {self.x1},{self.y1} -> {self.x2},{self.y2}"


@dataclass
class BotStep:
    step_id: str
    name: str
    image: str
    detect_rect: tuple[int, int, int, int]
    click_area: ClickArea
    threshold: float = 0.82
    delay_min: float = 0.15
    delay_max: float = 0.35
    after_delay: float = 0.8
    priority: int = 50
    enabled: bool = True


DEFAULT_STEPS: list[BotStep] = [
    BotStep(
        "main_play",
        "Main screen: Play",
        "1.png",
        (1136, 902, 1736, 1034),
        ClickArea("rect", 1136, 902, 1736, 1034),
        priority=60,
    ),
    BotStep(
        "boost_item",
        "Boost screen: select item",
        "2.png",
        (696, 790, 905, 1000),
        ClickArea("circle", 800, 898, 95, 0),
        priority=70,
    ),
    BotStep(
        "multi",
        "Random Boost: Multi",
        "3.png",
        (1578, 246, 1713, 361),
        ClickArea("circle", 1646, 302, 60, 0),
        priority=80,
    ),
    BotStep(
        "multi_buy",
        "Popup: Multi-Buy",
        "4.png",
        (784, 824, 1123, 939),
        ClickArea("rect", 784, 824, 1123, 939),
        threshold=0.8,
        priority=95,
    ),
    BotStep(
        "boost_ready_play",
        "Boost ready: Play",
        "5.png",
        (1074, 783, 1618, 847),
        ClickArea("rect", 1051, 856, 1649, 984),
        priority=90,
    ),
    BotStep(
        "relay_boost",
        "Run: Cookie Relay Boost",
        "6.png",
        (859, 396, 1099, 636),
        ClickArea("circle", 979, 516, 105, 0),
        threshold=0.78,
        delay_min=0.0,
        delay_max=0.05,
        after_delay=0.35,
        priority=96,
    ),
    BotStep(
        "result_ok",
        "Result: OK",
        "7.png",
        (480, 866, 913, 995),
        ClickArea("rect", 480, 866, 913, 995),
        priority=97,
    ),
    BotStep(
        "box_open_all",
        "Mystery Box: Open all",
        "8.png",
        (766, 896, 1159, 1029),
        ClickArea("rect", 766, 896, 1159, 1029),
        priority=98,
    ),
    BotStep(
        "box_confirm",
        "Reward: Confirm",
        "9.png",
        (762, 900, 1167, 1029),
        ClickArea("rect", 762, 900, 1167, 1029),
        priority=99,
    ),
    BotStep(
        "level_up_confirm",
        "Level up: Confirm",
        "10.png",
        (760, 889, 1167, 1023),
        ClickArea("rect", 760, 889, 1167, 1023),
        priority=100,
    ),
    BotStep(
        "challenge_reward_confirm",
        "Challenge reward: Confirm",
        "11.png",
        (575, 165, 1360, 260),
        ClickArea("rect", 742, 778, 1178, 923),
        threshold=0.8,
        priority=120,
    ),
    BotStep(
        "relic_full_open",
        "Relic full: open",
        "relic max.png",
        (730, 98, 856, 148),
        ClickArea("rect", 645, 105, 735, 190),
        threshold=0.72,
        delay_min=0.05,
        delay_max=0.12,
        after_delay=1.2,
        priority=150,
    ),
    BotStep(
        "relic_claim",
        "Relic: Claim",
        "relic gui.png",
        (775, 815, 1145, 930),
        ClickArea("rect", 775, 815, 1145, 930),
        threshold=0.78,
        delay_min=0.08,
        delay_max=0.18,
        after_delay=1.2,
        priority=151,
    ),
    BotStep(
        "relic_reward_confirm",
        "Relic reward: Confirm",
        "open reward.png",
        (740, 785, 1185, 935),
        ClickArea("rect", 740, 785, 1185, 935),
        threshold=0.76,
        delay_min=0.08,
        delay_max=0.18,
        after_delay=1.2,
        priority=152,
    ),
    BotStep(
        "relic_close",
        "Relic: Close",
        "relic gui.png",
        (1545, 185, 1675, 285),
        ClickArea("circle", 1612, 235, 45, 0),
        threshold=0.76,
        delay_min=0.08,
        delay_max=0.18,
        after_delay=0.8,
        priority=153,
    ),
    BotStep(
        "reconnection_restart_confirm",
        "Reconnect: restart game",
        "reconnection1.png",
        (560, 375, 1365, 760),
        ClickArea("rect", 745, 615, 1175, 760),
        threshold=0.78,
        delay_min=0.2,
        delay_max=0.45,
        after_delay=4.0,
        priority=300,
    ),
    BotStep(
        "reconnection_retry_confirm",
        "Reconnect: try again",
        "reconnection2.png",
        (560, 340, 1365, 760),
        ClickArea("rect", 745, 615, 1175, 760),
        threshold=0.78,
        delay_min=0.2,
        delay_max=0.45,
        after_delay=2.0,
        priority=300,
    ),
    BotStep(
        "previous_results_confirm",
        "Reconnect: previous results",
        "previous results.png",
        (560, 350, 1365, 755),
        ClickArea("rect", 735, 610, 1168, 755),
        threshold=0.78,
        delay_min=0.2,
        delay_max=0.45,
        after_delay=2.0,
        priority=300,
    ),
    BotStep(
        "friend_info_close",
        "Unexpected: Friend Info close",
        "Error1.png",
        (790, 82, 1135, 138),
        ClickArea("circle", 1638, 108, 45, 0),
        threshold=0.78,
        delay_min=0.05,
        delay_max=0.12,
        after_delay=0.55,
        priority=200,
    ),
    BotStep(
        "fortune_bakery_close",
        "Unexpected: Fortune Bakery close",
        "Error2.png",
        (760, 190, 1175, 250),
        ClickArea("circle", 1635, 254, 45, 0),
        threshold=0.78,
        delay_min=0.05,
        delay_max=0.12,
        after_delay=0.55,
        priority=200,
    ),
    BotStep(
        "send_life_cancel",
        "Unexpected: Send free life cancel",
        "Error3.png",
        (505, 615, 945, 765),
        ClickArea("rect", 505, 615, 945, 765),
        threshold=0.76,
        delay_min=0.05,
        delay_max=0.12,
        after_delay=0.55,
        priority=300,
    ),
    BotStep(
        "mailbox_close",
        "Unexpected: Mailbox close",
        "Error4.png",
        (820, 100, 1095, 150),
        ClickArea("circle", 1695, 132, 45, 0),
        threshold=0.78,
        delay_min=0.05,
        delay_max=0.12,
        after_delay=0.55,
        priority=200,
    ),
]


class ScreenMatcher:
    """Match reference crops against the current emulator screenshot."""

    def __init__(self, steps: list[BotStep], screen_size: tuple[int, int]) -> None:
        self.steps = steps
        self.screen_size = screen_size
        self.templates: dict[str, np.ndarray] = {}
        for step in steps:
            image_path = reference_image_path(step.image)
            image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
            if image is None:
                raise RuntimeError(f"Cannot read reference image: {image_path}")
            left, top, right, bottom = step.detect_rect
            crop = image[top:bottom, left:right]
            width = max(1, round(crop.shape[1] * screen_size[0] / REFERENCE_SIZE[0]))
            height = max(1, round(crop.shape[0] * screen_size[1] / REFERENCE_SIZE[1]))
            self.templates[step.step_id] = cv2.resize(crop, (width, height), interpolation=cv2.INTER_AREA)

    def scores(self, screenshot: np.ndarray) -> list[tuple[BotStep, float]]:
        scored: list[tuple[BotStep, float]] = []
        for step in self.steps:
            if not step.enabled:
                continue
            score = self.score_step(step, screenshot)
            scored.append((step, score))
        return scored

    def scores_for_ids(self, screenshot: np.ndarray, step_ids: set[str]) -> list[tuple[BotStep, float]]:
        scored: list[tuple[BotStep, float]] = []
        for step in self.steps:
            if not step.enabled or step.step_id not in step_ids:
                continue
            score = self.score_step(step, screenshot)
            scored.append((step, score))
        return scored

    def best_match(self, screenshot: np.ndarray) -> tuple[BotStep, float] | None:
        candidates = [
            (step, score)
            for step, score in self.scores(screenshot)
            if score >= step.threshold
        ]
        if not candidates:
            return None
        return sorted(candidates, key=lambda item: (item[0].priority, item[1]), reverse=True)[0]

    def score_step(self, step: BotStep, screenshot: np.ndarray) -> float:
        template = self.templates[step.step_id]
        left, top, right, bottom = inflate_rect(step.detect_rect, 80, 70)
        left, top = scale_point((left, top), self.screen_size)
        right, bottom = scale_point((right, bottom), self.screen_size)
        left = max(0, left)
        top = max(0, top)
        right = min(screenshot.shape[1], right)
        bottom = min(screenshot.shape[0], bottom)
        search = screenshot[top:bottom, left:right]
        if search.shape[0] < template.shape[0] or search.shape[1] < template.shape[1]:
            return 0.0

        result = cv2.matchTemplate(search, template, cv2.TM_CCOEFF_NORMED)
        return float(result.max())


class DesktopRelayDetector:
    """Fast desktop screenshot matcher for the short Cookie Relay Boost popup."""

    def __init__(self, relay_step: BotStep, screen_size: tuple[int, int]) -> None:
        image_path = reference_image_path(relay_step.image)
        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None:
            raise RuntimeError(f"Cannot read reference image: {image_path}")

        left, top, right, bottom = relay_step.detect_rect
        crop = image[top:bottom, left:right]
        base_w = max(1, round(crop.shape[1] * screen_size[0] / REFERENCE_SIZE[0]))
        base_h = max(1, round(crop.shape[0] * screen_size[1] / REFERENCE_SIZE[1]))
        base = cv2.resize(crop, (base_w, base_h), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(base, cv2.COLOR_BGR2GRAY)
        self.templates = []
        for scale in [0.55, 0.65, 0.75, 0.85, 1.0, 1.15]:
            width = max(24, round(gray.shape[1] * scale))
            height = max(24, round(gray.shape[0] * scale))
            self.templates.append(cv2.resize(gray, (width, height), interpolation=cv2.INTER_AREA))

    def score(self) -> float:
        try:
            from PIL import ImageGrab

            image = ImageGrab.grab()
            screenshot = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2GRAY)
            return self.score_image(screenshot)
        except Exception:
            write_app_log("Desktop relay detection failed:\n" + traceback.format_exc().rstrip())
            return 0.0

    def score_image(self, screenshot_gray: np.ndarray) -> float:
        best = 0.0
        for template in self.templates:
            if screenshot_gray.shape[0] < template.shape[0] or screenshot_gray.shape[1] < template.shape[1]:
                continue
            result = cv2.matchTemplate(screenshot_gray, template, cv2.TM_CCOEFF_NORMED)
            best = max(best, float(result.max()))
        return best


class AdbVideoStream:
    """Low-latency H.264 screen stream decoded to latest grayscale frame."""

    def __init__(self, adb: AdbClient, screen_size: tuple[int, int]) -> None:
        self.adb = adb
        self.screen_size = screen_size
        self.adb_process: subprocess.Popen[bytes] | None = None
        self.ffmpeg_process: subprocess.Popen[bytes] | None = None
        self.thread: threading.Thread | None = None
        self.lock = threading.Lock()
        self.latest_gray: np.ndarray | None = None
        self.latest_time = 0.0
        self.running = False

    def start(self) -> bool:
        if self.running:
            return True
        try:
            import imageio_ffmpeg

            width, height = self.screen_size
            adb_cmd = [self.adb.adb_path]
            if self.adb.serial:
                adb_cmd.extend(["-s", self.adb.serial])
            adb_cmd.extend(
                [
                    "exec-out",
                    "screenrecord",
                    "--output-format=h264",
                    "--size",
                    f"{width}x{height}",
                    "-",
                ]
            )

            ffmpeg_cmd = [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-loglevel",
                "error",
                "-fflags",
                "nobuffer",
                "-flags",
                "low_delay",
                "-probesize",
                "32",
                "-analyzeduration",
                "0",
                "-i",
                "pipe:0",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "bgr24",
                "pipe:1",
            ]

            self.adb_process = subprocess.Popen(
                adb_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            if not self.adb_process.stdout:
                self.stop()
                return False
            self.ffmpeg_process = subprocess.Popen(
                ffmpeg_cmd,
                stdin=self.adb_process.stdout,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            self.running = True
            self.thread = threading.Thread(target=self._reader, name="AdbVideoStream", daemon=True)
            self.thread.start()
            return True
        except Exception:
            write_app_log("Cannot start ADB video stream:\n" + traceback.format_exc().rstrip())
            self.stop()
            return False

    def _reader(self) -> None:
        width, height = self.screen_size
        frame_size = width * height * 3
        try:
            while self.running and self.ffmpeg_process and self.ffmpeg_process.stdout:
                data = read_exact(self.ffmpeg_process.stdout, frame_size)
                if len(data) != frame_size:
                    break
                frame = np.frombuffer(data, dtype=np.uint8).reshape((height, width, 3))
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                with self.lock:
                    self.latest_gray = gray
                    self.latest_time = time.monotonic()
        except Exception:
            write_app_log("ADB video stream reader failed:\n" + traceback.format_exc().rstrip())
        finally:
            self.running = False

    def score(self, detector: DesktopRelayDetector) -> float:
        with self.lock:
            if self.latest_gray is None or time.monotonic() - self.latest_time > 1.0:
                return 0.0
            frame = self.latest_gray.copy()
        return detector.score_image(frame)

    def stop(self) -> None:
        self.running = False
        for process in [self.ffmpeg_process, self.adb_process]:
            if process and process.poll() is None:
                process.terminate()
        self.ffmpeg_process = None
        self.adb_process = None


def read_exact(stream: Any, size: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < size:
        chunk = stream.read(size - len(chunks))
        if not chunk:
            break
        chunks.extend(chunk)
    return bytes(chunks)


class BotWorker(QObject):
    log = Signal(str)
    scores = Signal(dict)
    alert = Signal(str)
    finished = Signal()

    def __init__(
        self,
        steps: list[BotStep],
        adb_path: str,
        serial: str,
        scan_interval: float,
        max_actions: int,
        stop_on_max_crystal: bool,
        open_full_relic: bool,
        use_cookie_relay_boost: bool,
        fast_desktop_relay: bool,
        save_result_snapshots: bool,
        ocr_result_values_enabled: bool,
        fast_adb_video_relay: bool,
        relay_arm_delay: float,
    ) -> None:
        super().__init__()
        self.steps = steps
        self.adb_path = adb_path
        self.serial = serial
        self.scan_interval = scan_interval
        self.max_actions = max_actions
        self.stop_on_max_crystal = stop_on_max_crystal
        self.open_full_relic = open_full_relic
        self.use_cookie_relay_boost = use_cookie_relay_boost
        self.fast_desktop_relay = fast_desktop_relay
        self.save_result_snapshots = save_result_snapshots
        self.ocr_result_values_enabled = ocr_result_values_enabled
        self.fast_adb_video_relay = fast_adb_video_relay
        self.relay_arm_delay = relay_arm_delay
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def sleep(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while not self._stop and time.monotonic() < deadline:
            time.sleep(min(0.1, deadline - time.monotonic()))

    def step_allowed_by_options(self, step: BotStep) -> bool:
        if step.step_id == "relic_full_open":
            return self.open_full_relic or self.stop_on_max_crystal
        return True

    def run(self) -> None:
        try:
            adb: AdbClient | None = None
            screen_size: tuple[int, int] = REFERENCE_SIZE
            matcher: ScreenMatcher | None = None
            relay_step: BotStep | None = None
            desktop_relay_detector: DesktopRelayDetector | None = None
            adb_video_stream: AdbVideoStream | None = None

            def stop_video_stream() -> None:
                nonlocal adb_video_stream
                if adb_video_stream:
                    adb_video_stream.stop()
                    adb_video_stream = None

            def connect_runtime(reason: str, *, initial: bool = False) -> bool:
                nonlocal adb, screen_size, matcher, relay_step, desktop_relay_detector
                stop_video_stream()
                delay = RECONNECT_INITIAL_DELAY
                last_log = 0.0
                attempt = 1
                while not self._stop:
                    try:
                        new_adb = AdbClient(self.adb_path or None, self.serial or None)
                        device = new_adb.ensure_device()
                        new_screen_size = new_adb.screen_size()
                        new_matcher = ScreenMatcher(self.steps, new_screen_size)
                        new_relay_step = (
                            next((step for step in self.steps if step.step_id == "relay_boost" and step.enabled), None)
                            if self.use_cookie_relay_boost
                            else None
                        )
                        new_desktop_relay_detector = (
                            DesktopRelayDetector(new_relay_step, new_screen_size)
                            if (self.fast_desktop_relay or self.fast_adb_video_relay) and new_relay_step is not None
                            else None
                        )
                        adb = new_adb
                        screen_size = new_screen_size
                        matcher = new_matcher
                        relay_step = new_relay_step
                        desktop_relay_detector = new_desktop_relay_detector
                        prefix = "Using" if initial else "Reconnected to"
                        self.log.emit(f"{prefix} device {device}, screen {screen_size[0]}x{screen_size[1]}")
                        if initial:
                            self.log.emit(
                                "Relay detection: "
                                f"boost={'ON' if self.use_cookie_relay_boost else 'OFF'}, "
                                f"ADB video={'ON' if self.fast_adb_video_relay else 'OFF'}, "
                                f"desktop={'ON' if self.fast_desktop_relay else 'OFF'}"
                            )
                        if desktop_relay_detector:
                            if self.fast_adb_video_relay:
                                self.log.emit("Fast ADB video Relay detection is ON.")
                            if self.fast_desktop_relay:
                                self.log.emit("Fast desktop Relay detection is ON.")
                        return True
                    except (AdbError, subprocess.TimeoutExpired, OSError) as exc:
                        now = time.monotonic()
                        if now - last_log >= RECONNECT_LOG_INTERVAL:
                            self.log.emit(
                                f"{reason}. Reconnect attempt {attempt} failed: {exc}. "
                                f"Retrying in {delay:.1f}s..."
                            )
                            last_log = now
                        self.sleep(delay)
                        delay = min(RECONNECT_MAX_DELAY, delay * 1.5)
                        attempt += 1
                return False

            def capture_screenshot() -> np.ndarray | None:
                while not self._stop:
                    try:
                        if adb is None:
                            raise AdbError("ADB is not connected")
                        return decode_screenshot(adb.screenshot_png())
                    except (AdbError, subprocess.TimeoutExpired, RuntimeError, OSError, cv2.error) as exc:
                        if not connect_runtime(f"ADB screenshot failed: {exc}"):
                            return None
                return None

            def tap_adb(
                x: int,
                y: int,
                hold_range: tuple[int, int] | None = None,
            ) -> bool:
                while not self._stop:
                    try:
                        if adb is None:
                            raise AdbError("ADB is not connected")
                        adb.tap(x, y, hold_range=hold_range)
                        return True
                    except (AdbError, subprocess.TimeoutExpired, OSError) as exc:
                        if not connect_runtime(f"ADB tap failed: {exc}"):
                            return False
                return False

            def run_adb(args: list[str], *, check: bool = True) -> bool:
                while not self._stop:
                    try:
                        if adb is None:
                            raise AdbError("ADB is not connected")
                        adb.run(args, check=check)
                        return True
                    except (AdbError, subprocess.TimeoutExpired, OSError) as exc:
                        if not connect_runtime(f"ADB command failed: {exc}"):
                            return False
                return False

            if not connect_runtime("ADB connection failed", initial=True):
                return

            actions = 0
            last_result_save = 0.0
            last_crystal_check = 0.0
            last_slow_run_scan = 0.0
            last_desktop_relay_log = 0.0
            run_started_at = 0.0
            last_relay_arm_log = 0.0
            relic_opened_at = 0.0
            relic_claimed_at = 0.0
            relic_needs_close = False
            relic_unknown_saved = False
            relic_claim_unknown_saved = False
            waiting_for_boost_roll = False
            waiting_for_run_event = False
            relay_boost_used = False
            while not self._stop:
                relay_armed = (
                    relay_step is None
                    or relay_boost_used
                    or not waiting_for_run_event
                    or (run_started_at > 0 and time.monotonic() - run_started_at >= self.relay_arm_delay)
                )
                if (
                    waiting_for_run_event
                    and not relay_boost_used
                    and relay_armed
                    and relay_step
                    and desktop_relay_detector
                    and self.fast_adb_video_relay
                ):
                    if self.fast_adb_video_relay:
                        if adb_video_stream is None:
                            adb_video_stream = AdbVideoStream(adb, screen_size)
                            if adb_video_stream.start():
                                self.log.emit("ADB video stream started for Relay detection.")
                            else:
                                self.log.emit("ADB video stream failed. Falling back to ADB screenshots.")
                                adb_video_stream = None
                                self.fast_adb_video_relay = False
                        if adb_video_stream:
                            video_score = adb_video_stream.score(desktop_relay_detector)
                            now = time.monotonic()
                            if video_score >= VIDEO_RELAY_THRESHOLD:
                                wait_seconds = action_wait_seconds(relay_step)
                                x, y = relay_step.click_area.random_point(screen_size)
                                self.log.emit(
                                    f"Video-matched Cookie Relay Boost score={video_score:.3f}; "
                                    f"wait {wait_seconds:.2f}s; tap {x},{y}"
                                )
                                self.sleep(wait_seconds)
                                if self._stop:
                                    break
                                if not tap_adb(x, y, hold_range=RELAY_TOUCH_HOLD_MS_RANGE):
                                    break
                                relay_boost_used = True
                                actions += 1
                                self.log.emit("Cookie Relay Boost tapped. Waiting for Result without tapping.")
                                adb_video_stream.stop()
                                adb_video_stream = None
                                if self.max_actions > 0 and actions >= self.max_actions:
                                    self.log.emit(f"Reached max actions: {actions}")
                                    break
                                self.sleep(action_after_delay(relay_step))
                                continue
                            if now - last_desktop_relay_log >= 1.0:
                                self.log.emit(f"Fast ADB video Relay score={video_score:.3f}")
                                last_desktop_relay_log = now
                            if now - last_slow_run_scan < DESKTOP_RELAY_SLOW_SCAN_INTERVAL:
                                self.sleep(DESKTOP_RELAY_POLL_INTERVAL)
                                continue
                            last_slow_run_scan = now

                if (
                    waiting_for_run_event
                    and not relay_boost_used
                    and relay_armed
                    and relay_step
                    and desktop_relay_detector
                    and self.fast_desktop_relay
                ):
                    desktop_score = desktop_relay_detector.score()
                    now = time.monotonic()
                    if desktop_score >= DESKTOP_RELAY_THRESHOLD:
                        wait_seconds = action_wait_seconds(relay_step)
                        x, y = relay_step.click_area.random_point(screen_size)
                        self.log.emit(
                            f"Desktop-matched Cookie Relay Boost score={desktop_score:.3f}; "
                            f"wait {wait_seconds:.2f}s; tap {x},{y}"
                        )
                        self.sleep(wait_seconds)
                        if self._stop:
                            break
                        if not tap_adb(x, y, hold_range=RELAY_TOUCH_HOLD_MS_RANGE):
                            break
                        relay_boost_used = True
                        actions += 1
                        self.log.emit("Cookie Relay Boost tapped. Waiting for Result without tapping.")
                        if adb_video_stream:
                            adb_video_stream.stop()
                            adb_video_stream = None
                        if self.max_actions > 0 and actions >= self.max_actions:
                            self.log.emit(f"Reached max actions: {actions}")
                            break
                        self.sleep(action_after_delay(relay_step))
                        continue

                    if now - last_desktop_relay_log >= 1.0:
                        self.log.emit(f"Fast desktop Relay score={desktop_score:.3f}")
                        last_desktop_relay_log = now
                    if now - last_slow_run_scan < DESKTOP_RELAY_SLOW_SCAN_INTERVAL:
                        self.sleep(DESKTOP_RELAY_POLL_INTERVAL)
                        continue
                    last_slow_run_scan = now

                screenshot = capture_screenshot()
                if screenshot is None:
                    break
                if matcher is None:
                    if not connect_runtime("Screen matcher is not ready"):
                        break
                    continue
                blocking_scored = matcher.scores_for_ids(screenshot, BLOCKING_POPUP_STEP_IDS)
                blocking_candidates = [
                    (popup_step, popup_score)
                    for popup_step, popup_score in blocking_scored
                    if popup_score >= popup_step.threshold
                ]
                forced_match = (
                    sorted(
                        blocking_candidates,
                        key=lambda item: (item[0].priority, item[1]),
                        reverse=True,
                    )[0]
                    if blocking_candidates
                    else None
                )

                if forced_match:
                    scored = blocking_scored
                elif waiting_for_run_event:
                    watched_ids = (
                        {"relay_boost", "result_ok"}
                        if relay_step and not relay_boost_used and relay_armed
                        else {"result_ok"}
                    )
                    scored = matcher.scores_for_ids(screenshot, watched_ids)
                elif waiting_for_boost_roll:
                    scored = matcher.scores_for_ids(screenshot, {"boost_ready_play"})
                elif relic_needs_close:
                    scored = matcher.scores_for_ids(screenshot, RELIC_CLOSE_STEP_IDS)
                elif relic_claimed_at > 0:
                    scored = matcher.scores_for_ids(screenshot, RELIC_AFTER_CLAIM_STEP_IDS)
                elif relic_opened_at > 0:
                    scored = matcher.scores_for_ids(screenshot, RELIC_OPEN_FLOW_STEP_IDS)
                else:
                    scored = matcher.scores(screenshot)
                self.scores.emit({step.step_id: score for step, score in scored})
                score_map = {step.step_id: (step, score) for step, score in scored}

                if (
                    (self.stop_on_max_crystal or self.open_full_relic)
                    and not waiting_for_run_event
                    and should_check_crystal_progress(score_map)
                    and time.monotonic() - last_crystal_check >= 3.0
                ):
                    last_crystal_check = time.monotonic()
                    progress = read_crystal_progress(screenshot, screen_size)
                    if progress:
                        self.log.emit(f"Crystal progress: {progress}")
                    if is_full_progress(progress):
                        if self.open_full_relic:
                            x, y = random_reference_rect_point(RELIC_OPEN_TARGET_RECT, screen_size)
                            self.log.emit(f"Relic progress is full: {progress}. Tapping relic icon at {x},{y}")
                            if not tap_adb(x, y):
                                break
                            actions += 1
                            if self.max_actions > 0 and actions >= self.max_actions:
                                self.log.emit(f"Reached max actions: {actions}")
                                break
                            self.sleep(1.2)
                            continue
                        if self.stop_on_max_crystal:
                            message = f"Relic progress is full: {progress}. Bot stopped."
                            self.log.emit(message)
                            self.alert.emit(message)
                            break

                if forced_match:
                    step, score = forced_match
                    self.log.emit(f"Blocking popup detected: {step.name} score={score:.3f}")
                elif waiting_for_run_event:
                    if not relay_armed and not relay_boost_used:
                        remaining = max(0.0, self.relay_arm_delay - (time.monotonic() - run_started_at))
                        if time.monotonic() - last_relay_arm_log >= 2.0:
                            self.log.emit(
                                "Run is in progress. Relay detection is not armed yet; "
                                f"{remaining:.1f}s remaining"
                            )
                            last_relay_arm_log = time.monotonic()
                        self.sleep(min(self.scan_interval, 0.3))
                        continue

                    allowed_ids = ["relay_boost", "result_ok"] if relay_step and not relay_boost_used else ["result_ok"]
                    candidates = [
                        score_map[step_id]
                        for step_id in allowed_ids
                        if step_id in score_map
                        and score_map[step_id][1] >= run_wait_threshold(score_map[step_id][0])
                    ]
                    if candidates:
                        step, score = sorted(
                            candidates,
                            key=lambda item: (item[0].priority, item[1]),
                            reverse=True,
                        )[0]
                        if step.step_id == "relay_boost" and score < step.threshold:
                            self.log.emit(
                                f"Soft-matched Cookie Relay Boost score={score:.3f} "
                                f"(normal threshold={step.threshold:.2f})"
                            )
                    else:
                        relay_score = score_map.get("relay_boost", (None, 0.0))[1]
                        result_score = score_map.get("result_ok", (None, 0.0))[1]
                        self.log.emit(
                            "Run is in progress. Waiting without tapping; "
                            f"relay score={relay_score:.3f}, result score={result_score:.3f}"
                        )
                        self.sleep(min(self.scan_interval, 0.15))
                        continue
                elif waiting_for_boost_roll:
                    ready_step, ready_score = score_map.get("boost_ready_play", (None, 0.0))
                    if ready_step and ready_score >= ready_step.threshold:
                        step, score = ready_step, ready_score
                    else:
                        self.log.emit(
                            "Boost roll is running. Waiting for Play screen; "
                            f"ready score={ready_score:.3f}"
                        )
                        self.sleep(self.scan_interval)
                        continue
                else:
                    candidates = [
                        (step, score)
                        for step, score in scored
                        if score >= step.threshold and self.step_allowed_by_options(step)
                    ]
                    if not candidates:
                        best = max(scored, key=lambda item: item[1], default=None)
                        if best:
                            self.log.emit(f"No match. Best: {best[0].name} score={best[1]:.3f}")
                        if relic_opened_at > 0:
                            elapsed = time.monotonic() - relic_opened_at
                            if not relic_unknown_saved and elapsed >= RELIC_AFTER_OPEN_SAVE_DELAY:
                                save_debug_screenshot(screenshot, RELIC_AFTER_OPEN_SCREENSHOT)
                                relic_unknown_saved = True
                                self.log.emit(f"Saved relic after-open screen: {RELIC_AFTER_OPEN_SCREENSHOT}")
                            if elapsed >= RELIC_AFTER_OPEN_BACK_DELAY:
                                self.log.emit("Relic after-open screen is still unknown. Pressing Back to recover.")
                                run_adb(["shell", "input", "keyevent", "4"], check=False)
                                relic_opened_at = 0.0
                                relic_unknown_saved = False
                                self.sleep(1.0)
                                continue
                        if relic_claimed_at > 0:
                            elapsed = time.monotonic() - relic_claimed_at
                            if not relic_claim_unknown_saved and elapsed >= RELIC_AFTER_CLAIM_SAVE_DELAY:
                                save_debug_screenshot(screenshot, RELIC_AFTER_CLAIM_SCREENSHOT)
                                relic_claim_unknown_saved = True
                                self.log.emit(f"Saved relic after-claim screen: {RELIC_AFTER_CLAIM_SCREENSHOT}")
                            if elapsed >= RELIC_AFTER_CLAIM_BACK_DELAY:
                                self.log.emit("Relic after-claim screen is still unknown. Pressing Back to recover.")
                                run_adb(["shell", "input", "keyevent", "4"], check=False)
                                relic_claimed_at = 0.0
                                relic_claim_unknown_saved = False
                                self.sleep(1.0)
                                continue
                        self.sleep(self.scan_interval)
                        continue
                    step, score = sorted(
                        candidates,
                        key=lambda item: (item[0].priority, item[1]),
                        reverse=True,
                    )[0]
                    if step.step_id != "relic_full_open":
                        relic_opened_at = 0.0
                        relic_unknown_saved = False
                    if step.step_id not in RELIC_OPEN_FLOW_STEP_IDS and step.step_id != "relic_close":
                        relic_claimed_at = 0.0
                        relic_claim_unknown_saved = False

                if (
                    self.save_result_snapshots
                    and step.step_id == "result_ok"
                    and time.monotonic() - last_result_save > 5.0
                ):
                    result_path = save_result_snapshot(
                        screenshot,
                        screen_size,
                        ocr_values=self.ocr_result_values_enabled,
                    )
                    last_result_save = time.monotonic()
                    self.log.emit(f"Saved result: {result_path}")

                if step.step_id == "relic_full_open" and self.stop_on_max_crystal and not self.open_full_relic:
                    message = "Relic visual Get! button detected. Bot stopped."
                    self.log.emit(message)
                    self.alert.emit(message)
                    break

                wait_seconds = action_wait_seconds(step)
                x, y = step.click_area.random_point(screen_size)
                self.log.emit(
                    f"Matched {step.name} score={score:.3f}; "
                    f"wait {wait_seconds:.2f}s; tap {x},{y}"
                )
                self.sleep(wait_seconds)
                if self._stop:
                    break
                hold_range = RELAY_TOUCH_HOLD_MS_RANGE if step.step_id == "relay_boost" else None
                if not tap_adb(x, y, hold_range=hold_range):
                    break
                if step.step_id == "multi_buy":
                    waiting_for_boost_roll = True
                    self.log.emit("Multi-Buy tapped. No more taps until the selected boost is ready.")
                elif step.step_id == "boost_ready_play":
                    waiting_for_boost_roll = False
                    waiting_for_run_event = True
                    relay_boost_used = False
                    run_started_at = time.monotonic()
                    last_relay_arm_log = 0.0
                    if adb_video_stream:
                        adb_video_stream.stop()
                        adb_video_stream = None
                    self.log.emit(
                        (
                            "Play tapped. Waiting for Cookie Relay Boost or Result without tapping. "
                            f"Relay detection arms in {self.relay_arm_delay:.1f}s."
                        )
                        if relay_step
                        else "Play tapped. Cookie Relay Boost is OFF; waiting for Result without tapping."
                    )
                elif step.step_id == "relay_boost":
                    waiting_for_run_event = True
                    relay_boost_used = True
                    if adb_video_stream:
                        adb_video_stream.stop()
                        adb_video_stream = None
                    self.log.emit("Cookie Relay Boost tapped. Waiting for Result without tapping.")
                elif step.step_id == "result_ok":
                    waiting_for_run_event = False
                    relay_boost_used = False
                    run_started_at = 0.0
                    if adb_video_stream:
                        adb_video_stream.stop()
                        adb_video_stream = None
                elif step.step_id == "relic_full_open":
                    self.log.emit("Relic icon tapped from visual Get! match.")
                    relic_opened_at = time.monotonic()
                    relic_unknown_saved = False
                elif step.step_id == "relic_claim":
                    self.log.emit("Relic Claim tapped.")
                    relic_opened_at = 0.0
                    relic_claimed_at = time.monotonic()
                    relic_needs_close = False
                    relic_unknown_saved = False
                    relic_claim_unknown_saved = False
                elif step.step_id in {"relic_reward_confirm", "box_confirm", "challenge_reward_confirm", "level_up_confirm"}:
                    should_close_relic = step.step_id == "relic_reward_confirm" or relic_claimed_at > 0
                    relic_opened_at = 0.0
                    relic_claimed_at = 0.0
                    relic_needs_close = should_close_relic
                    relic_unknown_saved = False
                    relic_claim_unknown_saved = False
                    if relic_needs_close:
                        self.log.emit("Relic reward confirmed. Waiting to close Relic screen.")
                elif step.step_id == "relic_close":
                    self.log.emit("Relic screen closed. Resuming farm.")
                    relic_opened_at = 0.0
                    relic_claimed_at = 0.0
                    relic_needs_close = False
                    relic_unknown_saved = False
                    relic_claim_unknown_saved = False
                elif step.step_id in {
                    "reconnection_restart_confirm",
                    "reconnection_retry_confirm",
                    "previous_results_confirm",
                }:
                    self.log.emit("Game reconnection popup confirmed. Rescanning current game screen.")
                    waiting_for_boost_roll = False
                    waiting_for_run_event = False
                    relay_boost_used = False
                    run_started_at = 0.0
                    relic_opened_at = 0.0
                    relic_claimed_at = 0.0
                    relic_needs_close = False
                    relic_unknown_saved = False
                    relic_claim_unknown_saved = False
                    stop_video_stream()
                actions += 1
                if self.max_actions > 0 and actions >= self.max_actions:
                    self.log.emit(f"Reached max actions: {actions}")
                    break
                self.sleep(action_after_delay(step))
        except Exception as exc:
            self.log.emit(f"ERROR: {exc}")
            write_app_log(traceback.format_exc().rstrip())
        finally:
            try:
                if "adb_video_stream" in locals() and adb_video_stream:
                    adb_video_stream.stop()
            except Exception:
                pass
            self.finished.emit()


class ExternalBotWorker(QObject):
    log = Signal(str)
    finished = Signal(int)

    def __init__(self, command: list[str], workdir: Path, env: dict[str, str], name: str) -> None:
        super().__init__()
        self.command = command
        self.workdir = workdir
        self.env = env
        self.name = name
        self.process: subprocess.Popen[str] | None = None
        self._stop = False

    def stop(self) -> None:
        self._stop = True
        if self.process and self.process.poll() is None:
            self.log.emit(f"Stopping {self.name}...")
            self.process.terminate()

    def run(self) -> None:
        return_code = 1
        try:
            self.log.emit(f"{self.name} started.")
            self.process = subprocess.Popen(
                self.command,
                cwd=str(self.workdir),
                env=self.env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            assert self.process.stdout is not None
            for line in self.process.stdout:
                message = line.strip()
                if message:
                    self.log.emit(message)
            return_code = self.process.wait()
            if self._stop and return_code != 0:
                return_code = 0
        except Exception as exc:
            self.log.emit(f"ERROR: {self.name}: {exc}")
        finally:
            self.finished.emit(return_code)


def decode_screenshot(data: bytes) -> np.ndarray:
    array = np.frombuffer(data, dtype=np.uint8)
    screenshot = cv2.imdecode(array, cv2.IMREAD_COLOR)
    if screenshot is None:
        raise RuntimeError("Cannot decode adb screenshot")
    return screenshot


def save_result_snapshot(
    screenshot: np.ndarray,
    screen_size: tuple[int, int],
    *,
    ocr_values: bool = False,
) -> Path:
    """Save the result screen and useful value crops, then append a CSV row."""

    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)

    timestamp = time.strftime("%Y%m%d-%H%M%S")
    suffix = f"{timestamp}-{time.time_ns()}"
    full_path = RESULT_DIR / f"result-{suffix}.png"
    cv2.imwrite(str(full_path), screenshot)

    crop_paths: dict[str, Path] = {}
    for name, rect in RESULT_CROPS.items():
        left, top = scale_point((rect[0], rect[1]), screen_size)
        right, bottom = scale_point((rect[2], rect[3]), screen_size)
        left = max(0, min(left, screenshot.shape[1]))
        right = max(0, min(right, screenshot.shape[1]))
        top = max(0, min(top, screenshot.shape[0]))
        bottom = max(0, min(bottom, screenshot.shape[0]))
        crop = screenshot[top:bottom, left:right]
        crop_path = RESULT_DIR / f"result-{suffix}-{name}.png"
        cv2.imwrite(str(crop_path), crop)
        crop_paths[name] = crop_path

    values = ocr_result_values(screenshot, screen_size) if ocr_values else {}
    row = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "screen": f"{screen_size[0]}x{screen_size[1]}",
        "screenshot": short_state_path(full_path),
        "score_crop": short_state_path(crop_paths["score"]),
        "mystery_box_crop": short_state_path(crop_paths["mystery_box"]),
        "coins_crop": short_state_path(crop_paths["coins"]),
        "xp_crop": short_state_path(crop_paths["xp"]),
        "score": values.get("score", ""),
        "mystery_box": values.get("mystery_box", ""),
        "coins": values.get("coins", ""),
        "xp": values.get("xp", ""),
    }
    fieldnames = [
        "timestamp",
        "screen",
        "screenshot",
        "score_crop",
        "mystery_box_crop",
        "coins_crop",
        "xp_crop",
        "score",
        "mystery_box",
        "coins",
        "xp",
    ]
    is_new = not RESULT_CSV.exists()
    with RESULT_CSV.open("a", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        if is_new:
            writer.writeheader()
        writer.writerow(row)
    append_result_summary(row)
    return full_path


def ocr_result_values(screenshot: np.ndarray, screen_size: tuple[int, int]) -> dict[str, str]:
    """Read numeric Result values from the saved screen crop."""

    values: dict[str, str] = {}
    try:
        reader = get_ocr_reader()
        for name in ["score", "coins", "xp", "mystery_box"]:
            crop = crop_reference_rect(screenshot, RESULT_CROPS[name], screen_size)
            crop = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            allowlist = "0123456789,xX" if name == "mystery_box" else "0123456789,"
            result = reader.readtext(
                crop,
                allowlist=allowlist,
                detail=0,
                paragraph=False,
                min_size=5,
            )
            text = " ".join(result)
            if name == "mystery_box":
                value = clean_mystery_box_count(text)
            else:
                value = clean_number(text)
            if value:
                values[name] = value
    except Exception:
        write_app_log("OCR failed:\n" + traceback.format_exc().rstrip())
    return values


def get_ocr_reader() -> Any:
    global OCR_READER
    if OCR_READER is None:
        import easyocr

        OCR_READER = easyocr.Reader(["en"], gpu=False, verbose=False)
    return OCR_READER


def crop_reference_rect(
    screenshot: np.ndarray,
    rect: tuple[int, int, int, int],
    screen_size: tuple[int, int],
) -> np.ndarray:
    left, top = scale_point((rect[0], rect[1]), screen_size)
    right, bottom = scale_point((rect[2], rect[3]), screen_size)
    left = max(0, min(left, screenshot.shape[1]))
    right = max(0, min(right, screenshot.shape[1]))
    top = max(0, min(top, screenshot.shape[0]))
    bottom = max(0, min(bottom, screenshot.shape[0]))
    return screenshot[top:bottom, left:right]


def save_debug_screenshot(screenshot: np.ndarray, output_path: Path) -> None:
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(output_path), screenshot)
    except Exception:
        write_app_log("Debug screenshot save failed:\n" + traceback.format_exc().rstrip())


def clean_number(text: str) -> str:
    digits = re.sub(r"\D", "", text)
    return digits


def clean_mystery_box_count(text: str) -> str:
    match = re.search(r"[xX]\s*(\d+)", text)
    if match and 1 <= int(match.group(1)) <= 9:
        return match.group(1)
    return ""


def should_check_crystal_progress(score_map: dict[str, tuple[BotStep, float]]) -> bool:
    for step_id in CRYSTAL_CHECK_SCREEN_IDS:
        step_score = score_map.get(step_id)
        if step_score and step_score[1] >= 0.45:
            return True
    return False


def run_wait_threshold(step: BotStep) -> float:
    if step.step_id == "relay_boost":
        return min(step.threshold, RELAY_SOFT_THRESHOLD)
    return step.threshold


def action_wait_seconds(step: BotStep) -> float:
    if step.step_id == "relay_boost":
        return random.uniform(0.0, 0.05)
    return random.uniform(step.delay_min, step.delay_max)


def action_after_delay(step: BotStep) -> float:
    if step.step_id == "relay_boost":
        return min(step.after_delay, 0.35)
    return step.after_delay


def read_crystal_progress(screenshot: np.ndarray, screen_size: tuple[int, int]) -> str:
    global OCR_IMPORT_ERROR_LOGGED
    try:
        crop = crop_reference_rect(screenshot, CRYSTAL_PROGRESS_CROP, screen_size)
        crop = cv2.resize(crop, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
        result = get_ocr_reader().readtext(
            crop,
            allowlist="0123456789/",
            detail=0,
            paragraph=False,
            min_size=5,
        )
        text = "".join(result).replace(" ", "")
        match = re.search(r"(\d{1,4})/(\d{1,4})", text)
        if match:
            return f"{match.group(1)}/{match.group(2)}"
        digits = re.sub(r"\D", "", text)
        if len(digits) == 2:
            return f"{digits[0]}/{digits[1]}"
        if digits and len(digits) % 2 == 0:
            midpoint = len(digits) // 2
            left = digits[:midpoint]
            right = digits[midpoint:]
            if left == right:
                return f"{int(left)}/{int(right)}"
    except ModuleNotFoundError:
        if not OCR_IMPORT_ERROR_LOGGED:
            write_app_log("Crystal progress OCR skipped: easyocr is not installed. Using visual Get! matching instead.")
            OCR_IMPORT_ERROR_LOGGED = True
    except Exception:
        write_app_log("Crystal progress OCR failed:\n" + traceback.format_exc().rstrip())
    return ""


def is_full_progress(progress: str) -> bool:
    match = re.fullmatch(r"(\d+)/(\d+)", progress)
    if not match:
        return False
    current = int(match.group(1))
    total = int(match.group(2))
    return total > 0 and current == total


def short_state_path(path: Path) -> str:
    try:
        return path.relative_to(STATE_DIR).as_posix()
    except ValueError:
        return str(path)


def append_result_summary(row: dict[str, str]) -> None:
    is_new = not RESULT_SUMMARY.exists()
    with RESULT_SUMMARY.open("a", encoding="utf-8") as summary:
        if is_new:
            summary.write("# CookieRun Farm Results\n\n")
            summary.write("| Time | Screen | Score | Coins | XP | Mystery box | Screenshot |\n")
            summary.write("| --- | --- | --- | --- | --- | --- | --- |\n")
        summary.write(
            "| {timestamp} | {screen} | {score} | {coins} | {xp} | {mystery_box} | [{screenshot}]({screenshot}) |\n".format(
                **{
                    **row,
                    "score": format_number(row.get("score", "")),
                    "coins": format_number(row.get("coins", "")),
                    "xp": format_number(row.get("xp", "")),
                }
            )
        )


def format_number(value: str) -> str:
    if not value:
        return ""
    try:
        return f"{int(value):,}"
    except ValueError:
        return value


def scale_point(point: tuple[int, int], size: tuple[int, int]) -> tuple[int, int]:
    return round(point[0] * size[0] / REFERENCE_SIZE[0]), round(point[1] * size[1] / REFERENCE_SIZE[1])


def random_reference_rect_point(rect: tuple[int, int, int, int], size: tuple[int, int]) -> tuple[int, int]:
    left, top, right, bottom = rect
    x = random.randint(min(left, right), max(left, right))
    y = random.randint(min(top, bottom), max(top, bottom))
    return scale_point((x, y), size)


def inflate_rect(rect: tuple[int, int, int, int], pad_x: int, pad_y: int) -> tuple[int, int, int, int]:
    left, top, right, bottom = rect
    return left - pad_x, top - pad_y, right + pad_x, bottom + pad_y


def clone_steps(steps: list[BotStep]) -> list[BotStep]:
    copied: list[BotStep] = []
    for step in steps:
        data = asdict(step)
        data["click_area"] = ClickArea(**data["click_area"])
        data["detect_rect"] = tuple(data["detect_rect"])
        copied.append(BotStep(**data))
    return copied


def reference_image_path(image_name: str) -> Path:
    reconnection_origin_path = RECONNECTION_ORIGIN_DIR / image_name
    if reconnection_origin_path.exists():
        return reconnection_origin_path
    reconnection_path = RECONNECTION_DIR / image_name
    if reconnection_path.exists():
        return reconnection_path
    relic_origin_path = RELIC_ORIGIN_DIR / image_name
    if relic_origin_path.exists():
        return relic_origin_path
    relic_path = RELIC_DIR / image_name
    if relic_path.exists():
        return relic_path
    origin_path = ORIGIN_DIR / image_name
    if origin_path.exists():
        return origin_path
    annotated_path = ANNOTATED_DIR / image_name
    if annotated_path.exists():
        return annotated_path
    return STATE_DIR / image_name


def load_steps() -> list[BotStep]:
    if not CONFIG_PATH.exists():
        return clone_steps(DEFAULT_STEPS)

    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        steps: list[BotStep] = []
        for item in raw.get("steps", []):
            item["click_area"] = ClickArea(**item["click_area"])
            item["detect_rect"] = tuple(item["detect_rect"])
            steps.append(BotStep(**item))
        return merge_missing_default_steps(steps or clone_steps(DEFAULT_STEPS))
    except (OSError, ValueError, TypeError) as exc:
        print(f"Cannot load config: {exc}", file=sys.stderr)
        return clone_steps(DEFAULT_STEPS)


def merge_missing_default_steps(steps: list[BotStep]) -> list[BotStep]:
    existing_ids = {step.step_id for step in steps}
    default_steps = clone_steps(DEFAULT_STEPS)
    default_by_id = {step.step_id: step for step in default_steps}
    for step in steps:
        if step.step_id in {
            "relic_full_open",
            "relic_claim",
            "relic_reward_confirm",
            "relic_close",
            "reconnection_restart_confirm",
            "reconnection_retry_confirm",
            "previous_results_confirm",
            "send_life_cancel",
        }:
            default_step = default_by_id.get(step.step_id)
            if default_step:
                step.name = default_step.name
                step.image = default_step.image
                step.detect_rect = default_step.detect_rect
                step.click_area = default_step.click_area
                step.threshold = default_step.threshold
                step.delay_min = default_step.delay_min
                step.delay_max = default_step.delay_max
                step.after_delay = default_step.after_delay
                step.priority = default_step.priority
    for default_step in default_steps:
        if default_step.step_id not in existing_ids:
            steps.append(default_step)
    return steps


def save_steps(steps: list[BotStep]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(
        json.dumps({"steps": [asdict(step) for step in steps]}, indent=2),
        encoding="utf-8",
    )


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("CookieRun Bot Hub")
        self.resize(980, 680)

        self.steps = load_steps()
        self.worker: BotWorker | None = None
        self.bot_thread: threading.Thread | None = None
        self.external_worker: ExternalBotWorker | None = None
        self.external_thread: threading.Thread | None = None
        self.stopping = False
        self.current_row = 0

        self.adb_path = QLineEdit(os.getenv("ADB_PATH", ""))
        self.adb_path.setPlaceholderText("Leave blank to auto-detect adb.exe")
        self.serial = QLineEdit(os.getenv("ADB_SERIAL", ""))
        self.serial.setPlaceholderText("Optional, e.g. emulator-5554")
        self.stop_on_max_crystal = QCheckBox("Stop when relic is full")
        self.stop_on_max_crystal.setChecked(False)
        self.stop_on_max_crystal.setToolTip("When checked, the bot stops and alerts if the top relic progress is full.")
        self.open_full_relic = QCheckBox("Open full relic")
        self.open_full_relic.setChecked(True)
        self.open_full_relic.setToolTip("When checked, the bot taps the relic icon when the top relic progress is full.")
        self.use_cookie_relay_boost = QCheckBox("Use Cookie Relay Boost")
        self.use_cookie_relay_boost.setChecked(True)
        self.use_cookie_relay_boost.setToolTip(
            "When off, the bot ignores Cookie Relay Boost during a run and waits only for the Result screen."
        )
        self.fast_desktop_relay = QCheckBox("Fast desktop Relay detection")
        self.fast_desktop_relay.setChecked(False)
        self.fast_desktop_relay.setToolTip(
            "Use fast Windows screenshots to detect Cookie Relay Boost. It only taps after a visual match."
        )
        self.fast_adb_video_relay = QCheckBox("Fast relay video")
        self.fast_adb_video_relay.setChecked(True)
        self.fast_adb_video_relay.setToolTip(
            "Use an ADB H.264 video stream to detect Cookie Relay Boost quickly without keeping LDPlayer on top."
        )
        self.use_cookie_relay_boost.toggled.connect(self.update_relay_controls)
        self.save_result_snapshots = QCheckBox("Save Result snapshots")
        self.save_result_snapshots.setChecked(False)
        self.save_result_snapshots.setToolTip(
            "Save Result screenshots, value crops, CSV, and markdown summary. Turn off for a lighter Result screen."
        )
        self.ocr_result_values = QCheckBox("OCR Result values")
        self.ocr_result_values.setChecked(False)
        self.ocr_result_values.setToolTip(
            "Read score/coins/xp into CSV. Leave off for the lightest bot loop."
        )
        self.save_result_snapshots.toggled.connect(self.update_result_controls)
        self.relay_arm_delay = self.make_double_spin(0.0, 180.0, 25.0, 1.0)
        self.relay_arm_delay.setToolTip("Seconds after Play before Relay detection can tap.")
        self.scan_interval = self.make_double_spin(0.1, 10.0, 0.6, 0.1)
        self.max_actions = QSpinBox()
        self.max_actions.setRange(0, 100000)
        self.max_actions.setValue(0)
        self.max_actions.setSuffix(" taps (0 = unlimited)")

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["On", "Step", "Score", "Threshold", "Click area", "Delay"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.itemSelectionChanged.connect(self.on_row_changed)

        self.kind = QComboBox()
        self.kind.addItems(["rect", "circle"])
        self.kind.currentTextChanged.connect(self.update_selected_step)
        self.x1 = self.make_int_spin(0, 3000, 0)
        self.y1 = self.make_int_spin(0, 3000, 0)
        self.x2 = self.make_int_spin(0, 3000, 0)
        self.y2 = self.make_int_spin(0, 3000, 0)
        self.threshold = self.make_double_spin(0.1, 1.0, 0.82, 0.01)
        self.delay_min = self.make_double_spin(0.0, 20.0, 0.15, 0.05)
        self.delay_max = self.make_double_spin(0.0, 20.0, 0.35, 0.05)
        self.after_delay = self.make_double_spin(0.0, 20.0, 0.8, 0.05)

        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)

        self.status_label = QLabel("READY")
        self.device_label = QLabel("ADB not checked")
        self.screen_label = QLabel("Current screen: -")
        self.mode_label = QLabel("AFK FARM")

        self.start_btn = QPushButton("START")
        self.stop_btn = QPushButton("STOP")
        self.check_btn = QPushButton("ADB")
        self.score_btn = QPushButton("SCAN")
        self.test_btn = QPushButton("Test Tap Selected")
        self.save_btn = QPushButton("Save Config")
        self.reset_btn = QPushButton("Reset Defaults")
        self.menu_btn = QPushButton("MENU BOT")
        self.afk_btn = QPushButton("AFK FARM")
        self.send_heart_btn = QPushButton("SEND HEART")
        self.gift_draw_btn = QPushButton("GIFT DRAW")
        self.wait_add_btn = QPushButton("WAIT ADD MENU")
        self.stop_btn.setEnabled(False)
        self.send_heart_btn.setToolTip("Run the existing send-heart bot.")
        self.gift_draw_btn.setToolTip("Run the Gift Draw bot from the Gift Draw popup.")
        self.wait_add_btn.setEnabled(False)
        self.wait_add_btn.setToolTip("Coming later: friend-add wait module.")

        self.start_btn.clicked.connect(self.start_bot)
        self.stop_btn.clicked.connect(self.stop_bot)
        self.check_btn.clicked.connect(self.check_adb)
        self.score_btn.clicked.connect(self.scan_scores_once)
        self.test_btn.clicked.connect(self.test_tap_selected)
        self.save_btn.clicked.connect(self.save_config)
        self.reset_btn.clicked.connect(self.reset_defaults)
        self.send_heart_btn.clicked.connect(self.start_send_heart_bot)
        self.gift_draw_btn.clicked.connect(self.start_gift_draw_bot)
        self.update_relay_controls()
        self.update_result_controls()

        self.populate_table()
        self.build_layout()
        self.table.selectRow(0)

    def build_layout(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow, QWidget {
                background: #101418;
                color: #e8eef2;
                font-family: 'Segoe UI', Arial, sans-serif;
                font-size: 13px;
            }
            QPushButton {
                background: #26333d;
                border: 1px solid #3b4b56;
                border-radius: 6px;
                color: #e8eef2;
                min-height: 30px;
                padding: 4px 14px;
            }
            QPushButton:hover {
                background: #33444f;
            }
            QPushButton:disabled {
                background: #1b2329;
                color: #6e7c84;
            }
            QPushButton#startButton {
                background: #12a66a;
                border-color: #18c981;
                color: #06130e;
                font-weight: 700;
            }
            QPushButton#stopButton {
                background: #c44949;
                border-color: #e26464;
                font-weight: 700;
            }
            QPushButton#activeNav {
                background: #f5c542;
                border-color: #ff6aa7;
                color: #16120a;
                font-weight: 700;
            }
            QPushButton#resultFilterActive {
                background: #48c7d9;
                border-color: #7be1ed;
                color: #071315;
                font-weight: 700;
            }
            QTextEdit, QLineEdit, QTableWidget {
                background: #182129;
                border: 1px solid #2e3b45;
                border-radius: 8px;
                color: #e8eef2;
                padding: 6px;
            }
            QHeaderView::section {
                background: #222e37;
                color: #afc0ca;
                border: 0;
                padding: 6px;
            }
            QCheckBox {
                color: #d6e1e7;
                spacing: 8px;
            }
            QLabel {
                color: #dce6eb;
            }
            QLabel#titleLabel {
                color: #f2f6f8;
                font-size: 24px;
                font-weight: 800;
            }
            QLabel#sectionLabel {
                color: #96a9b4;
                font-size: 11px;
                font-weight: 700;
                letter-spacing: 0;
            }
            QLabel#cardValue {
                color: #ffffff;
                font-size: 22px;
                font-weight: 800;
            }
            QLabel#cardLabel {
                color: #9fb0ba;
                font-size: 11px;
                font-weight: 700;
            }
            QWidget#card {
                background: #182129;
                border: 1px solid #2e3b45;
                border-radius: 8px;
            }
            QWidget#accentCard {
                background: #152820;
                border: 1px solid #1e8a5a;
                border-radius: 8px;
            }
            """
        )

        for button in (self.menu_btn, self.afk_btn, self.send_heart_btn, self.gift_draw_btn, self.wait_add_btn):
            button.setMinimumHeight(34)
        self.afk_btn.setObjectName("activeNav")
        self.start_btn.setObjectName("startButton")
        self.stop_btn.setObjectName("stopButton")

        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)
        top_bar.addWidget(self.menu_btn)
        top_bar.addWidget(self.afk_btn)
        top_bar.addWidget(self.send_heart_btn)
        top_bar.addWidget(self.gift_draw_btn)
        top_bar.addWidget(self.wait_add_btn, 1)

        title = QLabel("AFK Farm")
        title.setObjectName("titleLabel")
        subtitle = QLabel("CookieRun farm control center")
        subtitle.setObjectName("sectionLabel")
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_box.addWidget(title)
        title_box.addWidget(subtitle)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        controls.addWidget(self.check_btn)
        controls.addWidget(self.score_btn)
        controls.addStretch(1)
        controls.addWidget(self.start_btn)
        controls.addWidget(self.stop_btn)

        status_panel = self.make_card(accent=True)
        status_layout = QGridLayout(status_panel)
        status_layout.setContentsMargins(14, 12, 14, 12)
        status_layout.setSpacing(8)
        status_layout.addWidget(self.make_section_label("STATUS"), 0, 0)
        status_layout.addWidget(self.status_label, 0, 1)
        status_layout.addWidget(self.make_section_label("MODE"), 1, 0)
        status_layout.addWidget(self.mode_label, 1, 1)
        status_layout.addWidget(self.make_section_label("DEVICE"), 2, 0)
        status_layout.addWidget(self.device_label, 2, 1)
        status_layout.addWidget(self.make_section_label("SCREEN"), 3, 0)
        status_layout.addWidget(self.screen_label, 3, 1)
        status_layout.addWidget(self.stop_on_max_crystal, 4, 0, 1, 2)
        status_layout.addWidget(self.open_full_relic, 5, 0, 1, 2)
        status_layout.addWidget(self.use_cookie_relay_boost, 6, 0, 1, 2)
        status_layout.addWidget(self.fast_adb_video_relay, 7, 0, 1, 2)
        status_layout.addWidget(self.save_result_snapshots, 8, 0, 1, 2)
        status_layout.addWidget(self.ocr_result_values, 9, 0, 1, 2)
        status_layout.setColumnStretch(1, 1)

        content = QHBoxLayout()
        content.setSpacing(10)
        content.addWidget(status_panel, 1)

        log_label = self.make_section_label("LOG")

        layout = QVBoxLayout()
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        layout.addLayout(top_bar)
        layout.addLayout(title_box)
        layout.addLayout(controls)
        layout.addLayout(content, 2)
        layout.addWidget(log_label)
        layout.addWidget(self.log_box, 2)

        root = QWidget()
        root.setObjectName("root")
        root.setLayout(layout)
        self.setCentralWidget(root)

    def make_card(self, *, accent: bool = False) -> QWidget:
        card = QWidget()
        card.setObjectName("accentCard" if accent else "card")
        return card

    def make_section_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("sectionLabel")
        return label

    def update_relay_controls(self) -> None:
        enabled = self.use_cookie_relay_boost.isChecked()
        self.fast_adb_video_relay.setEnabled(enabled)
        self.fast_desktop_relay.setEnabled(enabled)
        self.relay_arm_delay.setEnabled(enabled)

    def update_result_controls(self) -> None:
        self.ocr_result_values.setEnabled(self.save_result_snapshots.isChecked())

    def make_int_spin(self, minimum: int, maximum: int, value: int) -> QSpinBox:
        spin = QSpinBox()
        spin.setLocale(APP_LOCALE)
        spin.setRange(minimum, maximum)
        spin.setValue(value)
        spin.valueChanged.connect(self.update_selected_step)
        return spin

    def make_double_spin(
        self,
        minimum: float,
        maximum: float,
        value: float,
        step: float,
    ) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setLocale(APP_LOCALE)
        spin.setRange(minimum, maximum)
        spin.setDecimals(2)
        spin.setSingleStep(step)
        spin.setValue(value)
        spin.valueChanged.connect(self.update_selected_step)
        return spin

    def populate_table(self) -> None:
        self.table.setRowCount(len(self.steps))
        for row, step in enumerate(self.steps):
            enabled = QTableWidgetItem()
            enabled.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            enabled.setCheckState(Qt.Checked if step.enabled else Qt.Unchecked)
            self.table.setItem(row, 0, enabled)
            self.table.setItem(row, 1, QTableWidgetItem(step.name))
            self.table.setItem(row, 2, QTableWidgetItem("-"))
            self.table.setItem(row, 3, QTableWidgetItem(f"{step.threshold:.2f}"))
            self.table.setItem(row, 4, QTableWidgetItem(step.click_area.label()))
            self.table.setItem(row, 5, QTableWidgetItem(f"{step.delay_min:.2f}-{step.delay_max:.2f}s"))
        self.table.itemChanged.connect(self.on_table_item_changed)

    def on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == 0:
            self.steps[item.row()].enabled = item.checkState() == Qt.Checked

    def on_row_changed(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        self.current_row = rows[0].row()
        self.load_step_editor(self.steps[self.current_row])

    def load_step_editor(self, step: BotStep) -> None:
        widgets = [
            self.kind,
            self.x1,
            self.y1,
            self.x2,
            self.y2,
            self.threshold,
            self.delay_min,
            self.delay_max,
            self.after_delay,
        ]
        for widget in widgets:
            widget.blockSignals(True)
        self.kind.setCurrentText(step.click_area.kind)
        self.x1.setValue(step.click_area.x1)
        self.y1.setValue(step.click_area.y1)
        self.x2.setValue(step.click_area.x2)
        self.y2.setValue(step.click_area.y2)
        self.threshold.setValue(step.threshold)
        self.delay_min.setValue(step.delay_min)
        self.delay_max.setValue(step.delay_max)
        self.after_delay.setValue(step.after_delay)
        for widget in widgets:
            widget.blockSignals(False)

    def update_selected_step(self) -> None:
        if not hasattr(self, "steps") or not self.steps:
            return
        if self.current_row >= len(self.steps):
            return
        step = self.steps[self.current_row]
        step.click_area = ClickArea(
            self.kind.currentText(),
            self.x1.value(),
            self.y1.value(),
            self.x2.value(),
            self.y2.value(),
        )
        step.threshold = self.threshold.value()
        step.delay_min = min(self.delay_min.value(), self.delay_max.value())
        step.delay_max = max(self.delay_min.value(), self.delay_max.value())
        step.after_delay = self.after_delay.value()
        self.refresh_row(self.current_row)

    def refresh_row(self, row: int) -> None:
        step = self.steps[row]
        self.table.blockSignals(True)
        self.table.item(row, 3).setText(f"{step.threshold:.2f}")
        self.table.item(row, 4).setText(step.click_area.label())
        self.table.item(row, 5).setText(f"{step.delay_min:.2f}-{step.delay_max:.2f}s")
        self.table.blockSignals(False)

    def log(self, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.log_box.append(f"{stamp} | {message}")
        write_app_log(f"{stamp} | {message}")

    def make_adb(self) -> AdbClient:
        return AdbClient(self.adb_path.text().strip() or None, self.serial.text().strip() or None)

    def check_adb(self) -> None:
        try:
            adb = self.make_adb()
            device = adb.ensure_device()
            width, height = adb.screen_size()
            self.device_label.setText(f"{device} ({width}x{height})")
            self.log(f"ADB OK: {adb.adb_path}, device={device}, screen={width}x{height}")
        except Exception as exc:
            self.show_error(str(exc))

    def scan_scores_once(self) -> None:
        try:
            adb = self.make_adb()
            adb.ensure_device()
            screen_size = adb.screen_size()
            matcher = ScreenMatcher(self.steps, screen_size)
            screenshot = decode_screenshot(adb.screenshot_png())
            scored = matcher.scores(screenshot)
            self.update_scores({step.step_id: score for step, score in scored})
            best = max(scored, key=lambda item: item[1], default=None)
            if best:
                self.log(f"Best current screen: {best[0].name} score={best[1]:.3f}")
        except Exception as exc:
            self.show_error(str(exc))

    def test_tap_selected(self) -> None:
        step = self.steps[self.current_row]
        try:
            adb = self.make_adb()
            adb.ensure_device()
            point = step.click_area.random_point(adb.screen_size())
            self.log(f"Test selected: {step.name}; tap {point[0]},{point[1]}")
            adb.tap(*point)
        except Exception as exc:
            self.show_error(str(exc))

    def start_bot(self) -> None:
        if self.bot_thread and self.bot_thread.is_alive():
            return
        if self.external_thread and self.external_thread.is_alive():
            self.show_error("Stop the current bot before starting AFK Farm.")
            return
        self.update_selected_step()
        save_steps(self.steps)
        self.stopping = False
        self.worker = BotWorker(
            clone_steps(self.steps),
            self.adb_path.text().strip(),
            self.serial.text().strip(),
            self.scan_interval.value(),
            self.max_actions.value(),
            self.stop_on_max_crystal.isChecked(),
            self.open_full_relic.isChecked(),
            self.use_cookie_relay_boost.isChecked(),
            self.fast_desktop_relay.isChecked(),
            self.save_result_snapshots.isChecked(),
            self.ocr_result_values.isChecked(),
            self.fast_adb_video_relay.isChecked(),
            self.relay_arm_delay.value(),
        )
        self.worker.log.connect(self.log)
        self.worker.scores.connect(self.update_scores)
        self.worker.alert.connect(self.show_alert)
        self.worker.finished.connect(self.on_worker_finished)
        self.bot_thread = threading.Thread(target=self.worker.run, name="CookieRunFarmBot", daemon=True)
        self.bot_thread.start()
        self.start_btn.setEnabled(False)
        self.send_heart_btn.setEnabled(False)
        self.gift_draw_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.status_label.setText("RUNNING")
        self.log("Bot started.")

    def start_send_heart_bot(self) -> None:
        self.start_external_bot(SEND_HEART_DIR, "SEND HEART", "CookieRunSendHeartBot")

    def start_gift_draw_bot(self) -> None:
        self.start_external_bot(GIFT_DRAW_DIR, "GIFT DRAW", "CookieRunGiftDrawBot")

    def start_external_bot(self, bot_dir: Path, bot_name: str, thread_name: str) -> None:
        if self.bot_thread and self.bot_thread.is_alive():
            self.show_error(f"Stop AFK Farm before starting {bot_name}.")
            return
        if self.external_thread and self.external_thread.is_alive():
            return

        script = bot_dir / "bot.py"
        if not script.exists():
            self.show_error(f"{bot_name} bot was not found: {script}")
            return

        env = os.environ.copy()
        adb_path = self.adb_path.text().strip()
        serial = self.serial.text().strip()
        if adb_path:
            env["ADB_PATH"] = adb_path
        if serial:
            env["ADB_SERIAL"] = serial

        self.stopping = False
        self.external_worker = ExternalBotWorker(
            [sys.executable, str(script)],
            bot_dir,
            env,
            bot_name,
        )
        self.external_worker.log.connect(self.log_external)
        self.external_worker.finished.connect(self.on_external_finished)
        self.external_thread = threading.Thread(
            target=self.external_worker.run,
            name=thread_name,
            daemon=True,
        )
        self.external_thread.start()
        self.start_btn.setEnabled(False)
        self.send_heart_btn.setEnabled(False)
        self.gift_draw_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.status_label.setText("RUNNING")
        self.mode_label.setText(bot_name)

    def stop_bot(self) -> None:
        self.stopping = True
        if self.external_worker:
            bot_name = self.external_worker.name
            self.external_worker.stop()
            self.log(f"Stopping {bot_name}...")
            self.stop_btn.setEnabled(False)
            self.status_label.setText("STOPPING")
            return
        if self.worker:
            self.worker.stop()
            self.log("Stopping after the current scan...")
        self.stop_btn.setEnabled(False)
        self.status_label.setText("STOPPING")

    def on_worker_finished(self) -> None:
        self.start_btn.setEnabled(True)
        self.send_heart_btn.setEnabled(True)
        self.gift_draw_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        if self.worker:
            self.worker.deleteLater()
        self.worker = None
        self.bot_thread = None
        self.stopping = False
        self.status_label.setText("READY")
        self.log("Bot stopped.")

    def on_external_finished(self, return_code: int) -> None:
        bot_name = self.external_worker.name if self.external_worker else "External bot"
        self.start_btn.setEnabled(True)
        self.send_heart_btn.setEnabled(True)
        self.gift_draw_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        if self.external_worker:
            self.external_worker.deleteLater()
        self.external_worker = None
        self.external_thread = None
        self.stopping = False
        self.status_label.setText("READY")
        self.mode_label.setText("AFK FARM")
        if return_code == 0:
            self.log(f"{bot_name} stopped.")
        else:
            self.log(f"{bot_name} stopped with exit code {return_code}.")

    def log_external(self, message: str) -> None:
        bot_name = self.external_worker.name if self.external_worker else "EXTERNAL"
        if " | INFO | " in message:
            message = message.split(" | INFO | ", 1)[1]
        elif " | WARNING | " in message:
            message = "WARNING: " + message.split(" | WARNING | ", 1)[1]
        elif " | ERROR | " in message:
            message = "ERROR: " + message.split(" | ERROR | ", 1)[1]
        self.log(f"{bot_name}: {message}")

    def closeEvent(self, event: Any) -> None:
        if self.worker:
            self.worker.stop()
        if self.external_worker:
            self.external_worker.stop()
        if self.bot_thread and self.bot_thread.is_alive():
            self.log("Waiting for bot thread to stop...")
            self.bot_thread.join(timeout=5)
            if self.bot_thread.is_alive():
                event.ignore()
                self.show_error("Bot is still stopping. Please wait a moment and close again.")
                return
        if self.external_thread and self.external_thread.is_alive():
            self.log("Waiting for external bot to stop...")
            self.external_thread.join(timeout=5)
            if self.external_thread.is_alive():
                event.ignore()
                self.show_error("External bot is still stopping. Please wait a moment and close again.")
                return
        event.accept()

    def update_scores(self, scores: dict[str, float]) -> None:
        best_step: BotStep | None = None
        best_score = -1.0
        for row, step in enumerate(self.steps):
            score = scores.get(step.step_id)
            if score is None:
                continue
            if score > best_score:
                best_step = step
                best_score = score
            item = self.table.item(row, 2)
            if item is not None:
                item.setText(f"{score:.3f}")
                if score >= step.threshold:
                    item.setBackground(QColor("#c7f5d9"))
                elif score >= step.threshold - 0.08:
                    item.setBackground(QColor("#fff3bf"))
                else:
                    item.setBackground(QColor("#f2f2f2"))
        if best_step is not None:
            self.screen_label.setText(f"{best_step.name} ({best_score:.3f})")

    def save_config(self) -> None:
        self.update_selected_step()
        save_steps(self.steps)
        self.log(f"Saved config: {CONFIG_PATH}")

    def reset_defaults(self) -> None:
        answer = QMessageBox.question(
            self,
            "Reset defaults",
            "Reset all click areas and thresholds to the built-in defaults?",
        )
        if answer != QMessageBox.Yes:
            return
        self.steps = clone_steps(DEFAULT_STEPS)
        self.table.itemChanged.disconnect(self.on_table_item_changed)
        self.populate_table()
        self.table.selectRow(0)
        save_steps(self.steps)
        self.log("Reset config to defaults.")

    def show_error(self, message: str) -> None:
        self.log(f"ERROR: {message}")
        QMessageBox.warning(self, "CookieRun Farm Bot", message)

    def show_alert(self, message: str) -> None:
        self.log(f"ALERT: {message}")
        QMessageBox.information(self, "CookieRun Farm Bot", message)


def main() -> int:
    sys.excepthook = log_unhandled_exception
    QLocale.setDefault(APP_LOCALE)
    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.LeftToRight)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
