import math
import sys
import time

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSlider,
    QSpinBox,
    QStyle,
    QStyleOptionSlider,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from config import HotkeyButton


_COMBAT_SETTING_BOX_HEIGHT = 42


class _TogglePanel(QFrame):
    toggle: QCheckBox


class _CombatPage(QWidget):
    feature_toggles: dict[str, QCheckBox]


class _ModifierHotkey(QObject):
    _keys = {
        "Ctrl": Qt.Key.Key_Control,
        "Shift": Qt.Key.Key_Shift,
        "Caps Lock": Qt.Key.Key_CapsLock,
    }

    def __init__(self, keybind, on_activated, parent):
        super().__init__(parent)
        self._keybind = keybind
        self._on_activated = on_activated
        application = QApplication.instance()
        if application is not None:
            application.installEventFilter(self)

    def set_keybind(self, keybind):
        self._keybind = keybind

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.KeyRelease:
            key = self._keys.get(self._keybind)
            if key is not None and event.key() == key:
                self._on_activated()
                return True
        return super().eventFilter(watched, event)


class _ClickableSlider(QSlider):
    def _set_value_from_position(self, position):
        width = int(self.width())
        if width <= 0:
            return
        value = QStyle.sliderValueFromPosition(
            self.minimum(),
            self.maximum(),
            max(0, min(int(position.x()), int(self.width()))),
            width,
        )
        self.setValue(value)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            option = QStyleOptionSlider()
            option.initFrom(self)
            option.orientation = self.orientation()
            option.minimum = self.minimum()
            option.maximum = self.maximum()
            option.sliderPosition = self.sliderPosition()
            style = self.style()
            if style is None:
                super().mousePressEvent(event)
                return
            handle = style.subControlRect(
                QStyle.ComplexControl.CC_Slider,
                option,
                QStyle.SubControl.SC_SliderHandle,
                self,
            )
            if not handle.contains(event.position().toPoint()):
                self._set_value_from_position(event.position())
                self.setSliderDown(True)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown() and event.buttons() & Qt.MouseButton.LeftButton:
            self._set_value_from_position(event.position())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.isSliderDown():
            self.setSliderDown(False)
            event.accept()
            return
        super().mouseReleaseEvent(event)


def _make_setting_row(
    label_text,
    value_text,
    value_is_accent=False,
    slider_range=None,
    choices=None,
    on_changed=None,
):
    setting_box = QFrame()
    setting_box.setObjectName("combatSettingRow")
    row = QVBoxLayout(setting_box)
    row.setContentsMargins(0, 10, 0, 10)
    row.setSpacing(7)

    value_row = QHBoxLayout()
    value_row.setContentsMargins(0, 0, 0, 0)
    value_row.setSpacing(12)

    label = QLabel(label_text)
    label.setObjectName("settingsLabel")
    value_row.addWidget(label)
    value_row.addStretch()

    numeric_value = None
    if slider_range is not None:
        minimum, maximum = slider_range

    if choices is not None:
        value = QComboBox()
        value.setObjectName("combatInput")
        value.addItems(choices)
        value.setCurrentText(value_text)
        value.setFixedWidth(86)
        value_row.addWidget(value)
        if on_changed:
            value.currentTextChanged.connect(on_changed)
    elif slider_range is not None:
        value = QSpinBox()
        numeric_value = value
        value.setObjectName("combatInput")
        value.setRange(minimum, maximum)
        value.setSingleStep(1)
        numeric_text = value_text.rstrip("%ms")
        value.setValue(int(numeric_text))
        if value_text.endswith("%"):
            value.setSuffix("%")
        elif value_text.endswith("ms"):
            value.setSuffix("ms")
        value.setFixedWidth(76)
        value_row.addWidget(value)
    else:
        value = QLabel(value_text)
        value.setObjectName("settingsValueAccent" if value_is_accent else "settingsValue")
        value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        value.setMinimumWidth(76)
        value.setStyleSheet("background: transparent; border: none; padding: 3px 8px;")
        value_row.addWidget(value)

    row.addLayout(value_row)

    if slider_range is not None and numeric_value is not None:
        slider = _ClickableSlider(Qt.Orientation.Horizontal)
        slider.setObjectName("combatSlider")
        slider.setRange(minimum, maximum)
        slider.setSingleStep(1)
        slider.setPageStep(1)
        slider.setValue(int(value_text.rstrip("%ms")))
        slider.setMinimumWidth(120)
        row.addWidget(slider)

        def update_slider(current):
            numeric_value.blockSignals(True)
            numeric_value.setValue(current)
            numeric_value.blockSignals(False)
            if on_changed:
                on_changed(current)

        slider.valueChanged.connect(update_slider)
        numeric_value.valueChanged.connect(slider.setValue)

    return setting_box


