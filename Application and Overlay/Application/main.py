import os
import json
import sys
import time
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QSG_RHI_BACKEND", "d3d11")

from PyQt6.QtCore import QEvent, QPoint, QPropertyAnimation, QEasingCurve, QRect, QTimer, Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPalette, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from combat import build_combat_page, evaluate_target_state
from config import build_config_page
from recoil import build_recoil_page
from settings import load_settings, save_settings
from styling import (
    DEFAULT_THEME_COLOR,
    FONT_PATH,
    LOGO_PATH,
    VS_CODE_DARK_BACKGROUND,
    build_stylesheet,
    set_windows_title_bar_color,
)
from Overlay.Overlay import OverlayWindow, install_hotkey_toggle, virtual_key
from Overlay.VisualsOverlay import VisualsOverlayWindow


DETECTED_SETTINGS_PATH = Path(__file__).resolve().parents[2] / "User Settings" / "user_settings.json"


def _load_detected_settings(path=DETECTED_SETTINGS_PATH):
    try:
        with path.open("r", encoding="utf-8") as settings_file:
            settings = json.load(settings_file)
    except (OSError, json.JSONDecodeError):
        return {}
    return settings if isinstance(settings, dict) else {}


def _load_ai_settings_module(module_name):
    module_path = Path(__file__).resolve().parents[2] / "Ai Settings" / f"{module_name}.py"
    spec = spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load AI settings module: {module_path}")
    module = module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_visuals_module = _load_ai_settings_module("visuals")
_visual_detection_module = _load_ai_settings_module("visual_detection")
build_visuals_page = _visuals_module.build_visuals_page
VisualDetectionWorker = _visual_detection_module.VisualDetectionWorker


class NavButton(QPushButton):
    def __init__(self, label, theme_color=DEFAULT_THEME_COLOR):
        super().__init__()
        self.setObjectName("navButton")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setText(label)
        self.setFixedHeight(48)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.theme_color = theme_color

    def set_theme_color(self, theme_color):
        self.theme_color = theme_color
        self.setStyleSheet(f"QPushButton:checked {{ color: {theme_color}; }}")


