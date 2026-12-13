import math
import importlib
import time
from typing import Any

from PyQt6.QtCore import QEvent, QTimer, Qt
from PyQt6.QtGui import QColor, QImage, QKeySequence, QPainter
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)


class _ConfigPage(QWidget):
    def __init__(self):
        super().__init__()
        self.performance_view: Any = None

    def set_performance_active(self, active):
        if self.performance_view is not None:
            self.performance_view.set_config_page_active(active)


class HotkeyButton(QPushButton):
    def __init__(self, default_text="Ctrl", on_changed=None):
        super().__init__()
        self.setObjectName("keyButton")
        self.setText(default_text)
        self._default_text = default_text
        self._on_changed = on_changed
        self._capturing = False
        self._pending_key = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self.start_capture)
        application = QApplication.instance()
        if application is not None:
            application.installEventFilter(self)

    def start_capture(self):
        self._capturing = True
        self._pending_key = None
        self.setText("Press key...")
        self.setFocus()

    def eventFilter(self, watched, event):
        if not self._capturing:
            return super().eventFilter(watched, event)

        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Escape:
                self._set_key(self._default_text)
                self._capturing = False
                self._pending_key = None
                return True

            if key in (Qt.Key.Key_Alt, Qt.Key.Key_Meta):
                self._pending_key = None
                self.setText("Press a key...")
                return True

            if key == Qt.Key.Key_Control:
                self._pending_key = "Ctrl"
                self.setText("Ctrl")
                return True

            if key == Qt.Key.Key_Shift:
                self._pending_key = "Shift"
                self.setText("Shift")
                return True

            if key == Qt.Key.Key_CapsLock:
                self._pending_key = "Caps Lock"
                self.setText("Caps Lock")
                return True

            modifiers = event.modifiers()
            pressed = []
            if modifiers & Qt.KeyboardModifier.ShiftModifier and key != Qt.Key.Key_Shift:
                pressed.append("Shift")
            if modifiers & Qt.KeyboardModifier.ControlModifier and key != Qt.Key.Key_Control:
                pressed.append("Ctrl")
            if modifiers & Qt.KeyboardModifier.AltModifier and key != Qt.Key.Key_Alt:
                pressed.append("Alt")
            if modifiers & Qt.KeyboardModifier.MetaModifier and key != Qt.Key.Key_Meta:
                pressed.append("Win")

            text = QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)
            if text and text.lower() in {"alt", "meta", "win"}:
                self._pending_key = None
                self.setText("Press a key...")
                return True

            self._pending_key = " + ".join(pressed + [text or "Unknown"])
            self.setText(self._pending_key)
            return True

        if self._capturing and event.type() == QEvent.Type.KeyRelease:
            if self._pending_key is not None:
                self._set_key(self._pending_key)
                self._capturing = False
                self._pending_key = None
                return True

        return super().eventFilter(watched, event)

    def _set_key(self, value):
        self.setText(value)
        if self._on_changed:
            self._on_changed(value)


def build_setting_row(toggle_text, keybind, on_keybind_changed=None):
    row = QHBoxLayout()
    row.setSpacing(8)

    toggle = QFrame()
    toggle.setObjectName("configBox")
    toggle_layout = QVBoxLayout(toggle)
    toggle_layout.setContentsMargins(12, 8, 12, 8)
    toggle_label = QLabel(toggle_text)
    toggle_label.setObjectName("configLabel")
    toggle_layout.addWidget(toggle_label)

    key = HotkeyButton(keybind, on_keybind_changed)

    row.addWidget(toggle, 3)
    row.addWidget(key, 1)
    return row


def build_value_row(label_text, value_widget):
    row = QFrame()
    row.setObjectName("configBox")
    row_layout = QHBoxLayout(row)
    row_layout.setContentsMargins(12, 5, 8, 5)
    row_layout.setSpacing(8)

    label = QLabel(label_text)
    label.setObjectName("configLabel")
    row_layout.addWidget(label)
    row_layout.addStretch()
    row_layout.addWidget(value_widget)
    return row


