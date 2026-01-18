#!/usr/bin/env python3

import sys
import asyncio
from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication, QGridLayout, QLabel, QWidget

from src.chat import chat_response, load_config

IMAGE_WIDTH, IMAGE_HEIGHT = 320,320

async def create_svg(config, messages):
    full_answer = ""
    async for words in chat_response(config, messages):
        full_answer += words
    return full_answer

class SvgWorker(QThread):
    svg_generated = pyqtSignal(str, int)  # (svg_content, cell_index)

    def __init__(self, config, cell_index):
        super().__init__()
        self.config = config
        self.cell_index = cell_index

    def run(self):
        # We can't use 'async def' in QThread.run(), so we create and run a new event loop
        asyncio.set_event_loop(asyncio.new_event_loop())
        loop = asyncio.get_event_loop()

        messages = [
            {
                "role": "system",
                "content": self.config["system-prompt"] + "",
            },
            {
                "role": "user",
                "content": (
                    "Create an SVG of a realistically looking city-map (i.e. bird view like on a 'treasure map')"
                    " of a small self-sustained town, annotate important elements in the map (as text)."
                    " Make it look production ready - just the snippet without comments, no explanation or description."
                    " Take your time, it may be as detailed as possible for you."
                ),
            },
        ]

        full_answer = ""
        try:
            svg_content = loop.run_until_complete(create_svg(self.config, messages))
        except Exception as e:
            svg_content = f"<svg><text x='10' y='20' fill='red'>Error: {str(e)}</text></svg>"

        self.svg_generated.emit(svg_content, self.cell_index)


class ImageGridApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("4x4 SVG Grid")
        self.setGeometry(100, 100, 400, 400)

        # Setup grid layout
        self.grid = QGridLayout()
        self.labels = []
        for i in range(4):
            row = []
            for j in range(4):
                label = QLabel()
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                label.setStyleSheet("border: 1px solid #ccc; background-color: #f8f8f8;")
                self.grid.addWidget(label, i, j)
                row.append(label)
            self.labels.append(row)

        self.setLayout(self.grid)

        # State
        self.config = load_config()
        self.counter = 0
        self.total_cells = 16
        self.workers = []

        # Timer to trigger next SVG generation (500ms delay between requests)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.generate_next_svg)
        self.timer.start(500)

    def generate_next_svg(self):
        if self.counter >= self.total_cells:
            self.timer.stop()
            print("All SVGs generated.")
            return

        row = self.counter // 4
        col = self.counter % 4
        cell_index = self.counter

        # Show loading state
        self.labels[row][col].setText(f"Generating {cell_index + 1}/{self.total_cells}...")

        # Create and start worker in background thread
        worker = SvgWorker(self.config, cell_index)
        worker.svg_generated.connect(self.on_svg_generated)
        worker.finished.connect(worker.deleteLater)  # Clean up thread

        self.workers.append(worker)
        worker.start()

        self.counter += 1

    def on_svg_generated(self, svg_content: str, cell_index: int):
        row = cell_index // 4
        col = cell_index % 4
        label = self.labels[row][col]
        print(svg_content)

        try:
            # Create SVG renderer from string
            renderer = QSvgRenderer(svg_content.encode('utf-8'))
            pixmap = QPixmap(IMAGE_WIDTH, IMAGE_HEIGHT)  # Larger size for clarity
            pixmap.fill(Qt.GlobalColor.transparent)

            painter = QPainter(pixmap)
            renderer.render(painter)
            painter.end()

            # Scale and set to label
            scaled_pixmap = pixmap.scaled(
                IMAGE_WIDTH, IMAGE_HEIGHT,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            label.setPixmap(scaled_pixmap)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        except Exception as e:
            raise
            label.setText(f"Render Error: {str(e)}")
            label.setStyleSheet("border: 1px solid red; background-color: #ffcccc;")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = ImageGridApp()
    window.show()
    sys.exit(app.exec())