class AimstarWindow(QMainWindow):
    def __init__(self, settings):
        super().__init__()
        self.setWindowTitle("Aimstar")
        self.setWindowIcon(QIcon(str(LOGO_PATH)))
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(980, 620)
        self.setObjectName("window")
        self.settings = settings
        self.theme_color = settings.get("ui", {}).get("theme_color", DEFAULT_THEME_COLOR)
        self._detected_settings = {}
        self._detected_settings_mtime = None
        self._drag_position = QPoint()
        self._mouse_move_remainder = [0.0, 0.0]
        self.build_ui()
        self.start_overlay()
        self.start_global_feature_hotkeys()
        set_windows_title_bar_color(self, VS_CODE_DARK_BACKGROUND)

    def start_overlay(self):
        self.overlay = OverlayWindow()
        self.visuals_overlay = VisualsOverlayWindow()
        screens = QApplication.screens()
        monitor_index = int(self.settings.get("ui", {}).get("monitor_index", 0))
        monitor_index = min(max(monitor_index, 0), max(len(screens) - 1, 0))
        if not screens:
            return
        screen_geometry = screens[monitor_index].geometry()
        self.overlay.set_screen_geometry(screen_geometry)
        self.visuals_overlay.set_screen_geometry(screen_geometry)
        self.overlay.set_theme_color(self.theme_color)
        for name, enabled in self.settings.get("enabled", {}).items():
            self.overlay.set_feature_state(name, enabled)
        for name, value in self.settings.get("visuals", {}).items():
            self.visuals_overlay.set_visual_setting(name, value)
        self.visuals_overlay.set_visual_setting(
            "fov", self.settings.get("softaim", {}).get("fov", 100)
        )
        self.overlay.show()
        self.visuals_overlay.show()
        detection_settings = self.settings.get("visual_detection", {})
        self.detection_worker = VisualDetectionWorker(
            capture_size=(screen_geometry.width(), screen_geometry.height()),
            confidence_threshold=detection_settings.get("confidence_threshold", 0.50),
            max_lost_frames=detection_settings.get("max_lost_frames", 3),
            max_track_age_ms=detection_settings.get("max_track_age_ms", 250),
            max_detection_age_ms=detection_settings.get("max_detection_age_ms", 150),
        )
        self.detection_worker.start()
        self.detection_render_timer = QTimer(self)
        self.detection_render_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.detection_render_timer.setInterval(8)
        self.detection_render_timer.timeout.connect(self.render_visual_detection)
        self.detection_render_timer.start()
        keybind = self.settings.get("keybinds", {}).get("ui", "Ctrl")
        self.overlay_hotkey_timer = install_hotkey_toggle(
            QApplication.instance(),
            self.overlay,
            keybind,
        )

    def build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(18, 14, 18, 18)
        outer.setSpacing(12)

        self.header_widget = self.header()
        outer.addWidget(self.header_widget)
        for widget in [self.header_widget, *self.header_widget.findChildren(QWidget)]:
            widget.installEventFilter(self)
        outer.addWidget(self.navigation())

        self.pages = QStackedWidget()
        self.combat_page = build_combat_page(
            self.settings,
            self.save_keybind,
            self.save_toggle_state,
            global_hotkeys=True,
            on_setting_changed=self.save_softaim_setting,
            on_trigger_setting_changed=self.save_trigger_setting,
        )
        self.pages.addWidget(self.combat_page)
        recoil_page = build_recoil_page(
            self.settings,
            self.save_keybind,
            self.save_toggle_state,
        )
        self.recoil_page = recoil_page
        self.pages.addWidget(recoil_page)
        combat_toggles = getattr(self.combat_page, "feature_toggles", {})
        recoil_toggles = getattr(recoil_page, "feature_toggles", {})
        combat_toggles.update(recoil_toggles)
        self.pages.addWidget(
            build_visuals_page(self.settings, self.save_visual_setting)
        )
        self.config_page = build_config_page(
            self.apply_theme_color,
            self.settings,
            self.save_keybind,
            on_monitor_changed=self.save_monitor,
            performance_snapshot_provider=self.performance_snapshot,
            on_reset_performance=self.reset_performance_statistics,
        )
        self.pages.addWidget(self.config_page)
        self._last_overlay_frame_id = -1
        self._last_overlay_stale = None
        self._target_state_cache_key: tuple[object, ...] | None = None
        self._target_state_cache: tuple[
            bool, float, float, bool, bool, float, bool, float, float
        ] = (False, 0.0, 0.0, False, False, 0.0, False, 0.0, 0.0)
        self._trigger_mouse_held = False
        self._trigger_aligned_since = 0.0
        self._next_trigger_click_at = 0.0
        outer.addWidget(self.pages, 1)

        version = QLabel("AIMSTAR v0.1.5-alpha")
        version.setObjectName("versionLabel")
        outer.addWidget(version, 0, Qt.AlignmentFlag.AlignLeft)

    def start_global_feature_hotkeys(self):
        if sys.platform != "win32":
            return

        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        get_async_key_state = user32.GetAsyncKeyState
        get_async_key_state.argtypes = [wintypes.INT]
        get_async_key_state.restype = wintypes.SHORT
        was_pressed = {}
        recoil_values_was_pressed = False

        def check_feature_hotkeys():
            nonlocal recoil_values_was_pressed
            for name in ("recoil", "rapid_fire", "softaim", "triggerbot"):
                keybind = self.settings.get("keybinds", {}).get(name)
                if not keybind:
                    continue
                key_codes = [
                    virtual_key(part.strip())
                    for part in keybind.split("+")
                ]
                key_codes = [code for code in key_codes if code is not None]
                is_pressed = bool(key_codes) and all(
                    get_async_key_state(code) & 0x8000 for code in key_codes
                )
                if is_pressed and not was_pressed.get(name, False):
                    toggle = getattr(self.combat_page, "feature_toggles", {}).get(name)
                    if toggle is not None:
                        toggle.setChecked(not toggle.isChecked())
                    else:
                        self.save_toggle_state(
                            name,
                            not bool(self.settings.get("enabled", {}).get(name, False)),
                        )
                was_pressed[name] = is_pressed

            recoil_values_pressed = bool(
                get_async_key_state(0x11) & 0x8000
                and get_async_key_state(0x48) & 0x8000
            )
            if recoil_values_pressed and not recoil_values_was_pressed:
                toggle_recoil_values = getattr(
                    self.recoil_page,
                    "toggle_recoil_values",
                    None,
                )
                if callable(toggle_recoil_values):
                    toggle_recoil_values()
            recoil_values_was_pressed = recoil_values_pressed

        self.global_feature_hotkey_timer = QTimer(self)
        self.global_feature_hotkey_timer.setInterval(25)
        self.global_feature_hotkey_timer.timeout.connect(check_feature_hotkeys)
        self.global_feature_hotkey_timer.start()

    def header(self):
        header = QFrame()
        header.setObjectName("header")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(2, 0, 4, 0)

        logo = QLabel()
        logo.setObjectName("logoMark")
        logo.setPixmap(QPixmap(str(LOGO_PATH)).scaled(24, 24, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(logo)

        self.brand = QLabel()
        self.brand.setText(f'<span style="color: {self.theme_color};">AIM</span>STAR')
        self.brand.setObjectName("brand")
        self.brand.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(self.brand)

        layout.addStretch()

        close_button = QPushButton()
        close_button.setObjectName("closeButton")
        close_button.setToolTip("Close")
        close_button.setFixedSize(14, 14)
        close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        close_button.clicked.connect(self.close)
        layout.addWidget(close_button)
        return header

    def mousePressEvent(self, event):
        if (
            event.button() == Qt.MouseButton.LeftButton
            and event.position().y() <= self.header_widget.geometry().bottom()
        ):
            self._drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton and not self._drag_position.isNull():
            self.move(event.globalPosition().toPoint() - self._drag_position)
        super().mouseMoveEvent(event)

    def eventFilter(self, watched, event):
        header_widgets = [self.header_widget, *self.header_widget.findChildren(QWidget)]
        if watched in header_widgets and watched.objectName() != "closeButton":
            if event.type() == QEvent.Type.MouseButtonPress:
                if event.button() == Qt.MouseButton.LeftButton:
                    self._drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                    return True
            elif event.type() == QEvent.Type.MouseMove:
                if event.buttons() & Qt.MouseButton.LeftButton and not self._drag_position.isNull():
                    self.move(event.globalPosition().toPoint() - self._drag_position)
                    return True
            elif event.type() == QEvent.Type.MouseButtonRelease:
                self._drag_position = QPoint()
        return super().eventFilter(watched, event)

    def navigation(self):
        navigation = QFrame()
        navigation.setObjectName("topNavigation")
        layout = QHBoxLayout(navigation)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        nav_items = ["Combat", "Recoil", "Visuals", "Config"]
        self.nav_buttons = []
        self.navigation_group = QButtonGroup(navigation)
        self.navigation_group.setExclusive(True)
        for index, label in enumerate(nav_items):
            button = NavButton(label, theme_color=self.theme_color)
            button.setChecked(index == 0)
            self.navigation_group.addButton(button, index)
            layout.addWidget(button)
            self.nav_buttons.append(button)
        self.navigation_group.idClicked.connect(self.select_page)

        self.tab_indicator = QFrame(navigation)
        self.tab_indicator.setObjectName("navIndicator")
        self.tab_indicator.setFixedHeight(2)
        self.tab_indicator.raise_()
        self.tab_indicator.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        QTimer.singleShot(0, lambda: self._update_tab_indicator(0))
        return navigation

    def _update_tab_indicator(self, index):
        if not hasattr(self, "nav_buttons") or not self.nav_buttons:
            return

        button = self.nav_buttons[index]
        button_rect = button.geometry()
        nav_rect = self.nav_buttons[0].parent().geometry()
        indicator_width = 38
        x = button_rect.x() + (button_rect.width() - indicator_width) // 2
        y = nav_rect.height() - 16

        target = QRect(x, y, indicator_width, 2)
        if not hasattr(self, "_indicator_ready"):
            self._indicator_ready = True
            self.tab_indicator.setGeometry(target)
            return

        self._indicator_animation = QPropertyAnimation(self.tab_indicator, b"geometry")
        self._indicator_animation.setDuration(220)
        self._indicator_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._indicator_animation.setStartValue(self.tab_indicator.geometry())
        self._indicator_animation.setEndValue(target)
        self._indicator_animation.start()

    def select_page(self, index):
        self.pages.setCurrentIndex(index)
        for button_index, button in enumerate(self.nav_buttons):
            button.setChecked(button_index == index)

        self.config_page.set_performance_active(index == 3)
        if hasattr(self, "tab_indicator"):
            self._update_tab_indicator(index)

    def performance_snapshot(self):
        if not hasattr(self, "detection_worker"):
            return {}
        return self.detection_worker.performance_snapshot()

    def reset_performance_statistics(self):
        if hasattr(self, "detection_worker"):
            self.detection_worker.reset_performance_statistics()

    def apply_theme_color(self, theme_color, persist=True, update_ui=True):
        self.theme_color = theme_color
        self.brand.setText(f'<span style="color: {theme_color};">AIM</span>STAR')
        if hasattr(self, "overlay"):
            self.overlay.set_theme_color(theme_color)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            palette = app.palette()
            accent_color = QColor(theme_color)
            for group in (
                QPalette.ColorGroup.Active,
                QPalette.ColorGroup.Inactive,
                QPalette.ColorGroup.Disabled,
            ):
                palette.setColor(group, QPalette.ColorRole.Highlight, accent_color)
                palette.setColor(group, QPalette.ColorRole.Link, accent_color)
            app.setPalette(palette)
        if update_ui:
            if isinstance(app, QApplication):
                app.setStyleSheet(build_stylesheet(theme_color))
        for button in self.nav_buttons:
            button.set_theme_color(theme_color)
        if hasattr(self, "tab_indicator"):
            self.tab_indicator.setStyleSheet(
                f"background: {theme_color}; border-radius: 999px;"
            )
        if hasattr(self, "recoil_page"):
            self.recoil_page.set_theme_color(theme_color)
        if persist:
            self.settings.setdefault("ui", {})["theme_color"] = theme_color
            save_settings(self.settings)

    def save_keybind(self, name, value):
        self.settings.setdefault("keybinds", {})[name] = value
        if name == "ui" and hasattr(self, "overlay"):
            if hasattr(self, "overlay_hotkey_timer") and self.overlay_hotkey_timer:
                self.overlay_hotkey_timer.stop()
            self.overlay_hotkey_timer = install_hotkey_toggle(
                QApplication.instance(),
                self.overlay,
                value,
            )

        save_settings(self.settings)

    def render_visual_detection(self):
        if not hasattr(self, "detection_worker"):
            return
        snapshot = self.detection_worker.snapshot()
        detection_age_ms = (
            max(0.0, (time.perf_counter() - snapshot.capture_timestamp) * 1000)
            if snapshot.capture_timestamp
            else float("inf")
        )
        max_age_ms = self.detection_worker.max_detection_age_ms
        detections_stale = detection_age_ms > max_age_ms
        detections = () if detections_stale else snapshot.detections
        if (
            snapshot.frame_id != self._last_overlay_frame_id
            or detections_stale != self._last_overlay_stale
        ):
            self.visuals_overlay.set_detection_state(
                detections,
                source_size=(snapshot.capture_width, snapshot.capture_height),
            )
            self._last_overlay_frame_id = snapshot.frame_id
            self._last_overlay_stale = detections_stale

        softaim_settings = self.settings.get("softaim", {})
        softaim_enabled = bool(self.settings.get("enabled", {}).get("softaim", False))
        target_bone = softaim_settings.get("target_bone", 1)
        fov_setting = softaim_settings.get("fov", 100)
        aligned_size_setting = softaim_settings.get("aligned_size", 15)
        target_state_key = (
            snapshot.frame_id,
            detections_stale,
            target_bone,
            fov_setting,
            aligned_size_setting,
            softaim_enabled,
            snapshot.capture_width,
            snapshot.capture_height,
        )
        if target_state_key != self._target_state_cache_key:
            target_visible = False
            target_x = 0.0
            target_y = 0.0
            target_aligned = False
            target_in_fov = False
            alignment_radius = 0.0
            trigger_aligned = False
            mouse_delta_x = 0.0
            mouse_delta_y = 0.0

            if detections:
                target_bone_name = (
                    "enemy_head"
                    if str(target_bone).lower() in {"1", "head"}
                    else "enemy_body"
                )
                preferred = [
                    d for d in detections if d.get("class_name") == target_bone_name
                ]
                current_track_id = getattr(self, "_target_track_id", None)
                tracked_preferred = [
                    detection
                    for detection in preferred
                    if detection.get("track_id") == current_track_id
                ]
                if tracked_preferred:
                    preferred = tracked_preferred
                elif not preferred:
                    preferred = [
                        detection
                        for detection in detections
                        if detection.get("class_name") == "enemy_body"
                    ]
                if not preferred:
                    preferred = list(detections)

                target = preferred[0]
                self._target_track_id = target.get("track_id")
                target_center_x = (
                    float(target.get("x1", 0.0)) + float(target.get("x2", 0.0))
                ) / 2.0
                target_top = float(target.get("y1", 0.0))
                target_bottom = float(target.get("y2", 0.0))
                if target.get("class_name") == "enemy_body":
                    target_center_y = target_top + (target_bottom - target_top) * 0.25
                else:
                    target_center_y = (target_top + target_bottom) / 2.0
                fov_degrees = max(1.0, min(360.0, float(fov_setting)))
                display_width, display_height = self.visuals_overlay.coordinate_size()
                target_x = target_center_x * display_width / max(
                    1, snapshot.capture_width
                )
                target_y = target_center_y * display_height / max(
                    1, snapshot.capture_height
                )
                display_delta_x = target_x - display_width / 2.0
                display_delta_y = target_y - display_height / 2.0
                display_fov_radius = min(display_width, display_height) * fov_degrees / 360.0
                alignment_radius = max(
                    1.0, min(50.0, float(aligned_size_setting))
                )
                target_state = evaluate_target_state(
                    (display_delta_x, display_delta_y),
                    display_fov_radius,
                    max(0.0, alignment_radius - 6.0),
                )
                target_in_fov = target_state["target_in_fov"]
                trigger_aligned = target_state["target_aligned"] and target_in_fov
                target_visible = (
                    softaim_enabled
                    and target_state["target_visible"]
                    and target_in_fov
                )
                target_aligned = target_visible and target_state["target_aligned"]
                mouse_delta_x = target_state["delta_x"]
                mouse_delta_y = target_state["delta_y"]

            self._target_state_cache_key = target_state_key
            self._target_state_cache = (
                target_visible,
                target_x,
                target_y,
                target_aligned,
                target_in_fov,
                alignment_radius,
                trigger_aligned,
                mouse_delta_x,
                mouse_delta_y,
            )

        (
            target_visible,
            target_x,
            target_y,
            target_aligned,
            target_in_fov,
            alignment_radius,
            trigger_aligned,
            mouse_delta_x,
            mouse_delta_y,
        ) = self._target_state_cache
        if target_visible and not target_aligned:
            self.move_mouse_toward_target(
                mouse_delta_x,
                mouse_delta_y,
                softaim_settings.get("strength", 50),
            )

        self.update_triggerbot(trigger_aligned)

        self.visuals_overlay.set_target_state(
            target_visible,
            target_x,
            target_y,
            width=80,
            height=160,
            aligned=target_aligned,
            in_fov=target_in_fov,
            alignment_radius=alignment_radius,
        )
        self.apply_recoil()

    def save_toggle_state(self, name, value):
        self.settings.setdefault("enabled", {})[name] = value
        if hasattr(self, "overlay"):
            self.overlay.set_feature_state(name, value)
        save_settings(self.settings)

    def save_softaim_setting(self, name, value):
        self.settings.setdefault("softaim", {})[name] = value
        if name == "fov" and hasattr(self, "visuals_overlay"):
            self.visuals_overlay.set_visual_setting("fov", value)
        save_settings(self.settings)

    def save_trigger_setting(self, name, value):
        self.settings.setdefault("triggerbot", {})[name] = value
        save_settings(self.settings)

    def save_visual_setting(self, name, value):
        self.settings.setdefault("visuals", {})[name] = value
        if hasattr(self, "visuals_overlay"):
            if name == "outline_enabled":
                self.visuals_overlay.set_outline_enabled(value)
            elif name == "outline_color":
                self.visuals_overlay.set_outline_color(value)
            else:
                self.visuals_overlay.set_visual_setting(name, value)
        save_settings(self.settings)

    def save_monitor(self, monitor_index):
        self.settings.setdefault("ui", {})["monitor_index"] = monitor_index
        save_settings(self.settings)

    def move_mouse_toward_target(self, delta_x, delta_y, strength):
        if sys.platform != "win32":
            return

        strength = max(1.0, min(100.0, float(strength)))
        if strength >= 100.0:
            self._mouse_move_remainder = [0.0, 0.0]
            move_x = round(delta_x)
            move_y = round(delta_y)
        else:
            move_fraction = strength / 100.0
            self._mouse_move_remainder[0] += delta_x * move_fraction
            self._mouse_move_remainder[1] += delta_y * move_fraction
            move_x = int(self._mouse_move_remainder[0])
            move_y = int(self._mouse_move_remainder[1])
            self._mouse_move_remainder[0] -= move_x
            self._mouse_move_remainder[1] -= move_y
        if move_x == 0 and move_y == 0:
            return

        import ctypes

        ctypes.windll.user32.mouse_event(0x0001, move_x, move_y, 0, 0)

    def apply_recoil(self):
        if sys.platform != "win32":
            return

        if not self.settings.get("enabled", {}).get("recoil", False):
            self._recoil_move_remainder = [0.0, 0.0]
            return

        import ctypes

        if not hasattr(self, "_recoil_move_remainder"):
            self._recoil_move_remainder = [0.0, 0.0]
        if not (ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000):
            self._recoil_move_remainder = [0.0, 0.0]
            return

        profile = self.recoil_page.get_recoil_profile()
        scope = profile.get("scope", "1x")
        recoil_field_suffix = {
            "1x": "1x",
            "2.5x": "2_5x",
            "3.5x": "3_5x",
        }.get(scope, "1x")
        horizontal_multiplier = float(
            profile.get(f"horizontal_sens_{recoil_field_suffix}", 0.0)
        )
        vertical_multiplier = float(
            profile.get(f"vertical_sens_{recoil_field_suffix}", 0.0)
        )
        vertical_multiplier = abs(vertical_multiplier)
        try:
            settings_mtime = DETECTED_SETTINGS_PATH.stat().st_mtime_ns
        except OSError:
            settings_mtime = None
        if settings_mtime != self._detected_settings_mtime:
            self._detected_settings = _load_detected_settings()
            self._detected_settings_mtime = settings_mtime
        detected_settings = self._detected_settings
        global_enabled = int(float(detected_settings.get("Global Enabled", 0))) == 1
        if global_enabled:
            scope_key = {
                "1x": "1x",
                "2.5x": "2.5x",
                "3.5x": "3.5x",
            }.get(scope, "1x")
            legacy_scope_key = "2x" if scope_key == "2.5x" else scope_key
            sensitivity = detected_settings.get(
                scope_key,
                detected_settings.get(legacy_scope_key, detected_settings.get("1x", 50)),
            )
        else:
            sensitivity = detected_settings.get("Global Sensitivity", 50)
        sensitivity = max(float(sensitivity), 1.0)
        sensitivity_scale = sensitivity / 100.0
        horizontal_multiplier *= sensitivity_scale
        vertical_multiplier *= sensitivity_scale
        self._recoil_move_remainder[0] += horizontal_multiplier
        self._recoil_move_remainder[1] += vertical_multiplier
        move_x = int(self._recoil_move_remainder[0])
        move_y = int(self._recoil_move_remainder[1])
        self._recoil_move_remainder[0] -= move_x
        self._recoil_move_remainder[1] -= move_y
        if move_x or move_y:
            ctypes.windll.user32.mouse_event(0x0001, move_x, move_y, 0, 0)

    def update_triggerbot(self, target_aligned):
        trigger_enabled = bool(self.settings.get("enabled", {}).get("triggerbot", False))
        rapid_fire_enabled = bool(self.settings.get("enabled", {}).get("rapid_fire", False))
        should_fire = trigger_enabled and target_aligned
        if not should_fire:
            self._trigger_aligned_since = 0.0
            self._next_trigger_click_at = 0.0
            self.release_trigger_mouse()
            return

        import ctypes

        now = time.perf_counter()
        if self._trigger_aligned_since == 0.0:
            self._trigger_aligned_since = now
        if rapid_fire_enabled:
            self.release_trigger_mouse()
            delay_ms = max(1, int(self.settings.get("triggerbot", {}).get("delay", 1)))
            if now - self._trigger_aligned_since < delay_ms / 1000.0:
                return
            if now >= self._next_trigger_click_at:
                ctypes.windll.user32.mouse_event(0x0002, 0, 0, 0, 0)
                ctypes.windll.user32.mouse_event(0x0004, 0, 0, 0, 0)
                self._next_trigger_click_at = now + delay_ms / 1000.0
            return

        delay_ms = max(1, int(self.settings.get("triggerbot", {}).get("delay", 1)))
        if now - self._trigger_aligned_since < delay_ms / 1000.0:
            return
        if not self._trigger_mouse_held:
            ctypes.windll.user32.mouse_event(0x0002, 0, 0, 0, 0)
            self._trigger_mouse_held = True

    def release_trigger_mouse(self):
        if not self._trigger_mouse_held:
            return
        if sys.platform == "win32":
            import ctypes

            ctypes.windll.user32.mouse_event(0x0004, 0, 0, 0, 0)
        self._trigger_mouse_held = False


    def closeEvent(self, event):
        self.release_trigger_mouse()
        if hasattr(self, "detection_render_timer"):
            self.detection_render_timer.stop()
        stop_settings_detector = getattr(
            self.recoil_page, "_stop_settings_detector", None
        )
        if callable(stop_settings_detector):
            stop_settings_detector()
        if hasattr(self, "detection_worker"):
            self.detection_worker.stop()
        if hasattr(self, "overlay"):
            self.overlay.close()
        if hasattr(self, "visuals_overlay"):
            self.visuals_overlay.close()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    font_id = QFontDatabase.addApplicationFont(str(FONT_PATH))
    if font_id == -1:
        raise RuntimeError(f"Unable to load Nunito font: {FONT_PATH}")
    font = QFont("Nunito", 10)
    font.setWeight(QFont.Weight.Medium)
    app.setFont(font)
    settings = load_settings()
    palette = app.palette()
    palette.setColor(QPalette.ColorRole.Highlight, QColor(settings["ui"]["theme_color"]))
    palette.setColor(QPalette.ColorRole.Link, QColor(settings["ui"]["theme_color"]))
    app.setPalette(palette)
    app.setStyleSheet(build_stylesheet(settings["ui"]["theme_color"]))
    window = AimstarWindow(settings)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