def _build_toggle_panel(
    title,
    enabled_text,
    settings_rows: list[
        tuple[str, str, bool, tuple[int, int] | None, list[str] | None]
    ] | None = None,
    keybind=None,
    enabled=False,
    on_keybind_changed=None,
    on_enabled_changed=None,
    global_hotkeys=False,
    on_setting_changed=None,
):
    panel = _TogglePanel()
    panel.setObjectName("combatPanel")
    panel.setMinimumWidth(390)
    panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(0)

    title_label = QLabel(title)
    title_label.setObjectName("combatSettingTitle")
    title_label.setFixedHeight(30)
    title_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    layout.addWidget(title_label)

    toggle_box = QFrame()
    toggle_box.setObjectName("combatSettingRow")
    toggle_box.setFixedHeight(_COMBAT_SETTING_BOX_HEIGHT)
    toggle_row = QHBoxLayout(toggle_box)
    toggle_row.setContentsMargins(0, 8, 0, 8)
    toggle_row.setSpacing(8)
    toggle_row.setDirection(QHBoxLayout.Direction.LeftToRight)

    switch_label = QLabel(enabled_text)
    switch_label.setObjectName("settingsLabel")
    switch_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    toggle_row.addWidget(switch_label, 0, Qt.AlignmentFlag.AlignLeft)

    toggle_row.addStretch()

    toggle = QCheckBox()
    toggle.setObjectName("combatToggle")
    toggle.setChecked(enabled)
    toggle.setStyleSheet("QCheckBox { margin-right: 0px; padding: 3px; }")
    toggle_row.addWidget(toggle, 0, Qt.AlignmentFlag.AlignRight)

    if on_enabled_changed:
        toggle.toggled.connect(on_enabled_changed)

    shortcut = None
    modifier_hotkey = None
    if keybind is not None:
        def update_keybind(value):
            if on_keybind_changed:
                on_keybind_changed(value)
            if shortcut is not None:
                shortcut.setKey(QKeySequence(value))
            if modifier_hotkey is not None:
                modifier_hotkey.set_keybind(value)

        key_button = HotkeyButton(keybind, update_keybind)
        key_button.setFixedWidth(56)
        toggle_row.insertWidget(toggle_row.count() - 1, key_button, 0, Qt.AlignmentFlag.AlignRight)
        if not global_hotkeys:
            shortcut = QShortcut(QKeySequence(keybind), panel)
            shortcut.activated.connect(lambda: toggle.setChecked(not toggle.isChecked()))
            modifier_hotkey = _ModifierHotkey(
                keybind,
                lambda: toggle.setChecked(not toggle.isChecked()),
                panel,
            )

    panel.toggle = toggle

    layout.addWidget(toggle_box)

    setting_names = {
        "FOV": "fov",
        "Strength": "strength",
        "Aligmented size": "aligned_size",
        "Smoothing": "smoothing",
        "Target Bone": "target_bone",
        "Trigger Delay": "delay",
    }
    for label, value, is_accent, slider_range, choices in settings_rows or []:
        setting_name = setting_names.get(label)
        changed = (
            lambda current, name=setting_name: on_setting_changed(name, current)
            if on_setting_changed and name else None
        )
        layout.addWidget(
            _make_setting_row(label, value, is_accent, slider_range, choices, changed)
        )

    return panel