class _SystemMetricsSampler:
    def __init__(self):
        self._psutil: Any = None
        self._process: Any = None
        self._cpu_sample_initialized = False
        self._previous_sample_at: float | None = None
        self._previous_thread_times: dict[int, float] = {}
        self._nvml: Any = None
        self._gpu_handle: Any = None
        self._gpu_error: str | None = None

    def sample(self, worker_thread_ids):
        metrics = {
            "cpu": None,
            "worker_cpu": None,
            "ram_used": None,
            "ram_total": None,
            "gpu_utilization": None,
            "gpu_memory_used": None,
            "gpu_memory_total": None,
            "gpu_temperature": None,
            "errors": [],
        }
        if self._psutil is None:
            try:
                self._psutil = importlib.import_module("psutil")
            except ImportError:
                metrics["errors"].append("Install psutil for CPU and RAM metrics.")
        if self._psutil is not None:
            psutil_module: Any = self._psutil
            try:
                cpu_usage = psutil_module.cpu_percent(interval=None)
                if self._cpu_sample_initialized:
                    metrics["cpu"] = cpu_usage
                self._cpu_sample_initialized = True
                memory = psutil_module.virtual_memory()
                metrics["ram_used"] = memory.used
                metrics["ram_total"] = memory.total
            except psutil_module.Error as error:
                metrics["errors"].append(f"CPU/RAM metrics unavailable: {error}")
            try:
                if self._process is None:
                    self._process = psutil_module.Process()
                self._sample_worker_cpu(metrics, worker_thread_ids)
            except psutil_module.Error as error:
                metrics["errors"].append(
                    f"Worker-thread CPU metrics unavailable: {error}"
                )

        self._sample_gpu(metrics)
        return metrics

    def _sample_worker_cpu(self, metrics, worker_thread_ids):
        now = time.perf_counter()
        thread_times = {
            item.id: item.user_time + item.system_time
            for item in self._process.threads()
            if item.id in worker_thread_ids.values()
        }
        if self._previous_sample_at is not None:
            elapsed = now - self._previous_sample_at
            cpu_seconds = sum(
                max(0.0, current - self._previous_thread_times.get(thread_id, current))
                for thread_id, current in thread_times.items()
            )
            if elapsed > 0:
                metrics["worker_cpu"] = cpu_seconds / elapsed * 100.0
        self._previous_sample_at = now
        self._previous_thread_times = thread_times

    def _sample_gpu(self, metrics):
        if self._gpu_error is not None:
            metrics["errors"].append(f"GPU metrics unavailable: {self._gpu_error}")
            return
        if self._nvml is None:
            try:
                self._nvml = importlib.import_module("pynvml")
            except ImportError:
                self._gpu_error = "install nvidia-ml-py"
                metrics["errors"].append(f"GPU metrics unavailable: {self._gpu_error}")
                return
            try:
                self._nvml.nvmlInit()
                self._gpu_handle = self._nvml.nvmlDeviceGetHandleByIndex(0)
            except self._nvml.NVMLError as error:
                self._gpu_error = str(error)
                metrics["errors"].append(f"GPU metrics unavailable: {error}")
                return
        try:
            utilization = self._nvml.nvmlDeviceGetUtilizationRates(self._gpu_handle)
            memory = self._nvml.nvmlDeviceGetMemoryInfo(self._gpu_handle)
            metrics["gpu_utilization"] = utilization.gpu
            metrics["gpu_memory_used"] = memory.used
            metrics["gpu_memory_total"] = memory.total
            try:
                metrics["gpu_temperature"] = self._nvml.nvmlDeviceGetTemperature(
                    self._gpu_handle,
                    self._nvml.NVML_TEMPERATURE_GPU,
                )
            except self._nvml.NVMLError as error:
                metrics["errors"].append(f"GPU temperature unavailable: {error}")
        except self._nvml.NVMLError as error:
            metrics["errors"].append(f"GPU metrics unavailable: {error}")


