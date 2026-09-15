#!/usr/bin/env python3

import sys
import asyncio
from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication, QGridLayout, QLabel, QWidget
import signal
from src.chat import chat_response, load_config

IMAGES_V = 4
IMAGES_H = 4

IMAGE_WIDTH, IMAGE_HEIGHT = 320, 320


async def create_svg():
    config = load_config("svg_gen.yaml")
    system_prompt = config.get("system-prompt")
    messages = [
        *(({"role": "system", "content": system_prompt},) if system_prompt else () ),
        {"role": "user", "content": config["prompt"]},
    ]
    full_answer = ""
    async for words in chat_response(config, messages):
        full_answer += words
        print(words, end='')
    return full_answer


class SvgWorker(QThread):
    svg_generated = pyqtSignal(str, int)  # (svg_content, cell_index)

    def __init__(self, count):
        super().__init__()
        self.count = count

    def run(self):
        asyncio.set_event_loop(asyncio.new_event_loop())
        loop = asyncio.get_event_loop()

        for i in range(IMAGES_V * IMAGES_H):
            svg_content = loop.run_until_complete(create_svg())
            # try:
            #     svg_content = loop.run_until_complete(create_svg())
            # except Exception as e:
            #     print(e)
            #     svg_content = f"<svg><text x='10' y='20' fill='red'>Error: {str(e)}</text></svg>"

            self.svg_generated.emit(svg_content, i)


class ImageGridApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{IMAGES_H}x{IMAGES_V} SVG Grid")
        self.setGeometry(100, 100, IMAGES_H * (IMAGE_WIDTH+20), IMAGES_V * (IMAGE_HEIGHT+20))
        self.grid = QGridLayout()
        self.labels = []
        for i in range(IMAGES_V):
            row = []
            for j in range(IMAGES_H):
                label = QLabel()
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                label.setStyleSheet("border: 1px solid #ccc; background-color: #f8f8f8;")
                self.grid.addWidget(label, i, j)
                row.append(label)
            self.labels.append(row)
        self.setLayout(self.grid)

        self.total_cells = IMAGES_V * IMAGES_H

        self.worker = SvgWorker(self.total_cells)
        self.worker.svg_generated.connect(self.on_svg_generated)
        self.worker.start()

    def generate_next_svg(self):
        if self.counter >= self.total_cells:
            self.timer.stop()
            print("All SVGs generated.")
            return

        row = self.counter // IMAGES_V
        col = self.counter % IMAGES_H
        cell_index = self.counter

        self.labels[row][col].setText(f"Generating {cell_index + 1}/{self.total_cells}...")

        worker = SvgWorker(self.config, cell_index)
        worker.svg_generated.connect(self.on_svg_generated)
        worker.finished.connect(worker.deleteLater)

        self.workers.append(worker)
        worker.start()

        self.counter += 1

    def on_svg_generated(self, svg_content: str, cell_index: int):
        row = cell_index // IMAGES_H
        col = cell_index % IMAGES_V
        label = self.labels[row][col]
        print(f"Received SVG for cell {cell_index}: {svg_content[:100]}...")  # Log first 100 chars
        if svg_content[-1] != ">":  svg_content +=">"

        with open(f"svg_out-{cell_index}-X.svg", "w") as out_file:
            out_file.write(svg_content)

        try:
            renderer = QSvgRenderer(svg_content.encode('utf-8'))
            pixmap = QPixmap(IMAGE_WIDTH, IMAGE_HEIGHT)
            pixmap.fill(Qt.GlobalColor.transparent)

            painter = QPainter(pixmap)
            renderer.render(painter)
            painter.end()

            scaled_pixmap = pixmap.scaled(
                IMAGE_WIDTH, IMAGE_HEIGHT,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            label.setPixmap(scaled_pixmap)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        except Exception as e:
            print(e)
            label.setText(f"Render Error: {str(e)}")
            label.setStyleSheet("border: 1px solid red; background-color: #ffcccc;")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = ImageGridApp()
    window.show()

    for sig in (signal.SIGABRT, signal.SIGINT, signal.SIGSEGV, signal.SIGTERM):
        signal.signal(sig, lambda signal, frame: window.close())

    # catch the interpreter every now and then to be able to catch signals
    timer = QTimer()
    timer.start(200)
    timer.timeout.connect(lambda: None)

    sys.exit(app.exec())
