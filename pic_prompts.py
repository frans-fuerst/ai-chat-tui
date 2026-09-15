#!/usr/bin/env python3
"""Two images per prompt, displayed immediately as they arrive.

Step 3: LLM-generated SVGs via src.chat, one dated output dir per run.
Run:  .venv-pic/bin/python pic_prompts.py [prompts-file] [images-per-prompt]
"""

import asyncio
import json
import re
import signal
import sys
import time
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.chat import load_config

PROMPTS_FILE = sys.argv[1] if len(sys.argv) > 1 else "prompts-list.txt"
IMAGES_PER_PROMPT = max(1, int(sys.argv[2]) if len(sys.argv) > 2 else 2)
CONFIG_FILE = "svg_gen.yaml"
MIN_CELL_WIDTH = 340
CELL_SPACING = 8

# speed-first baseline; svg_gen.yaml's request-data overrides it per image
FAST_REQUEST_DATA = {
    # "max_tokens": 700,
    "max_tokens": -1,
    "temperature": 0.9,
    "top_p": 1.0,
    "min_p": 0.0,
    "top_k": 20,
    "presence_penalty": 0.0,
    "repeat_penalty": 1.0,
}

SVG_TEMPLATE = """
You are an expert SVG artist specializing in funny comic art.
Your task is to generate a single, complete, valid SVG image.

<requirements>
- Output ONLY the raw SVG code. No explanation, no markdown, no backticks.
- The SVG must be self-contained and correct, beginning with '<svg' and ending with '</svg>'
- Don't add comments to the SVG and keep it as compact as possible
- viewBox="0 0 400 400", width="400", height="400"
- Don't complain you cannot do it (only SVG allowed!), just try your best.
- Target: {target}
</requirements>

<output_instruction>
Produce the complete SVG now.
Prioritize structural correctness and richness.
</output_instruction>
"""
# Prioritize structural correctness, photo like realism and gradient richness.
# Use at minimum 1000 distinct SVG elements.

# Use as few distinct SVG elements as possible.



OUTPUT_DIR = Path(datetime.now().strftime("%Y-%m-%d_%H-%M-%S"))


def build_config() -> dict:
    """svg_gen.yaml is re-read per image; its request-data overrides the default."""
    config = load_config(CONFIG_FILE)
    config["request-data"] = {
        **FAST_REQUEST_DATA,
        **(config.get("request-data") or {}),
    }
    return config


def extract_svg(text: str) -> str:
    match = re.search(r"<svg.*?</svg\s*>", text, re.DOTALL | re.IGNORECASE)
    return match.group(0) if match else text.strip()


def load_prompts(path: str) -> list[str]:
    try:
        with open(path) as f:
            return [line.strip() for line in f if line.strip()]
    except FileNotFoundError:
        return []


def render_pixmap(svg_content: str) -> QPixmap:
    if not svg_content.rstrip().endswith(">"):
        svg_content += ">"
    renderer = QSvgRenderer(svg_content.encode("utf-8"))
    if not renderer.isValid():
        raise ValueError(
            f"invalid SVG: {svg_content[:60].strip()}…"
            if len(svg_content) > 60
            else f"invalid SVG: {svg_content.strip()}"
        )
    pixmap = QPixmap(512, 512)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    if pixmap.toImage().allGray():
        raise ValueError("SVG renders blank (no visible content)")
    return pixmap


def usage_of(body: dict) -> dict:
    """Server-reported tokens (completion_tokens preferred, llama.cpp's predicted_n
    as alias) plus any other integer counters of the `usage` object."""
    if not isinstance(body, dict):
        return {}
    usage = {k: v for k, v in body.items() if isinstance(v, int)}
    if "completion_tokens" not in usage and "predicted_n" in usage:
        usage["completion_tokens"] = usage["predicted_n"]
    return usage