def build_combat_page(
    settings=None,
    on_keybind_changed=None,
    on_enabled_changed=None,
    global_hotkeys=False,
    on_setting_changed=None,
    on_trigger_setting_changed=None,
):
    settings = settings or {}
    keybinds = settings.get("keybinds", {})
    enabled = settings.get("enabled", {})
    softaim_settings = settings.get("softaim", {})
    triggerbot_settings = settings.get("triggerbot", {})
    target_bone = "Head" if int(softaim_settings.get("target_bone", 1)) == 1 else "Body"

    page = _CombatPage()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(27, 12, 27, 27)
    layout.setSpacing(21)

    content = QHBoxLayout()
    content.setSpacing(21)

    left_panel = _build_toggle_panel(
        "Softaim Settings",
        "Toggle Softaim",
        [
            ("FOV", str(softaim_settings.get("fov", 100)), False, (5, 360), None),
            ("Strength", f"{softaim_settings.get('strength', 50)}%", False, (1, 100), None),
            (
                "Aligmented size",
                str(softaim_settings.get("aligned_size", 15)),
                False,
                (1, 50),
                None,
            ),
            ("Smoothing", f"{softaim_settings.get('smoothing', 50)}%", False, (1, 100), None),
            (
                "Target Bone",
                target_bone,
                False,
                None,
                ["Head", "Body"],
            ),
        ],
        keybind=keybinds.get("softaim", "F3"),
        enabled=bool(enabled.get("softaim", False)),
        on_keybind_changed=lambda value: on_keybind_changed("softaim", value)
        if on_keybind_changed else None,
        on_enabled_changed=lambda value: on_enabled_changed("softaim", value)
        if on_enabled_changed else None,
        global_hotkeys=global_hotkeys,
        on_setting_changed=on_setting_changed,
    )

    right_panel = _build_toggle_panel(
        "Triggerbot Settings",
        "Toggle Triggerbot",
        [
            (
                "Trigger Delay",
                f"{triggerbot_settings.get('delay', 1)}ms",
                False,
                (1, 100),
                None,
            ),
        ],
        keybind=keybinds.get("triggerbot", "F2"),
        enabled=bool(enabled.get("triggerbot", False)),
        on_keybind_changed=lambda value: on_keybind_changed("triggerbot", value)
        if on_keybind_changed else None,
        on_enabled_changed=lambda value: on_enabled_changed("triggerbot", value)
        if on_enabled_changed else None,
        global_hotkeys=global_hotkeys,
        on_setting_changed=(
            lambda name, value: on_trigger_setting_changed(name, value)
            if on_trigger_setting_changed
            else None
        ),
    )

    content.addStretch()
    content.addWidget(left_panel, 1)
    content.addWidget(right_panel, 1)
    content.addStretch()
    content.setAlignment(Qt.AlignmentFlag.AlignTop)
    layout.addLayout(content, 1)
    page.feature_toggles = {
        "softaim": left_panel.toggle,
        "triggerbot": right_panel.toggle,
    }
    return page


def set_assist_mouse_held(held, owner, mouse_button_down=None, mouse_button_up=None):
    held = bool(held)
    current = getattr(owner, "_assist_mouse_held", False)
    if held == current:
        return
    owner._assist_mouse_held = held
    if mouse_button_down is None or mouse_button_up is None:
        return
    if held:
        mouse_button_down()
    else:
        mouse_button_up()


def _target_delta_inside_fov(target_delta, fov_radius):
    delta_x, delta_y = target_delta
    distance = math.hypot(delta_x, delta_y)
    return delta_x, delta_y, distance, distance <= fov_radius


def evaluate_target_state(target_delta, fov_radius, alignment_radius):
    delta_x, delta_y = target_delta
    distance = math.hypot(delta_x, delta_y)
    fov_radius = max(float(fov_radius), 0.0)
    alignment_radius = max(float(alignment_radius), 0.0)
    target_in_fov = distance <= fov_radius
    target_aligned = distance <= alignment_radius
    return {
        "delta_x": delta_x,
        "delta_y": delta_y,
        "distance": distance,
        "target_in_fov": target_in_fov,
        "target_aligned": target_aligned,
        "target_visible": True,
    }