class _PerformanceView(QWidget):
    def __init__(self, snapshot_provider, reset_callback):
        super().__init__()
        self._snapshot_provider = snapshot_provider
        self._reset_callback = reset_callback
        self._system_sampler = _SystemMetricsSampler()
        self._config_page_active = False
        self._performance_selected = False
        self._labels = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        toolbar = QHBoxLayout()
        self.window_label = QLabel("Statistics window: 0.0 s")
        self.window_label.setObjectName("panelCaption")
        self.window_label.setToolTip(
            "FPS rates and dropped-frame counts are measured since reset. "
            "Latency percentiles use up to the most recent 4096 samples."
        )
        toolbar.addWidget(self.window_label)
        toolbar.addStretch()
        reset_button = QPushButton("Reset Statistics")
        reset_button.setObjectName("keyButton")
        reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_button.clicked.connect(self._reset_statistics)
        toolbar.addWidget(reset_button)
        layout.addLayout(toolbar)

        columns = QHBoxLayout()
        columns.setSpacing(14)
        pipeline = QWidget()
        pipeline_layout = QVBoxLayout(pipeline)
        pipeline_layout.setContentsMargins(0, 0, 0, 0)
        self._pipeline_layout = pipeline_layout
        self._add_heading(pipeline_layout, "Pipeline Timing (ms)")
        latency_header = QGridLayout()
        latency_header.setHorizontalSpacing(5)
        for column, heading in enumerate(("", "Now", "P50", "P95", "P99")):
            label = QLabel(heading)
            label.setObjectName("panelCaption")
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            latency_header.addWidget(label, 0, column)
        latency_header.setColumnStretch(0, 3)
        for column in range(1, 5):
            latency_header.setColumnStretch(column, 1)
        pipeline_layout.addLayout(latency_header)
        for name, key in (
            ("Capture", "capture"),
            ("Preprocess", "preprocess"),
            ("Inference", "inference"),
            ("Postprocess", "postprocess"),
            ("Total pipeline", "total"),
        ):
            self._add_latency_row(name, key)
        self._add_heading(pipeline_layout, "Pipeline Statistics")
        for label, group, key in (
            ("Capture FPS", "fps", "capture"),
            ("Inference FPS", "fps", "inference"),
            ("Publish FPS", "fps", "published"),
            ("Dropped Frames/s", "dropped", "dropped"),
            ("Frames Captured", "count", "captured"),
            ("Frames Inferred", "count", "inference"),
            ("Frames Published", "count", "published"),
        ):
            self._add_metric_row(pipeline_layout, group, label, key)
        pipeline_layout.addStretch()

        system_model = QWidget()
        system_layout = QVBoxLayout(system_model)
        system_layout.setContentsMargins(0, 0, 0, 0)
        self._add_heading(system_layout, "System")
        for label, key in (
            ("GPU Usage", "gpu_utilization"),
            ("GPU VRAM Used / Total", "gpu_memory"),
            ("GPU Temperature", "gpu_temperature"),
            ("CPU Usage", "cpu"),
            ("Worker CPU Usage", "worker_cpu"),
            ("RAM Usage", "ram"),
        ):
            self._add_metric_row(system_layout, "system", label, key)
        self._add_heading(system_layout, "Model")
        for label, key in (
            ("Engine", "engine"),
            ("Backend", "backend"),
            ("Precision", "precision"),
            ("Input", "input_resolution"),
            ("Output", "output_shape"),
            ("GPU", "gpu"),
        ):
            self._add_metric_row(system_layout, "model", label, key)
        system_layout.addStretch()
        columns.addWidget(pipeline, 3)
        columns.addWidget(system_model, 2)
        layout.addLayout(columns, 1)
        self.error_label = QLabel("")
        self.error_label.setObjectName("panelCaption")
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(500)
        self._refresh_timer.timeout.connect(self.refresh)

    def _add_heading(self, layout, text):
        heading = QLabel(text)
        heading.setObjectName("subheading")
        layout.addWidget(heading)

    def _add_metric_row(self, layout, group, label_text, key):
        row = QFrame()
        row.setObjectName("performanceMetricRow")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(6, 1, 6, 1)
        row_layout.setSpacing(6)
        name = QLabel(label_text)
        name.setObjectName("configLabel")
        name.setWordWrap(True)
        value = QLabel("N/A")
        value.setObjectName("performanceMetricValue")
        value.setMinimumWidth(0)
        value.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        if group == "dropped":
            name.setToolTip(
                "Counts DXcam frame-count gaps and frames overwritten in the latest-frame "
                "mailbox. Other capture backends report mailbox overwrites."
            )
        elif group == "system" and key == "worker_cpu":
            name.setToolTip(
                "Combined CPU time for the capture, inference and preprocessing workers, "
                "expressed as a percentage of one logical core."
            )
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row_layout.addWidget(name, 1)
        row_layout.addWidget(value)
        layout.addWidget(row)
        self._labels[(group, key)] = value

    def _add_latency_row(self, label_text, key):
        row = QWidget()
        row_layout = QGridLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setHorizontalSpacing(5)
        row_layout.setColumnStretch(0, 3)
        for column in range(1, 5):
            row_layout.setColumnStretch(column, 1)
        name = QLabel(label_text)
        name.setObjectName("configLabel")
        name.setWordWrap(True)
        if key == "capture":
            name.setToolTip("Elapsed time from the capture-source timestamp to frame receipt.")
        elif key == "inference":
            name.setToolTip("TensorRT execution, device transfers and synchronization time.")
        elif key == "postprocess":
            name.setToolTip("NMS, tracking and detection-snapshot construction time.")
        elif key == "total":
            name.setToolTip("Elapsed time from the capture timestamp to snapshot publication.")
        row_layout.addWidget(name, 0, 0)
        for column, percentile in enumerate(("current", "p50", "p95", "p99"), 1):
            value = QLabel("—")
            value.setObjectName("performanceMetricValue")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row_layout.addWidget(value, 0, column)
            self._labels[("latency", key, percentile)] = value
        self._pipeline_layout.addWidget(row)

    def _reset_statistics(self):
        if self._reset_callback is not None:
            self._reset_callback()
        self.refresh()

    def set_config_page_active(self, active):
        self._config_page_active = active
        self._update_timer_state()

    def set_performance_selected(self, selected):
        self._performance_selected = selected
        self._update_timer_state()

    def _update_timer_state(self):
        should_run = self._config_page_active and self._performance_selected
        if should_run and not self._refresh_timer.isActive():
            self.refresh()
            self._refresh_timer.start()
        elif not should_run:
            self._refresh_timer.stop()

    def refresh(self):
        pipeline = self._snapshot_provider() if self._snapshot_provider else {}
        system = self._system_sampler.sample(pipeline.get("worker_thread_ids", {}))
        self.window_label.setText(
            f"Statistics window: {pipeline.get('window_seconds', 0.0):.1f} s"
        )

        fps = pipeline.get("fps", {})
        for key in ("capture", "inference", "published"):
            self._labels[("fps", key)].setText(f"{fps.get(key, 0.0):.1f}")
        self._labels[("dropped", "dropped")].setText(
            f"{pipeline.get('dropped_per_second', 0.0):.1f}"
        )
        counts = pipeline.get("counts", {})
        for key in ("captured", "inference", "published"):
            self._labels[("count", key)].setText(f"{counts.get(key, 0):,}")
        for key in ("capture", "preprocess", "inference", "postprocess", "total"):
            values = pipeline.get("latencies", {}).get(key, {})
            for percentile in ("current", "p50", "p95", "p99"):
                value = values.get(percentile)
                self._labels[("latency", key, percentile)].setText(
                    f"{value:.1f}" if value is not None else "—"
                )

        self._set_optional_percent("gpu_utilization", system["gpu_utilization"])
        self._set_optional_memory(
            "gpu_memory", system["gpu_memory_used"], system["gpu_memory_total"]
        )
        temperature = system["gpu_temperature"]
        self._labels[("system", "gpu_temperature")].setText(
            f"{temperature} °C" if temperature is not None else "N/A"
        )
        self._set_optional_percent("cpu", system["cpu"])
        worker_cpu = system["worker_cpu"]
        self._labels[("system", "worker_cpu")].setText(
            f"{worker_cpu:.1f}% core" if worker_cpu is not None else "N/A"
        )
        self._set_optional_memory("ram", system["ram_used"], system["ram_total"])

        model = pipeline.get("model", {})
        for key in (
            "engine",
            "backend",
            "precision",
            "input_resolution",
            "output_shape",
            "gpu",
        ):
            self._labels[("model", key)].setText(model.get(key) or "N/A")
        self.error_label.setText(" · ".join(system["errors"]))

    def _set_optional_percent(self, key, value):
        self._labels[("system", key)].setText(
            f"{value:.1f}%" if value is not None else "N/A"
        )

    def _set_optional_memory(self, key, used, total):
        if used is None or total is None:
            text = "N/A"
        else:
            gib = 1024 ** 3
            text = f"{used / gib:.1f} / {total / gib:.1f} GiB"
        self._labels[("system", key)].setText(text)