class SvgWorker(QThread):
    """Generates all images of slot 0 first, then slot 1, ... across prompts."""

    svg_started = pyqtSignal(int, int, dict)  # prompt_index, image_index, params
    svg_chunk = pyqtSignal(str, int, int)  # chunk, prompt_index, image_index
    svg_generated = pyqtSignal(str, int, int, dict)  # svg, p, i, params
    error = pyqtSignal(str, int, int, dict)  # message, p, i, params

    def __init__(self, prompts: list[str]):
        super().__init__()
        self.prompts = prompts
        self.params: dict[tuple[int, int], dict] = {}

    async def create_svg(self, target: str, key: tuple[int, int]) -> str:
        config = build_config()
        prompt = SVG_TEMPLATE.format(target=target)
        params = params_of(config, prompt)
        self.svg_started.emit(key[0], key[1], params)
        messages = [{"role": "user", "content": prompt}]
        self.usage = {}
        full_answer = ""
        async for words in self.chat_with_usage(config, messages):
            full_answer += words
            self.svg_chunk.emit(words, key[0], key[1])
        return extract_svg(full_answer)

    async def chat_with_usage(self, config: dict, messages: list[dict]):
        """chat_response() plus the final `usage` object of the stream."""
        import json

        import httpx

        url = f"{config['server-url']}/v1/chat/completions"
        data = {
            "stream": True,
            "stream_options": {"include_usage": True},
            "messages": messages,
            **config["request-data"],
        }

        async with httpx.AsyncClient() as client:
            async with client.stream(
                "POST", url, json=data, timeout=config.get("timeout", 3)
            ) as response:
                if response.status_code != 200:
                    raise RuntimeError(f"Error: {response.status_code} / {response}")
                async for line in response.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    payload = line[line.find("{") :]
                    if payload.strip() == "[DONE]":
                        break
                    try:
                        body = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    if usage := body.get("usage"):
                        self.usage = usage_of(usage)
                    choices = body.get("choices") or []
                    if choices:
                        word = (choices[0].get("delta") or {}).get("content") or ""
                        if word:
                            yield word

    def run(self):
        asyncio.set_event_loop(asyncio.new_event_loop())
        loop = asyncio.get_event_loop()
        for image_index in range(IMAGES_PER_PROMPT):
            for prompt_index, prompt in enumerate(self.prompts):
                if self.isInterruptionRequested():
                    return
                key = (prompt_index, image_index)
                try:
                    svg_content = loop.run_until_complete(
                        self.create_svg(prompt, key)
                    )
                    params = dict(self.params.get(key, {}))
                    if usage := getattr(self, "usage", None):
                        params.update(usage)
                    self.svg_generated.emit(svg_content, prompt_index, image_index, params)
                except Exception as e:
                    params = dict(self.params.get(key, {}))
                    params.update(getattr(self, "usage", None) or {})
                    params["error"] = str(e)
                    self.error.emit(str(e), prompt_index, image_index, params)


def params_of(config: dict, prompt: str) -> dict:
    return {
        "server-url": config.get("server-url"),
        "timeout": config.get("timeout"),
        "prompt": prompt,
        **config.get("request-data", {}),
    }


class CellWidget(QLabel):
    """Image cell: live SVG stream + stats bar share the area while generating."""

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stream = QTextEdit(self)
        self.stream.setReadOnly(True)
        self.stream.setFrameShape(QTextEdit.Shape.NoFrame)
        self.stream.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.stream.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.stream.setStyleSheet(
            "QTextEdit { background-color: #1e2124; color: #4dff6a;"
            "border: none; font-family: monospace; font-size: 9pt; }"
        )
        self.stream.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.stats = QLabel(self)
        self.stats.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stats.setStyleSheet(
            "background-color: #1e2124; color: #ffd24d;"
            "border: none; font-family: monospace; font-size: 9pt;"
        )
        self.stats.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.log_height = 0
        self.stream.hide()
        self.stats.hide()

    STATS_HEIGHT = 20

    def resizeEvent(self, event):
        super().resizeEvent(event)
        height = self.height() - 2
        log_height = height - (self.STATS_HEIGHT if self.log_height else 0)
        self.stream.setGeometry(1, 1, self.width() - 2, max(0, log_height))
        self.stats.setGeometry(
            1, 1 + log_height, self.width() - 2, self.STATS_HEIGHT
        )

    def push_chunk(self, chunk: str):
        if not self.log_height:
            self.log_height = self.STATS_HEIGHT
            self.resizeEvent(None)
        self.stream.show()
        self.stats.show()
        self.stream.insertPlainText(chunk)
        # keep the newest output visible without scrollbars
        scrollbar = self.stream.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def set_stats(self, text: str):
        self.stats.setText(text)

    def clear_stream(self):
        if self.log_height:
            self.log_height = 0
            self.resizeEvent(None)
        self.stream.clear()
        self.stream.hide()
        self.stats.hide()


