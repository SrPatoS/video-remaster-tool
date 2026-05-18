from __future__ import annotations

import logging
import shutil
from pathlib import Path

from PySide6.QtCore import QObject, QRect, QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QAction, QPainter, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QProgressBar,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from config import OUTPUT_DIR, PREVIEW_DIR, detect_environment, ensure_directories
from ffmpeg_utils import format_time, get_duration, parse_time
from processor import CancelToken, PreviewOptions, ProcessOptions, VideoProcessor


class QtLogHandler(logging.Handler, QObject):
    message = Signal(str)

    def __init__(self) -> None:
        logging.Handler.__init__(self)
        QObject.__init__(self)
        self.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s", "%H:%M:%S"))

    def emit(self, record: logging.LogRecord) -> None:
        self.message.emit(self.format(record))


class CompareImageWidget(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.original = QPixmap()
        self.processed = QPixmap()
        self.ratio = 0.5
        self.zoom = 1.0
        self.setMinimumHeight(260)

    def set_images(self, original: Path, processed: Path) -> None:
        self.original = QPixmap(str(original))
        self.processed = QPixmap(str(processed))
        self.updateGeometry()
        self.update()

    def set_ratio(self, ratio: int) -> None:
        self.ratio = max(0.0, min(1.0, ratio / 100.0))
        self.update()

    def set_zoom(self, zoom_percent: int) -> None:
        self.zoom = max(0.1, zoom_percent / 100.0)
        self.updateGeometry()
        self.update()

    def sizeHint(self):
        if self.original.isNull():
            return super().sizeHint()
        size = self.original.size()
        return QSize(max(1, int(size.width() * self.zoom)), max(1, int(size.height() * self.zoom)))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        if self.original.isNull() or self.processed.isNull():
            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Preview ainda não gerado")
            return

        target = self._target_rect()
        painter.drawPixmap(target, self.original)
        clip_width = int(target.width() * self.ratio)
        painter.save()
        painter.setClipRect(QRect(target.left(), target.top(), clip_width, target.height()))
        painter.drawPixmap(target, self.processed)
        painter.restore()

        x = target.left() + clip_width
        painter.setPen(Qt.GlobalColor.white)
        painter.drawLine(x, target.top(), x, target.bottom())
        painter.drawText(target.adjusted(12, 12, -12, -12), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, "Processado")
        painter.drawText(target.adjusted(12, 12, -12, -12), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight, "Original")

    def _target_rect(self) -> QRect:
        base = self.original.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        width = min(max(1, int(base.width() * self.zoom)), self.width())
        height = min(max(1, int(base.height() * self.zoom)), self.height())
        left = (self.width() - width) // 2
        top = (self.height() - height) // 2
        return QRect(left, top, width, height)


class ImageLabel(QLabel):
    def __init__(self, title: str) -> None:
        super().__init__(title)
        self.path: Path | None = None
        self.zoom = 1.0
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(240, 180)
        self.setStyleSheet("background:#111;color:#ddd;")

    def set_image(self, path: Path) -> None:
        self.path = path
        self._refresh()

    def set_zoom(self, zoom_percent: int) -> None:
        self.zoom = max(0.1, zoom_percent / 100.0)
        self._refresh()

    def _refresh(self) -> None:
        if not self.path:
            return
        pixmap = QPixmap(str(self.path))
        if pixmap.isNull():
            self.setText("Não foi possível carregar imagem")
            return
        current = self.size()
        size = QSize(max(1, int(current.width() * self.zoom)), max(1, int(current.height() * self.zoom)))
        self.setPixmap(pixmap.scaled(size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))


class ProcessThread(QThread):
    progress = Signal(int, str, dict)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, logger: logging.Logger, options: ProcessOptions, token: CancelToken) -> None:
        super().__init__()
        self.logger = logger
        self.options = options
        self.token = token

    def run(self) -> None:
        try:
            processor = VideoProcessor(self.logger, self.progress.emit, self.token)
            output = processor.process(self.options)
            self.finished_ok.emit(str(output))
        except Exception as exc:
            self.failed.emit(str(exc))