class ColorWheel(QWidget):
    def __init__(self, color, on_color_changed):
        super().__init__()
        self.setFixedSize(112, 112)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._color = QColor(color)
        self._on_color_changed = on_color_changed
        self._wheel_image = self._create_wheel_image()

    def _create_wheel_image(self):
        image = QImage(self.size(), QImage.Format.Format_ARGB32)
        center = self.width() / 2
        radius = center - 2
        for y in range(self.height()):
            for x in range(self.width()):
                distance = math.hypot(x - center, y - center)
                if distance > radius:
                    image.setPixelColor(x, y, QColor(0, 0, 0, 0))
                    continue
                hue = (math.atan2(y - center, x - center) / (2 * math.pi) + 0.5) % 1
                saturation = distance / radius
                image.setPixelColor(x, y, QColor.fromHsvF(hue, saturation, 1.0))
        return image

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.drawImage(0, 0, self._wheel_image)

        hue = self._color.hsvHueF()
        saturation = self._color.hsvSaturationF()
        if hue < 0:
            hue = 0
        center = self.width() / 2
        radius = center - 2
        angle = (hue - 0.5) * 2 * math.pi
        marker_x = center + math.cos(angle) * saturation * radius
        marker_y = center + math.sin(angle) * saturation * radius
        painter.setPen(QColor("#ffffff"))
        painter.drawEllipse(int(marker_x - 6), int(marker_y - 6), 12, 12)
        painter.setPen(QColor("#181818"))
        painter.drawEllipse(int(marker_x - 4), int(marker_y - 4), 8, 8)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._set_color_at(event.position().x(), event.position().y())

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._set_color_at(event.position().x(), event.position().y())

    def _set_color_at(self, x, y):
        center = self.width() / 2
        radius = center - 2
        offset_x = x - center
        offset_y = y - center
        distance = math.hypot(offset_x, offset_y)
        if distance > radius:
            return
        hue = (math.atan2(offset_y, offset_x) / (2 * math.pi) + 0.5) % 1
        saturation = distance / radius
        self._color = QColor.fromHsvF(hue, saturation, 1.0)
        self._on_color_changed(self._color.name())
        self.update()

    def set_color(self, color):
        self._color = QColor(color)
        self.update()