def update_alignment_fire(
    *,
    assist_enabled,
    assist_target_delta,
    assist_target_expires_at,
    alignment_radius,
    assist_speed,
    set_assist_mouse_held_callback,
    fov_radius=None,
    move_cursor_callback=None,
):
    if not assist_enabled or assist_target_delta is None:
        set_assist_mouse_held_callback(False)
        return

    if time.perf_counter() >= assist_target_expires_at:
        set_assist_mouse_held_callback(False)
        return

    if fov_radius is None:
        fov_radius = alignment_radius

    target_state = evaluate_target_state(
        assist_target_delta,
        fov_radius,
        alignment_radius,
    )
    if (
        target_state["target_in_fov"]
        and not target_state["target_aligned"]
        and move_cursor_callback is not None
    ):
        move_scale = (assist_speed / 100.0) * 0.08
        move_cursor_callback(
            target_state["delta_x"] * move_scale,
            target_state["delta_y"] * move_scale,
        )

    set_assist_mouse_held_callback(target_state["target_aligned"])


def move_mouse_toward_target(delta_x, delta_y, strength, remainder=None):
    if sys.platform != "win32":
        return remainder or [0.0, 0.0]

    remainder = list(remainder or [0.0, 0.0])
    strength = max(1.0, min(100.0, float(strength)))
    if strength >= 100.0:
        remainder = [0.0, 0.0]
        move_x = round(delta_x)
        move_y = round(delta_y)
    else:
        move_fraction = strength / 100.0
        remainder[0] += delta_x * move_fraction
        remainder[1] += delta_y * move_fraction
        move_x = int(remainder[0])
        move_y = int(remainder[1])
        remainder[0] -= move_x
        remainder[1] -= move_y
    if move_x == 0 and move_y == 0:
        return remainder

    import ctypes

    ctypes.windll.user32.mouse_event(0x0001, move_x, move_y, 0, 0)
    return remainder


def update_softaim_target(
    detections: list[dict] | tuple[dict, ...] | None,
    capture_size: tuple[int, int],
    display_size: tuple[float, float],
    settings: dict,
    current_track_id=None,
    move_cursor_callback=None,
):
    display_width, display_height = display_size
    target_state = {
        "visible": False,
        "x": 0.0,
        "y": 0.0,
        "aligned": False,
        "in_fov": False,
        "alignment_radius": 0.0,
        "track_id": current_track_id,
    }
    detections = tuple(detections or ())
    if not detections:
        return target_state

    softaim_settings = settings.get("softaim", {})
    target_bone = softaim_settings.get("target_bone", 1)
    target_bone_name = (
        "enemy_head"
        if str(target_bone).lower() in {"1", "head"}
        else "enemy_body"
    )
    preferred = [
        detection
        for detection in detections
        if detection.get("class_name") == target_bone_name
    ]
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
    target_state["track_id"] = target.get("track_id")
    target_center_x = (float(target.get("x1", 0.0)) + float(target.get("x2", 0.0))) / 2.0
    target_top = float(target.get("y1", 0.0))
    target_bottom = float(target.get("y2", 0.0))
    if target.get("class_name") == "enemy_body":
        target_center_y = target_top + (target_bottom - target_top) * 0.25
    else:
        target_center_y = (target_top + target_bottom) / 2.0

    capture_width, capture_height = capture_size
    target_state["x"] = target_center_x * display_width / max(1.0, float(capture_width))
    target_state["y"] = target_center_y * display_height / max(1.0, float(capture_height))
    display_delta = (
        target_state["x"] - display_width / 2.0,
        target_state["y"] - display_height / 2.0,
    )
    fov_degrees = max(1.0, min(360.0, float(softaim_settings.get("fov", 100))))
    display_fov_radius = min(display_width, display_height) * fov_degrees / 360.0
    alignment_radius = max(
        1.0,
        min(50.0, float(softaim_settings.get("aligned_size", 15))),
    )
    state = evaluate_target_state(
        display_delta,
        display_fov_radius,
        max(0.0, alignment_radius - 6.0),
    )
    softaim_enabled = bool(settings.get("enabled", {}).get("softaim", False))
    target_state["visible"] = softaim_enabled and state["target_visible"] and state["target_in_fov"]
    target_state["in_fov"] = state["target_in_fov"]
    target_state["alignment_radius"] = alignment_radius
    target_state["aligned"] = target_state["visible"] and state["target_aligned"]
    if target_state["visible"] and not target_state["aligned"] and move_cursor_callback:
        move_cursor_callback(
            state["delta_x"],
            state["delta_y"],
            softaim_settings.get("strength", 50),
        )
    return target_state