class PreviewThread(QThread):
    progress = Signal(int, str, dict)
    finished_ok = Signal(str, str)
    failed = Signal(str)

    def __init__(self, logger: logging.Logger, options: PreviewOptions) -> None:
        super().__init__()
        self.logger = logger
        self.options = options

    def run(self) -> None:
        try:
            processor = VideoProcessor(self.logger, self.progress.emit)
            original, processed = processor.generate_preview(self.options)
            self.finished_ok.emit(str(original), str(processed))
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self, logger: logging.Logger) -> None:
        super().__init__()
        ensure_directories()
        self.logger = logger
        self.video_path: Path | None = None
        self.duration_seconds = 0.0
        self.process_thread: ProcessThread | None = None
        self.preview_thread: PreviewThread | None = None
        self.cancel_token: CancelToken | None = None
        self.preview_original: Path | None = None
        self.preview_processed: Path | None = None

        self.setWindowTitle("AI Video Remaster")
        self.resize(1280, 860)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.video_widget = QVideoWidget()
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video_widget)

        self._build_ui()
        self._connect_signals()
        self._attach_logger()
        self._log_environment()

    def _build_ui(self) -> None:
        root = QWidget()
        main_layout = QVBoxLayout(root)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        main_layout.addWidget(splitter, 1)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(self.video_widget, 3)

        player_controls = QHBoxLayout()
        self.open_button = QPushButton("Selecionar vídeo")
        self.play_button = QPushButton("Play")
        self.player_slider = QSlider(Qt.Orientation.Horizontal)
        self.time_label = QLabel("00:00:00.000 / 00:00:00.000")
        player_controls.addWidget(self.open_button)
        player_controls.addWidget(self.play_button)
        player_controls.addWidget(self.player_slider, 1)
        player_controls.addWidget(self.time_label)
        left_layout.addLayout(player_controls)

        selection_group = QGroupBox("Trecho e configurações")
        form = QFormLayout(selection_group)
        self.start_edit = QLineEdit("00:00:00.000")
        self.end_edit = QLineEdit("00:00:00.000")
        row_times = QHBoxLayout()
        self.mark_start_button = QPushButton("Marcar início")
        self.mark_end_button = QPushButton("Marcar fim")
        row_times.addWidget(self.mark_start_button)
        row_times.addWidget(self.mark_end_button)
        form.addRow("Tempo inicial", self.start_edit)
        form.addRow("Tempo final", self.end_edit)
        form.addRow("", row_times)

        self.upscale_combo = QComboBox()
        self.upscale_combo.addItems(["Original", "2x", "4x"])
        self.fps_combo = QComboBox()
        self.fps_combo.addItems(["Original", "30", "60"])
        form.addRow("Upscale", self.upscale_combo)
        form.addRow("FPS", self.fps_combo)

        self.esrgan_check = QCheckBox("Ativar Real-ESRGAN")
        self.rife_check = QCheckBox("Ativar RIFE")
        self.denoise_check = QCheckBox("Ativar denoise leve")
        self.sharpen_check = QCheckBox("Ativar sharpen leve")
        self.esrgan_check.setChecked(True)
        self.sharpen_check.setChecked(True)
        form.addRow("", self.esrgan_check)
        form.addRow("", self.rife_check)
        form.addRow("", self.denoise_check)
        form.addRow("", self.sharpen_check)

        output_row = QHBoxLayout()
        self.output_edit = QLineEdit(str(OUTPUT_DIR))
        self.output_button = QPushButton("Escolher")
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(self.output_button)
        form.addRow("Pasta de saída", output_row)
        left_layout.addWidget(selection_group)

        process_row = QHBoxLayout()
        self.preview_button = QPushButton("Gerar Preview")
        self.process_button = QPushButton("Processar")
        self.cancel_button = QPushButton("Cancelar")
        self.cancel_button.setEnabled(False)
        process_row.addWidget(self.preview_button)
        process_row.addWidget(self.process_button)
        process_row.addWidget(self.cancel_button)
        left_layout.addLayout(process_row)

        self.process_progress = QProgressBar()
        self.eta_label = QLabel("Pronto")
        left_layout.addWidget(self.process_progress)
        left_layout.addWidget(self.eta_label)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        preview_group = QGroupBox("Preview")
        preview_layout = QVBoxLayout(preview_group)
        preview_controls = QHBoxLayout()
        self.compare_check = QCheckBox("Comparar antes/depois")
        self.compare_check.setChecked(True)
        self.compare_slider = QSlider(Qt.Orientation.Horizontal)
        self.compare_slider.setRange(0, 100)
        self.compare_slider.setValue(50)
        self.zoom_spin = QSpinBox()
        self.zoom_spin.setRange(25, 400)
        self.zoom_spin.setValue(100)
        self.zoom_spin.setSuffix("%")
        self.save_preview_button = QPushButton("Salvar preview PNG")
        self.save_preview_button.setEnabled(False)
        preview_controls.addWidget(self.compare_check)
        preview_controls.addWidget(QLabel("Slider"))
        preview_controls.addWidget(self.compare_slider, 1)
        preview_controls.addWidget(QLabel("Zoom"))
        preview_controls.addWidget(self.zoom_spin)
        preview_controls.addWidget(self.save_preview_button)
        preview_layout.addLayout(preview_controls)

        labels_row = QHBoxLayout()
        self.original_label = ImageLabel("Original")
        self.processed_label = ImageLabel("Processado")
        labels_row.addWidget(self.original_label)
        labels_row.addWidget(self.processed_label)
        preview_layout.addLayout(labels_row, 1)

        self.compare_widget = CompareImageWidget()
        self.compare_scroll = QScrollArea()
        self.compare_scroll.setWidgetResizable(True)
        self.compare_scroll.setWidget(self.compare_widget)
        preview_layout.addWidget(self.compare_scroll, 2)
        right_layout.addWidget(preview_group, 3)

        logs_group = QGroupBox("Logs")
        logs_layout = QVBoxLayout(logs_group)
        self.logs = QTextEdit()
        self.logs.setReadOnly(True)
        logs_layout.addWidget(self.logs)
        right_layout.addWidget(logs_group, 2)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setSizes([680, 600])
        self.setCentralWidget(root)

    def _connect_signals(self) -> None:
        self.open_button.clicked.connect(self.open_video)
        self.play_button.clicked.connect(self.toggle_play)
        self.mark_start_button.clicked.connect(self.mark_start)
        self.mark_end_button.clicked.connect(self.mark_end)
        self.output_button.clicked.connect(self.choose_output)
        self.process_button.clicked.connect(self.start_processing)
        self.preview_button.clicked.connect(self.start_preview)
        self.cancel_button.clicked.connect(self.cancel_processing)
        self.player.positionChanged.connect(self.on_position_changed)
        self.player.durationChanged.connect(self.on_duration_changed)
        self.player_slider.sliderMoved.connect(self.seek_player)
        self.compare_slider.valueChanged.connect(self.compare_widget.set_ratio)
        self.zoom_spin.valueChanged.connect(self.compare_widget.set_zoom)
        self.zoom_spin.valueChanged.connect(self.original_label.set_zoom)
        self.zoom_spin.valueChanged.connect(self.processed_label.set_zoom)
        self.compare_check.toggled.connect(self.compare_scroll.setVisible)
        self.save_preview_button.clicked.connect(self.save_preview)

    def _attach_logger(self) -> None:
        self.qt_log_handler = QtLogHandler()
        self.qt_log_handler.setLevel(logging.INFO)
        self.qt_log_handler.message.connect(self.append_log)
        self.logger.addHandler(self.qt_log_handler)

    def _log_environment(self) -> None:
        env = detect_environment()
        self.logger.info("FFmpeg: %s", env.ffmpeg or "não encontrado")
        self.logger.info("FFprobe: %s", env.ffprobe or "não encontrado")
        self.logger.info("GPU NVIDIA: %s", env.nvidia_gpu or "não detectada")
        self.logger.info("CUDA/PyTorch: %s", "disponível" if env.torch_cuda else "não disponível")

    def append_log(self, message: str) -> None:
        self.logs.append(message)
        self.logs.verticalScrollBar().setValue(self.logs.verticalScrollBar().maximum())

    def open_video(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar vídeo",
            "",
            "Vídeos (*.mp4 *.mkv *.mov *.avi *.webm *.m4v);;Todos (*.*)",
        )
        if not path:
            return
        self.video_path = Path(path)
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.play()
        self.play_button.setText("Pause")
        try:
            self.duration_seconds = get_duration(self.video_path)
            self.start_edit.setText("00:00:00.000")
            self.end_edit.setText(format_time(self.duration_seconds))
        except Exception as exc:
            QMessageBox.warning(self, "Vídeo", f"Vídeo aberto, mas FFprobe falhou:\n{exc}")
        self.logger.info("Vídeo selecionado: %s", path)

    def toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
            self.play_button.setText("Play")
        else:
            self.player.play()
            self.play_button.setText("Pause")

    def on_position_changed(self, position_ms: int) -> None:
        if not self.player_slider.isSliderDown():
            self.player_slider.setValue(position_ms)
        current = position_ms / 1000.0
        self.time_label.setText(f"{format_time(current)} / {format_time(self.duration_seconds)}")

    def on_duration_changed(self, duration_ms: int) -> None:
        self.player_slider.setRange(0, max(0, duration_ms))
        self.duration_seconds = duration_ms / 1000.0
        if duration_ms > 0:
            self.end_edit.setText(format_time(self.duration_seconds))

    def seek_player(self, position_ms: int) -> None:
        self.player.setPosition(position_ms)

    def mark_start(self) -> None:
        self.start_edit.setText(format_time(self.player.position() / 1000.0))

    def mark_end(self) -> None:
        self.end_edit.setText(format_time(self.player.position() / 1000.0))

    def choose_output(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "Escolher pasta de saída", self.output_edit.text())
        if directory:
            self.output_edit.setText(directory)

    def _collect_common_options(self) -> dict:
        upscale_text = self.upscale_combo.currentText()
        fps_text = self.fps_combo.currentText()
        return {
            "upscale": 1 if upscale_text == "Original" else int(upscale_text.replace("x", "")),
            "target_fps": None if fps_text == "Original" else float(fps_text),
            "use_realesrgan": self.esrgan_check.isChecked(),
            "use_rife": self.rife_check.isChecked(),
            "denoise": self.denoise_check.isChecked(),
            "sharpen": self.sharpen_check.isChecked(),
        }

    def _validate_video_selected(self) -> Path:
        if not self.video_path or not self.video_path.exists():
            raise ValueError("Selecione um vídeo primeiro.")
        return self.video_path

    def start_processing(self) -> None:
        try:
            video = self._validate_video_selected()
            start = parse_time(self.start_edit.text())
            end = parse_time(self.end_edit.text())
            common = self._collect_common_options()
            options = ProcessOptions(
                input_video=video,
                output_dir=Path(self.output_edit.text()),
                start_time=start,
                end_time=end,
                **common,
            )
        except Exception as exc:
            QMessageBox.warning(self, "Configuração inválida", str(exc))
            return

        self.process_progress.setValue(0)
        self.cancel_token = CancelToken()
        self.process_thread = ProcessThread(self.logger, options, self.cancel_token)
        self.process_thread.progress.connect(self.on_process_progress)
        self.process_thread.finished_ok.connect(self.on_process_finished)
        self.process_thread.failed.connect(self.on_process_failed)
        self._set_processing_enabled(False)
        self.process_thread.start()

    def start_preview(self) -> None:
        try:
            video = self._validate_video_selected()
            common = self._collect_common_options()
            options = PreviewOptions(
                input_video=video,
                current_time=self.player.position() / 1000.0,
                **common,
            )
        except Exception as exc:
            QMessageBox.warning(self, "Preview", str(exc))
            return
        self.preview_button.setEnabled(False)
        self.preview_thread = PreviewThread(self.logger, options)
        self.preview_thread.progress.connect(self.on_process_progress)
        self.preview_thread.finished_ok.connect(self.on_preview_finished)
        self.preview_thread.failed.connect(self.on_preview_failed)
        self.preview_thread.start()

    def cancel_processing(self) -> None:
        if self.cancel_token:
            self.cancel_token.cancel()
            self.logger.info("Cancelamento solicitado. A etapa atual será interrompida assim que possível.")
        self.cancel_button.setEnabled(False)

    def _set_processing_enabled(self, enabled: bool) -> None:
        self.process_button.setEnabled(enabled)
        self.preview_button.setEnabled(enabled)
        self.cancel_button.setEnabled(not enabled)

    def on_process_progress(self, percent: int, message: str, meta: dict) -> None:
        self.process_progress.setValue(percent)
        remaining = meta.get("remaining")
        fps = meta.get("processing_fps", 0.0)
        if remaining is None:
            self.eta_label.setText(message)
        else:
            self.eta_label.setText(f"{message} | ETA {format_time(remaining)} | {fps:.2f} fps proc.")

    def on_process_finished(self, output: str) -> None:
        self._set_processing_enabled(True)
        self.process_progress.setValue(100)
        QMessageBox.information(self, "Concluído", f"Vídeo salvo em:\n{output}")

    def on_process_failed(self, error: str) -> None:
        self._set_processing_enabled(True)
        QMessageBox.critical(self, "Erro no processamento", error)

    def on_preview_finished(self, original: str, processed: str) -> None:
        self.preview_button.setEnabled(True)
        self.preview_original = Path(original)
        self.preview_processed = Path(processed)
        self.original_label.set_image(self.preview_original)
        self.processed_label.set_image(self.preview_processed)
        self.compare_widget.set_images(self.preview_original, self.preview_processed)
        self.save_preview_button.setEnabled(True)
        self.logger.info("Preview exibido.")

    def on_preview_failed(self, error: str) -> None:
        self.preview_button.setEnabled(True)
        QMessageBox.critical(self, "Erro no preview", error)

    def save_preview(self) -> None:
        if not self.preview_processed:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar preview",
            str(PREVIEW_DIR / "preview_processado.png"),
            "PNG (*.png)",
        )
        if path:
            shutil.copy2(self.preview_processed, path)
            self.logger.info("Preview salvo em: %s", path)


def run_app(logger: logging.Logger) -> int:
    app = QApplication([])
    window = MainWindow(logger)
    window.show()
    return app.exec()