class PromptGridApp(QWidget):
    def __init__(self, prompts: list[str]):
        super().__init__()
        self.prompts = prompts
        self.pixmap: dict[tuple[int, int], QPixmap] = {}
        self.failed: dict[tuple[int, int], str] = {}
        self.params: dict[tuple[int, int], dict] = {}
        self.cell_labels: dict[tuple[int, int], CellWidget] = {}

        self.grid = QGridLayout()
        self.grid.setContentsMargins(4, 4, 4, 4)
        self.grid.setHorizontalSpacing(CELL_SPACING)
        self.grid.setVerticalSpacing(4)

        content = QWidget()
        content.setLayout(self.grid)
        self.scroller = QScrollArea()
        self.scroller.setWidget(content)
        self.scroller.setWidgetResizable(True)
        outer = QHBoxLayout()
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.scroller)
        self.setLayout(outer)

        self.setWindowTitle(
            f"{len(prompts)} prompts x {IMAGES_PER_PROMPT} images"
        )
        self.setGeometry(100, 100, 980, 700)

        OUTPUT_DIR.mkdir(parents=True, exist_ok=False)
        print(f"saving SVGs to {OUTPUT_DIR}/")
        self.log_file = open(OUTPUT_DIR / "generation.log", "a")
        self.started_at: dict[tuple[int, int], float] = {}

        self.relayout()

        self.worker = SvgWorker(prompts)
        self.worker.svg_started.connect(self.on_svg_started)
        self.worker.svg_chunk.connect(self.on_svg_chunk)
        self.worker.svg_generated.connect(self.on_svg_generated)
        self.worker.error.connect(self.on_error)
        self.worker.start()

    def available_width(self) -> int:
        return max(MIN_CELL_WIDTH, self.width() - 2 * CELL_SPACING - 24)

    def cell_size(self) -> int:
        return getattr(self, "cell", MIN_CELL_WIDTH)

    def scaled(self, pixmap: QPixmap) -> QPixmap:
        size = getattr(self, "cell", MIN_CELL_WIDTH)
        return pixmap.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    @staticmethod
    def stats_of(params: dict) -> dict:
        """seconds, tokens and tokens/sec; server usage wins over the chunk estimate."""
        seconds = params.get("elapsed", 0.0)
        tokens = params.get("completion_tokens")
        if tokens is None:
            tokens = params.get("stream-chunks", 0)
        rate = round(tokens / seconds, 1) if seconds and tokens else 0.0
        return {"seconds": round(seconds, 1), "tokens": tokens, "tokens_per_sec": rate}

    def tooltip(self, key: tuple[int, int]) -> str:
        params = self.params.get(key)
        if not params:
            return ""
        shown = {k: v for k, v in params.items() if k != "prompt"}
        shown.pop("stream-chunks", None)
        shown.update(self.stats_of(params))
        prompt = params.get("prompt", "")
        return f"<b>Prompt</b><br>{prompt}<br><b>Params</b><br>" + "<br>".join(
            f"{k}: {v}" for k, v in shown.items()
        )

    def fill_cell(self, label: CellWidget, prompt_index: int, image_index: int) -> None:
        key = (prompt_index, image_index)
        label.setStyleSheet("border: 1px solid #ccc; background-color: #f8f8f8;")
        label.setToolTip(self.tooltip(key))
        if key in self.pixmap:
            label.clear_stream()
            label.setPixmap(self.scaled(self.pixmap[key]))
        elif key in self.failed:
            label.clear_stream()
            label.setText(f"Error: {self.failed[key]}")
            label.setWordWrap(True)
            label.setStyleSheet(
                "border: 1px solid red; background-color: #ffcccc; padding: 6px;"
            )
        else:
            label.setWordWrap(False)
            label.clear_stream()
            label.setText(f"Generating {prompt_index + 1}{chr(97 + image_index)}...")

    def relayout(self) -> None:
        """Fill the row with as many whole prompts as fit; keep cells square."""
        self.cells_per_row = max(
            IMAGES_PER_PROMPT,
            min(
                self.available_width() // MIN_CELL_WIDTH,
                len(self.prompts) * IMAGES_PER_PROMPT,
            ),
        )
        per_row = max(1, self.cells_per_row // IMAGES_PER_PROMPT)
        cell = (
            self.available_width() - (per_row * IMAGES_PER_PROMPT - 1) * CELL_SPACING
        ) // (per_row * IMAGES_PER_PROMPT)

        while self.grid.count():
            self.grid.itemAt(0).widget().setParent(None)
        self.cell_labels = {}

        for start in range(0, len(self.prompts), per_row):
            group = list(enumerate(self.prompts))[start : start + per_row]
            row = start // per_row
            for col, (prompt_index, prompt) in enumerate(group):
                caption = QLabel(f"{prompt_index + 1}. {prompt}")
                caption.setWordWrap(True)
                caption.setStyleSheet("font-weight: bold;")
                self.grid.addWidget(
                    caption, 2 * row, col * IMAGES_PER_PROMPT, 1, IMAGES_PER_PROMPT
                )
                for j in range(IMAGES_PER_PROMPT):
                    label = CellWidget()
                    label.setFixedSize(cell + 2, cell + 2)
                    self.grid.addWidget(label, 2 * row + 1, col * IMAGES_PER_PROMPT + j)
                    self.fill_cell(label, prompt_index, j)
                    self.cell_labels[(prompt_index, j)] = label

        for col in range(per_row * IMAGES_PER_PROMPT):
            self.grid.setColumnStretch(col, 1)
        self.cell = cell

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.relayout()

    def on_svg_started(self, prompt_index: int, image_index: int, params: dict):
        key = (prompt_index, image_index)
        self.params[key] = params
        self.started_at[key] = time.time()
        if label := self.cell_labels.get(key):
            label.clear_stream()
            label.setText("")
            label.setToolTip(self.tooltip(key))

    def on_svg_chunk(self, chunk: str, prompt_index: int, image_index: int):
        key = (prompt_index, image_index)
        params = self.params.get(key)
        if params is None or not (label := self.cell_labels.get(key)):
            return
        params["stream-chunks"] = params.get("stream-chunks", 0) + 1
        params["generated_chars"] = params.get("generated_chars", 0) + len(chunk)
        params["elapsed"] = time.time() - self.started_at[key]
        label.push_chunk(chunk)
        stats = self.stats_of(params)
        label.set_stats(
            f"{stats['seconds']:.1f}s · {stats['tokens']} tok"
            f" · {stats['tokens_per_sec']:.1f} tok/s"
        )
        label.setToolTip(self.tooltip(key))

    def write_log(self, key: tuple[int, int], out_file: Path, params: dict):
        prompt_index, image_index = key
        entry = {
            "file": str(out_file),
            "prompt": f"{prompt_index + 1}{chr(97 + image_index)}",
            "prompt_chars": len(params.get("prompt", "")),
            **self.stats_of(params),
            **{k: v for k, v in params.items() if k.endswith("tokens")},
        }
        self.log_file.write(json.dumps(entry) + "\n")
        self.log_file.flush()

    def on_svg_generated(
        self, svg_content: str, prompt_index: int, image_index: int, params: dict
    ):
        key = (prompt_index, image_index)
        params = {**params, "elapsed": time.time() - self.started_at.pop(key, time.time())}
        self.params[key] = params
        out_file = OUTPUT_DIR / f"svg_out-{prompt_index + 1}{chr(97 + image_index)}.svg"
        try:
            self.pixmap[key] = render_pixmap(svg_content)
        except Exception as e:
            self.failed[key] = str(e) or type(e).__name__
            out_file = out_file.with_suffix(".error.svg")
            print(f"render error for {prompt_index + 1}"
                  f"{chr(97 + image_index)}: {e}")
        with open(out_file, "w") as f:
            f.write(svg_content)
        self.write_log(key, out_file, params)
        stats = self.stats_of(params)
        print(f"saved {out_file} ({len(svg_content)} chars, "
              f"{stats['seconds']}s, {stats['tokens']} tok, "
              f"{stats['tokens_per_sec']} tok/s)")
        if key in self.cell_labels:
            self.fill_cell(self.cell_labels[key], prompt_index, image_index)

    def on_error(
        self, message: str, prompt_index: int, image_index: int, params: dict
    ):
        key = (prompt_index, image_index)
        params = {**params, "elapsed": time.time() - self.started_at.pop(key, time.time())}
        self.failed[key] = message
        self.params[key] = params
        self.write_log(key, OUTPUT_DIR / "ERROR", params)
        stats = self.stats_of(params)
        print(f"error for {prompt_index + 1}{chr(97 + image_index)}: {message} "
              f"({stats['seconds']}s, {stats['tokens']} tok)")
        if key in self.cell_labels:
            self.fill_cell(self.cell_labels[key], prompt_index, image_index)

    def closeEvent(self, event):
        self.worker.requestInterruption()
        self.worker.wait(2000)
        self.log_file.close()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = PromptGridApp(load_prompts(PROMPTS_FILE))
    window.show()

    for sig in (signal.SIGABRT, signal.SIGINT, signal.SIGSEGV, signal.SIGTERM):
        signal.signal(sig, lambda sig, frame: window.close())

    timer = QTimer()
    timer.start(200)
    timer.timeout.connect(lambda: None)

    sys.exit(app.exec())