def build_config_page(
    on_theme_color_changed,
    settings=None,
    on_keybind_changed=None,
    on_monitor_changed=None,
    performance_snapshot_provider=None,
    on_reset_performance=None,
):
    settings = settings or {}
    keybinds = settings.get("keybinds", {})
    ui_settings = settings.get("ui", {})
    initial_color = ui_settings.get("theme_color", "#ff4dc4")
    page = _ConfigPage()
    page_layout = QHBoxLayout(page)
    page_layout.setContentsMargins(26, 18, 26, 18)

    content = QWidget()
    content_layout = QVBoxLayout(content)
    content_layout.setContentsMargins(0, 0, 0, 0)
    page_layout.addWidget(content, 2)

    view_switch = QHBoxLayout()
    view_switch.setSpacing(6)
    settings_button = QPushButton("Settings")
    performance_button = QPushButton("Performance")
    for button in (settings_button, performance_button):
        button.setObjectName("keyButton")
        button.setCheckable(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        view_switch.addWidget(button)
    settings_button.setChecked(True)
    view_switch.addStretch()

    view_stack = QStackedWidget(content)
    settings_view = QWidget()
    settings_layout = QVBoxLayout(settings_view)
    settings_layout.setContentsMargins(0, 0, 0, 0)
    performance_view = _PerformanceView(
        performance_snapshot_provider,
        on_reset_performance,
    )
    page.performance_view = performance_view
    view_stack.addWidget(settings_view)
    view_stack.addWidget(performance_view)
    content_layout.addLayout(view_switch)
    content_layout.addWidget(view_stack, 1)

    def show_settings():
        settings_button.setChecked(True)
        performance_button.setChecked(False)
        view_stack.setCurrentWidget(settings_view)
        performance_view.set_performance_selected(False)

    def show_performance():
        performance_button.setChecked(True)
        settings_button.setChecked(False)
        view_stack.setCurrentWidget(performance_view)
        performance_view.set_performance_selected(True)

    settings_button.clicked.connect(show_settings)
    performance_button.clicked.connect(show_performance)

    theme_panel = QWidget()
    theme_layout = QVBoxLayout(theme_panel)
    theme_layout.setContentsMargins(0, 0, 0, 0)
    theme_layout.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
    theme_label = QLabel("Theme Color")
    theme_label.setObjectName("configLabel")
    theme_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    theme_layout.addWidget(theme_label)
    color_wheel = ColorWheel(initial_color, on_theme_color_changed)
    theme_layout.addWidget(color_wheel, 0, Qt.AlignmentFlag.AlignHCenter)

    rgb_row = QHBoxLayout()
    rgb_row.setSpacing(6)
    rgb_inputs = {}
    for channel, value in zip(("R", "G", "B"), color_wheel._color.getRgb()[:3]):
        channel_label = QLabel(channel)
        channel_label.setObjectName("configLabel")
        channel_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rgb_row.addWidget(channel_label)

        value_box = QSpinBox()
        value_box.setRange(0, 255)
        value_box.setValue(value)
        value_box.setFixedWidth(58)
        value_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        value_box.setStyleSheet(
            "QSpinBox { font-size: 13px; padding: 0; }"
            "QSpinBox::up-button, QSpinBox::down-button { width: 0; height: 0; border: none; }"
        )
        rgb_row.addWidget(value_box)
        rgb_inputs[channel] = value_box
    theme_layout.addLayout(rgb_row)
    stored_color = color_wheel._color.name()

    def update_from_rgb():
        nonlocal stored_color
        color = QColor(
            rgb_inputs["R"].value(),
            rgb_inputs["G"].value(),
            rgb_inputs["B"].value(),
        )
        stored_color = color.name()
        color_wheel.set_color(color)
        on_theme_color_changed(color.name())

    for value_box in rgb_inputs.values():
        value_box.valueChanged.connect(update_from_rgb)

    original_color_callback = color_wheel._on_color_changed

    def update_rgb_from_wheel(color_name):
        nonlocal stored_color
        color = QColor(color_name)
        stored_color = color.name()
        for channel, value in zip(("R", "G", "B"), color.getRgb()[:3]):
            rgb_inputs[channel].blockSignals(True)
            rgb_inputs[channel].setValue(value)
            rgb_inputs[channel].blockSignals(False)
        original_color_callback(color_name)

    color_wheel._on_color_changed = update_rgb_from_wheel

    page_layout.addWidget(theme_panel, 1)

    monitor_label = QLabel("Overlay Monitor")
    monitor_label.setObjectName("configLabel")
    monitor_combo = QComboBox()
    screens = QApplication.screens()
    for index, screen in enumerate(screens):
        size = screen.size()
        monitor_combo.addItem(
            f"Monitor {index + 1} ({size.width()}x{size.height()})",
            index,
        )
    monitor_combo.setCurrentIndex(
        min(max(int(ui_settings.get("monitor_index", 0)), 0), max(monitor_combo.count() - 1, 0))
    )
    monitor_combo.currentIndexChanged.connect(
        lambda index: on_monitor_changed(index) if on_monitor_changed else None
    )
    monitor_row = QHBoxLayout()
    monitor_row.setSpacing(8)
    monitor_row.addWidget(monitor_label)
    monitor_row.addStretch()
    monitor_row.addWidget(monitor_combo)
    settings_layout.addLayout(monitor_row)

    heading = QLabel("UI")
    heading.setObjectName("subheading")
    settings_layout.addWidget(heading)
    settings_layout.addLayout(
        build_setting_row(
            "Toggle Overlay",
            keybinds.get("ui", "Ctrl"),
            lambda value: on_keybind_changed("ui", value) if on_keybind_changed else None,
        )
    )
    settings_layout.addStretch()
    return page
