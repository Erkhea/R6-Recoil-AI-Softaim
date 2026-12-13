import json
import sys
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import QProcess, QPropertyAnimation, QEasingCurve, QTimer, QRect, QSize, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter
from PyQt6.QtWidgets import (
    QCheckBox,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QDoubleSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from config import HotkeyButton


class _SideSelector(QFrame):
    def __init__(self):
        super().__init__()
        self.indicator = None
        self.buttons = []

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.indicator is not None and self.buttons:
            button = self.buttons[0]
            indicator_width = 38
            self.indicator.setGeometry(
                button.x() + (button.width() - indicator_width) // 2,
                self.height() - 16,
                indicator_width,
                2,
            )
            self.indicator.raise_()


class RecoilPage(QWidget):
    def __init__(self, gun_data, theme_color):
        super().__init__()
        self.gun_data = gun_data
        self.operator_weapon_profiles = {}
        self.selected_attachments = {}
        self.theme_color = theme_color
        self.selected_weapon = None
        self._refresh_gun_icons: Callable[[], None] | None = None
        self._refresh_attachment_icons: Callable[[], None] | None = None

    def get_recoil_profile(self):
        base_profile = self.gun_data.get(self.selected_weapon, {})
        operator_profile = self.operator_weapon_profiles.get(self.selected_weapon, {})
        profile = dict(base_profile)
        profile.update(operator_profile)
        attachment_key = "|".join(
            self.selected_attachments.get(category, "")
            for category in ("scope", "barrel", "grip")
        )
        for source in (base_profile, operator_profile):
            attachment_profiles = source.get("recoil_profiles", {})
            if isinstance(attachment_profiles, dict):
                profile.update(attachment_profiles.get(attachment_key, {}))
        return profile

    def set_recoil_value(self, axis, value):
        if self.selected_weapon is None:
            return
        operator_profile = self.operator_weapon_profiles.setdefault(
            self.selected_weapon,
            {},
        )
        attachment_key = "|".join(
            self.selected_attachments.get(category, "")
            for category in ("scope", "barrel", "grip")
        )
        recoil_profiles = operator_profile.setdefault("recoil_profiles", {})
        combination = recoil_profiles.setdefault(
            attachment_key,
            {
                "horizontal_sens_1x": self.gun_data.get(self.selected_weapon, {}).get(
                    "horizontal_sens_1x", 0
                ),
                "vertical_sens_1x": self.gun_data.get(self.selected_weapon, {}).get(
                    "vertical_sens_1x", 0
                ),
            },
        )
        suffix = "2_5x" if self.selected_attachments.get("scope") == "2.5x" else "1x"
        combination[f"{axis}_sens_{suffix}"] = float(value)

    def set_theme_color(self, theme_color):
        self.theme_color = theme_color
        if self._refresh_gun_icons is not None:
            self._refresh_gun_icons()
        if self._refresh_attachment_icons is not None:
            self._refresh_attachment_icons()


def _build_toggle_box(label_text, enabled, keybind=None, on_keybind_changed=None, on_enabled_changed=None):
    box = QFrame()
    box.setObjectName("recoilControlCard")
    box.setMinimumHeight(70)
    box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    row = QHBoxLayout(box)
    row.setContentsMargins(16, 12, 16, 12)
    row.setSpacing(10)

    label = QLabel(label_text)
    label.setObjectName("settingsLabel")
    row.addWidget(label)
    row.addStretch()

    if keybind is not None:
        key_button = HotkeyButton(
            keybind,
            on_changed=lambda value: on_keybind_changed(value)
            if on_keybind_changed else None,
        )
        key_button.setFixedWidth(56)
        row.addWidget(key_button)

    toggle = QCheckBox()
    toggle.setObjectName("combatToggle")
    toggle.setChecked(bool(enabled))
    toggle.setStyleSheet("QCheckBox { margin-right: 0px; padding: 3px; }")
    if on_enabled_changed:
        toggle.toggled.connect(on_enabled_changed)
    row.addWidget(toggle)
    return box, toggle


ATTACKERS = (
    "Striker", "Sledge", "Thatcher", "Ash", "Thermite", "Twitch", "Montagne",
    "Glaz", "Fuze", "Blitz", "IQ", "Buck", "Blackbeard", "Capitao", "Hibana",
    "Jackal", "Ying", "Zofia", "Dokkaebi", "Lion", "Finka", "Maverick", "Nomad",
    "Gridlock", "Nokk", "Amaru", "Kali", "Iana", "Ace", "Zero", "Flores", "Osa",
    "Sens", "Grim", "Brava", "Ram", "Deimos", "Rauora", "Solid Snake",
)
DEFENDERS = (
    "Sentry", "Smoke", "Mute", "Castle", "Pulse", "Doc", "Rook", "Kapkan",
    "Tachanka", "Jager", "Bandit", "Frost", "Valkyrie", "Caveira", "Echo", "Mira",
    "Lesion", "Ela", "Vigil", "Maestro", "Alibi", "Clash", "Kaid", "Mozzie",
    "Warden", "Goyo", "Wamai", "Oryx", "Melusi", "Aruni", "Thunderbird", "Thorn",
    "Azami", "Solis", "Fenrir", "Tubarao", "Skopos", "Denari",
)


def _operator_icon_name(operator_name):
    return {
        "Capitao": "capitao",
        "Nokk": "nokk",
        "Solid Snake": "solid_snake",
        "Jager": "jager",
        "Tubarao": "tubarao",
        "Skopos": "skopos",
    }.get(operator_name, operator_name.lower())


def _load_recoil_data():
    data_path = Path(__file__).resolve().parents[2] / "Recoil Settings" / "operators.json"
    try:
        with data_path.open("r", encoding="utf-8") as data_file:
            data = json.load(data_file)
    except (OSError, json.JSONDecodeError):
        return {}
    return data


def _save_recoil_data(data):
    data_path = Path(__file__).resolve().parents[2] / "Recoil Settings" / "operators.json"
    try:
        with data_path.open("w", encoding="utf-8") as data_file:
            json.dump(data, data_file, indent=2, ensure_ascii=False)
            data_file.write("\n")
    except OSError:
        return


def _operator_data(operator_data, operator_name):
    if operator_name in operator_data:
        return operator_data[operator_name]
    aliases = {
        "Capitao": "Capitão",
        "Nokk": "NØKK",
        "Jager": "Jäger",
        "Tubarao": "Tubarão",
        "Skopos": "Skopós",
    }
    return operator_data.get(aliases.get(operator_name, operator_name), {})


def _normalize_gun_name(name):
    return "".join(character for character in name.lower() if character.isalnum())


def _load_gun_icons():
    icon_directory = Path(__file__).resolve().parents[2] / "Images" / "Gun Icons"
    icons = {}
    try:
        icon_files = icon_directory.glob("*.png")
    except OSError:
        return icons
    for icon_file in icon_files:
        icons[_normalize_gun_name(icon_file.stem)] = icon_file
    return icons


def _load_attachment_icons():
    attachment_directory = Path(__file__).resolve().parents[2] / "Images" / "Gun Attachments"
    return {
        category: {
            attachment_file.stem: attachment_file
            for attachment_file in (attachment_directory / category).glob("*.png")
        }
        for category in ("Barrel", "Scopes", "Grips")
    }


def _gun_icon_path(gun_name, gun_icons):
    normalized_name = _normalize_gun_name(gun_name)
    return gun_icons.get(normalized_name)


def _populate_operator_grid(grid, side, buttons, button_group, on_selected):
    while grid.count():
        item = grid.takeAt(0)
        if item.widget() is not None:
            item.widget().deleteLater()
    buttons.clear()
    for button in button_group.buttons():
        button_group.removeButton(button)

    operators = ATTACKERS if side == "attackers" else DEFENDERS
    icon_directory = Path(__file__).resolve().parents[2] / "Images" / "Operator Icons" / (
        "Attackers" if side == "attackers" else "Defenders"
    )
    for index, operator_name in enumerate(operators):
        button = QToolButton()
        button.setObjectName("operatorButton")
        button.setToolTip(operator_name)
        button.setCheckable(True)
        icon_source = QIcon(str(icon_directory / f"{_operator_icon_name(operator_name)}.svg"))
        button.setIcon(QIcon())
        button.setFixedSize(52, 52)
        icon_visual = QLabel(button)
        icon_visual.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        icon_visual.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_visual.setPixmap(icon_source.pixmap(QSize(52, 52)))
        icon_visual.setGeometry(0, 0, 52, 52)
        icon_visual.show()
        button.setProperty("operatorIconSource", icon_source)
        button.setProperty("operatorIconVisual", icon_visual)
        button_group.addButton(button)
        button.clicked.connect(
            lambda checked=False, name=operator_name, selected_button=button: on_selected(
                name, side, selected_button
            )
        )
        grid.addWidget(button, index // 10, index % 10)
        buttons.append(button)


def build_recoil_page(settings=None, on_keybind_changed=None, on_enabled_changed=None):
    settings = settings or {}
    theme_color = settings.get("ui", {}).get("theme_color", "#ff4dc4")
    keybinds = settings.get("keybinds", {})
    enabled = settings.get("enabled", {})
    recoil_data = _load_recoil_data()
    operator_data = recoil_data.get("operators", {})
    gun_data = recoil_data.get("guns", {})
    gun_icons = _load_gun_icons()
    attachment_icons = _load_attachment_icons()

    settings_detector = QProcess()
    settings_detector.setProgram(sys.executable)
    settings_detector.setArguments([
        str(
            Path(__file__).resolve().parents[2]
            / "User Settings"
            / "settings_detection.py"
        ),
        "--watch",
    ])

    settings_timer = QTimer()
    settings_timer.setSingleShot(True)
    settings_timer.setInterval(5000)

    def start_settings_detector():
        if settings_detector.state() == QProcess.ProcessState.NotRunning:
            settings_detector.start()

    def schedule_settings_restart(*_args):
        if (
            not settings_detector.property("shutdownRequested")
            and not settings_timer.isActive()
        ):
            settings_timer.start()

    def report_settings_detector_error(error):
        if settings_detector.property("shutdownRequested"):
            return
        print(f"[WARN] R6 settings monitor process error: {error}", flush=True)
        schedule_settings_restart()

    settings_detector.finished.connect(schedule_settings_restart)
    settings_detector.errorOccurred.connect(report_settings_detector_error)
    settings_timer.timeout.connect(start_settings_detector)

    def stop_settings_detector():
        settings_timer.stop()
        settings_detector.setProperty("shutdownRequested", True)
        if settings_detector.state() != QProcess.ProcessState.NotRunning:
            settings_detector.kill()
            settings_detector.waitForFinished()

    page = RecoilPage(gun_data, theme_color)
    settings_detector.setParent(page)
    settings_timer.setParent(page)
    setattr(page, "_stop_settings_detector", stop_settings_detector)
    start_settings_detector()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(28, 8, 28, 24)
    layout.setSpacing(14)

    content = QHBoxLayout()
    content.setSpacing(14)

    recoil_box, recoil_toggle = _build_toggle_box(
        "Toggle Recoil",
        enabled.get("recoil", False),
        keybinds.get("recoil", "F1"),
        on_keybind_changed,
        lambda value: on_enabled_changed("recoil", value)
        if on_enabled_changed else None,
    )

    auto_detect_box, auto_detect_toggle = _build_toggle_box(
        "Auto Detect",
        enabled.get("auto_detect", False),
        on_enabled_changed=lambda value: on_enabled_changed("auto_detect", value)
        if on_enabled_changed else None,
    )

    rapid_fire_box, rapid_fire_toggle = _build_toggle_box(
        "Rapid Fire",
        enabled.get("rapid_fire", False),
        keybinds.get("rapid_fire", "F4"),
        on_keybind_changed,
        lambda value: on_enabled_changed("rapid_fire", value)
        if on_enabled_changed else None,
    )

    content.addWidget(recoil_box)
    content.addWidget(auto_detect_box)
    content.addWidget(rapid_fire_box)
    layout.addLayout(content)

    side_selector = _SideSelector()
    side_selector.setObjectName("recoilSideSelector")
    side_layout = QHBoxLayout(side_selector)
    side_layout.setContentsMargins(4, 4, 4, 4)
    side_layout.setSpacing(2)

    side_buttons = []
    for label in ("Attackers", "Defenders"):
        button = QPushButton(label)
        button.setObjectName("recoilSideButton")
        button.setCheckable(True)
        button.setChecked(label == "Attackers")
        button.setFixedHeight(36)
        side_layout.addWidget(button)
        side_buttons.append(button)

    side_selector.buttons = side_buttons

    operator_scroll = QScrollArea()
    operator_scroll.setObjectName("operatorScroll")
    operator_scroll.setWidgetResizable(True)
    operator_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    operator_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    operator_scroll.setFrameShape(QFrame.Shape.NoFrame)
    operator_viewport = operator_scroll.viewport()
    if operator_viewport is not None:
        operator_viewport.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        operator_viewport.setStyleSheet("background: transparent;")
    operator_grid_widget = QWidget()
    operator_grid_widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    operator_grid = QGridLayout(operator_grid_widget)
    operator_grid.setContentsMargins(0, 2, 0, 2)
    operator_grid.setHorizontalSpacing(0)
    operator_grid.setVerticalSpacing(0)
    operator_grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    operator_buttons = []
    operator_button_group = QButtonGroup(operator_grid_widget)
    operator_button_group.setExclusive(True)
    operator_scroll.setWidget(operator_grid_widget)

    operator_panel = QFrame()
    operator_panel.setObjectName("recoilOperatorPanel")
    operator_panel_layout = QVBoxLayout(operator_panel)
    operator_panel_layout.setContentsMargins(16, 16, 16, 16)
    operator_panel_layout.setSpacing(12)
    operator_panel_layout.addWidget(side_selector)
    operator_panel_layout.addWidget(operator_scroll, 1)

    details_box = QFrame()
    details_box.setObjectName("operatorDetails")
    details_box.setFixedWidth(330)
    details_layout = QVBoxLayout(details_box)
    details_layout.setContentsMargins(16, 14, 16, 16)
    details_layout.setSpacing(6)

    selected_header = QVBoxLayout()
    selected_header.setSpacing(8)
    selected_name = QLabel()
    selected_name.setObjectName("operatorDetailsName")
    selected_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
    selected_icon = QLabel()
    selected_icon.setObjectName("operatorDetailsIcon")
    selected_icon.setFixedSize(60, 60)
    selected_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
    selected_header.addWidget(selected_icon, 0, Qt.AlignmentFlag.AlignHCenter)
    selected_header.addWidget(selected_name)
    details_layout.addLayout(selected_header)

    weapon_layout = QGridLayout()
    weapon_layout.setSpacing(2)

    weapon_column = QVBoxLayout()
    weapon_column.setContentsMargins(0, 0, 0, 0)
    weapon_column.setSpacing(4)
    weapon_heading = QLabel("Weapon")
    weapon_heading.setObjectName("weaponSectionLabel")
    weapon_heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
    weapon_column.addWidget(weapon_heading)
    weapon_column.addLayout(weapon_layout)
    recoil_value_controls = {}
    recoil_value_rows = {}
    recoil_values_layout = QHBoxLayout()
    recoil_values_layout.setContentsMargins(0, 0, 0, 0)
    recoil_values_layout.setSpacing(6)
    for axis, label_text in (("horizontal", "Horizontal"), ("vertical", "Vertical")):
        value_row = QWidget()
        value_layout = QHBoxLayout()
        value_layout.setContentsMargins(0, 0, 0, 0)
        value_layout.setSpacing(4)
        value_row.setLayout(value_layout)
        value_label = QLabel(label_text)
        value_label.setObjectName("weaponCategoryLabel")
        value_layout.addWidget(value_label)
        value_spin = QDoubleSpinBox()
        value_spin.setObjectName("weaponRecoilValue")
        value_spin.setRange(-1000.0, 1000.0)
        value_spin.setDecimals(2)
        value_spin.setSingleStep(0.1)
        value_spin.valueChanged.connect(
            lambda value, selected_axis=axis: (
                page.set_recoil_value(selected_axis, value),
                _save_recoil_data(recoil_data),
                refresh_gun_completion(),
            )
        )
        recoil_value_controls[axis] = value_spin
        value_layout.addWidget(value_spin)
        value_row.setFixedHeight(value_row.sizeHint().height())
        recoil_value_rows[axis] = value_row
        recoil_values_layout.addWidget(value_row, 1)
    weapon_column.addLayout(recoil_values_layout)
    weapon_section = QWidget()
    weapon_section.setFixedHeight(100)
    weapon_section.setLayout(weapon_column)

    def refresh_recoil_value_controls():
        profile = page.get_recoil_profile()
        scope_suffix = "2_5x" if profile.get("scope") == "2.5x" else "1x"
        for axis, control in recoil_value_controls.items():
            value = profile.get(f"{axis}_sens_{scope_suffix}", 0.0)
            control.blockSignals(True)
            control.setValue(float(value))
            control.blockSignals(False)

    attachment_defaults = {"scopes": 1, "barrel": 2, "grips": 2}
    attachment_indices = dict(attachment_defaults)
    attachment_selectors = {}
    attachment_profile_keys = {
        "scopes": "scope",
        "barrel": "barrel",
        "grips": "grip",
    }
    active_attachment_profile = None
    active_operator_data = None

    def refresh_attachment_icons():
        for selector in attachment_selectors.values():
            icon = selector.get("attachment_icon")
            attachment_button = selector["attachment_button"]
            if icon is None:
                continue
            icon_size = QSize(26, 26)
            tinted_pixmap = icon.pixmap(icon_size)
            if tinted_pixmap.isNull():
                continue
            painter = QPainter(tinted_pixmap)
            if not painter.isActive():
                continue
            painter.setCompositionMode(
                QPainter.CompositionMode.CompositionMode_SourceIn
            )
            painter.fillRect(tinted_pixmap.rect(), QColor("#ffffff"))
            painter.end()
            attachment_button.setIcon(QIcon(tinted_pixmap))

    def render_attachment(category):
        selector = attachment_selectors[category]
        attachment_names = selector["attachment_names"]
        if not attachment_names:
            return
        attachment_indices[category] = min(
            attachment_indices[category],
            len(attachment_names) - 1,
        )
        attachment_name = attachment_names[attachment_indices[category]]
        if (
            active_attachment_profile is not None
            and not selector.get("disabled")
        ):
            active_attachment_profile[attachment_profile_keys[category]] = attachment_name
        page.selected_attachments[attachment_profile_keys[category]] = (
            "" if selector.get("disabled") else attachment_name
        )
        if active_attachment_profile is not None:
            _save_recoil_data(recoil_data)
        attachment_button = selector["attachment_button"]
        attachment_button.setProperty("attachmentName", attachment_name)
        display_name = attachment_name.replace("_", " ").upper()
        attachment_button.setToolTip(display_name.title())
        attachment_path = attachment_icons.get(selector["folder"], {}).get(attachment_name)
        if attachment_path is None and category == "scopes" and attachment_name == "1x":
            attachment_path = attachment_icons["Scopes"].get("1x")
        if attachment_path is not None:
            selector["attachment_icon"] = QIcon(str(attachment_path))
        elif category == "underbarrel":
            selector["attachment_icon"] = attachment_button.style().standardIcon(
                QStyle.StandardPixmap.SP_DialogCancelButton
            )
        else:
            selector["attachment_icon"] = QIcon()
        attachment_button.setText("")
        attachment_button.setIconSize(QSize(26, 26))
        selector["value_label"].setText(display_name.title())
        refresh_attachment_icons()
        refresh_recoil_value_controls()

    def select_attachment(category):
        attachment_selectors[category]["selected"] = True
        refresh_attachment_icons()

    def cycle_attachments(category, direction):
        selector = attachment_selectors.get(category)
        if selector is None or not selector["attachment_names"]:
            return
        attachment_indices[category] = (
            attachment_indices[category] + direction
        ) % len(selector["attachment_names"])
        selector["selected"] = True
        render_attachment(category)

    def create_attachment_selector(category, folder, attachment_names):
        selector = {
            "folder": folder,
            "attachment_names": attachment_names,
            "attachment_button": None,
            "attachment_icon": None,
            "value_label": None,
            "selected": False,
        }
        selector_layout = QHBoxLayout()
        selector_layout.setContentsMargins(8, 2, 8, 2)
        selector_layout.setSpacing(6)

        attachment_button = QToolButton()
        attachment_button.setObjectName("operatorAttachmentButton")
        attachment_button.setFixedSize(34, 34)
        attachment_button.clicked.connect(
            lambda checked=False, selected_category=category:
            select_attachment(selected_category)
        )
        selector["attachment_button"] = attachment_button
        selector_layout.addWidget(attachment_button)

        attachment_text = QVBoxLayout()
        attachment_text.setSpacing(0)
        category_labels = {
            "scopes": "Optic",
            "barrel": "Barrel",
            "grips": "Grip",
        }
        category_label = QLabel(category_labels[category])
        category_label.setObjectName("weaponCategoryLabel")
        value_label = QLabel()
        value_label.setObjectName("weaponValueLabel")
        selector["value_label"] = value_label
        attachment_text.addWidget(category_label)
        attachment_text.addWidget(value_label)
        selector_layout.addLayout(attachment_text, 1)

        left_arrow = QToolButton()
        left_arrow.setText("<")
        left_arrow.setObjectName("operatorWeaponArrow")
        left_arrow.setProperty("attachmentCategory", category)
        left_arrow.setFixedSize(18, 30)
        left_arrow.clicked.connect(
            lambda checked=False, selected_category=category:
            cycle_attachments(selected_category, -1)
        )
        selector_layout.addWidget(left_arrow)

        right_arrow = QToolButton()
        right_arrow.setText(">")
        right_arrow.setObjectName("operatorWeaponArrow")
        right_arrow.setProperty("attachmentCategory", category)
        right_arrow.setFixedSize(18, 30)
        right_arrow.clicked.connect(
            lambda checked=False, selected_category=category:
            cycle_attachments(selected_category, 1)
        )
        selector_layout.addWidget(right_arrow)
        attachment_selectors[category] = selector
        render_attachment(category)
        card = QFrame()
        card.setObjectName("weaponSelectionCard")
        card.setLayout(selector_layout)
        return card

    def build_attachment_card(category, folder, attachment_names):
        return create_attachment_selector(category, folder, attachment_names)

    weapon_and_attachments = QVBoxLayout()
    weapon_and_attachments.setContentsMargins(0, 0, 0, 0)
    weapon_and_attachments.setSpacing(3)
    weapon_and_attachments.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
    weapon_and_attachments.addWidget(weapon_section)
    weapon_and_attachments.addSpacing(6)
    attachments_heading = QLabel("Attachments")
    attachments_heading.setObjectName("weaponSectionLabel")
    attachments_heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
    weapon_and_attachments.addWidget(attachments_heading)
    attachment_cards = []
    attachment_cards_by_category = {}
    for category, folder, attachment_names in (
        ("scopes", "Scopes", ("1x", "2.5x")),
        ("barrel", "Barrel", ("compensator", "extended_barrel", "flash_hider", "muzzle_brake", "suppressor")),
        ("grips", "Grips", ("angled_grip", "horizontal_grip", "vertical_grip")),
    ):
        attachment_card = build_attachment_card(category, folder, attachment_names)
        attachment_cards.append(attachment_card)
        attachment_cards_by_category[category] = attachment_card
        weapon_and_attachments.addWidget(attachment_card)
    details_layout.addLayout(weapon_and_attachments)
    details_layout.addStretch()
    weapon_indices = {"weapon": 0}
    weapon_selectors = {}

    def clear_layout(target_layout):
        while target_layout.count():
            item = target_layout.takeAt(0)
            widget = item.widget()
            child_layout = item.layout()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
            elif child_layout is not None:
                clear_layout(child_layout)
                child_layout.deleteLater()

    def refresh_gun_icons():
        for selector in weapon_selectors.values():
            gun_button = selector["gun_button"]
            gun_name_label = selector["gun_name_label"]
            gun_name = gun_button.property("gunName")
            gun_name_label.setText(gun_name or "")
            if not gun_button.property("gunIcon"):
                continue
            icon_size = QSize(58, 22)
            gun_button.setIconSize(icon_size)
            icon = gun_button.property("gunIconSource")
            tinted_pixmap = icon.pixmap(icon_size)
            painter = QPainter(tinted_pixmap)
            painter.setCompositionMode(
                QPainter.CompositionMode.CompositionMode_SourceIn
            )
            painter.fillRect(tinted_pixmap.rect(), QColor("#ffffff"))
            painter.end()
            gun_button.setIcon(QIcon(tinted_pixmap))

    def gun_settings_complete(gun_name):
        profile = page.operator_weapon_profiles.get(gun_name, {})
        recoil_profiles = profile.get("recoil_profiles", {})
        attachment_key = "|".join(
            page.selected_attachments.get(category, "")
            for category in ("scope", "barrel", "grip")
        )
        recoil_profile = recoil_profiles.get(attachment_key, {})
        scope = page.selected_attachments.get("scope", "1x")
        suffix = "2_5x" if scope == "2.5x" else "1x"
        values = [
            recoil_profile.get(f"{axis}_sens_{suffix}")
            for axis in ("horizontal", "vertical")
        ]
        if any(value is None for value in values):
            return False
        try:
            horizontal, vertical = (float(value) for value in values)
        except (TypeError, ValueError):
            return False
        return horizontal != 0.0 or vertical != 0.0

    def refresh_gun_completion():
        for selector in weapon_selectors.values():
            gun_name = selector["gun_button"].property("gunName")
            complete = bool(gun_name and gun_settings_complete(gun_name))
            selector["gun_card"].setProperty("settingsComplete", complete)
            selector["gun_card"].style().unpolish(selector["gun_card"])
            selector["gun_card"].style().polish(selector["gun_card"])
            selector["gun_card"].update()

    page._refresh_gun_icons = refresh_gun_icons
    page._refresh_attachment_icons = refresh_attachment_icons

    page._recoil_values_visible = True

    def toggle_recoil_values():
        page._recoil_values_visible = not page._recoil_values_visible
        visible = page._recoil_values_visible
        for row in recoil_value_rows.values():
            for child in row.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
                child.setVisible(visible)

    page.toggle_recoil_values = toggle_recoil_values
    attachment_visibility_locked = {"operator": False}
    attachment_context = {"primary_guns": (), "secondary_guns": ()}

    all_barrels = ("compensator", "extended_barrel", "flash_hider", "muzzle_brake", "suppressor")
    sidearm_barrels = ("muzzle_brake", "suppressor")
    all_grips = ("angled_grip", "horizontal_grip", "vertical_grip")
    attack_dmrs = {"417", "camrs", "sr25", "mk14ebr", "ar1550"}
    shotguns = {
        "m590a1", "m1014", "sgcqb", "supernova", "ita12l", "six12",
        "six12sd", "fo12", "spas12", "spas15", "acs12",
        "tcsg12", "bosg122", "m870", "super90", "sps12",
    }

    def configure_attachment_options(gun_name):
        normalized_name = _normalize_gun_name(gun_name)
        is_sidearm = gun_name in attachment_context["secondary_guns"]
        options = {
            "scopes": attachment_selectors["scopes"]["attachment_names"],
            "barrel": all_barrels,
            "grips": all_grips,
        }
        visible_categories = {"scopes", "barrel", "grips"}
        if is_sidearm:
            options = {
                "scopes": (),
                "barrel": sidearm_barrels,
                "grips": (),
            }
            visible_categories = {"barrel"}
            if normalized_name == "ita12s":
                options["scopes"] = ("1x",)
                visible_categories.add("scopes")
            elif normalized_name == "reapermk2":
                options["barrel"] = ("compensator", "flash_hider", "muzzle_brake", "suppressor")
            elif normalized_name == "bearing9":
                options["scopes"] = ("1x",)
                visible_categories.add("scopes")
                options["barrel"] = all_barrels
            elif normalized_name == "smg12":
                options["scopes"] = ("1x",)
                options["barrel"] = ()
                options["grips"] = all_grips
                visible_categories.add("scopes")
                visible_categories.add("grips")
                visible_categories.discard("barrel")
            elif normalized_name == "c75auto":
                options["barrel"] = ("suppressor",)
            elif normalized_name == "spsmg9":
                options["scopes"] = ("1x",)
                options["barrel"] = all_barrels
                visible_categories.add("scopes")
            elif normalized_name == "supershorty":
                options["scopes"] = ("1x",)
                visible_categories.add("scopes")
            elif normalized_name == "smg11":
                options["scopes"] = ("1x",)
                options["barrel"] = all_barrels
                options["grips"] = all_grips
                visible_categories.add("scopes")
                visible_categories.add("grips")
        elif normalized_name == "sasg12":
            options["scopes"] = ("1x",)
            options["barrel"] = ("suppressor",)
        elif normalized_name in shotguns:
            options["barrel"] = ()
            visible_categories.discard("barrel")
            if normalized_name not in {"tcsg12", "acs12", "bosg122"}:
                options["scopes"] = ("1x",)
            if normalized_name == "bosg122":
                options["scopes"] = ("2.5x",)
        elif normalized_name in {"m249", "m249saw"}:
            options["barrel"] = ("compensator", "flash_hider", "muzzle_brake")
        elif normalized_name in attack_dmrs:
            options["barrel"] = (
                ("suppressor",)
                if attachment_selectors["scopes"].get("defender_operator")
                else ("muzzle_brake", "suppressor")
            )
        elif normalized_name == "6p41":
            options["barrel"] = ("compensator", "flash_hider", "muzzle_brake", "suppressor")
        for category, attachment_names in options.items():
            selector = attachment_selectors[category]
            selector["disabled"] = not bool(attachment_names)
            selector["attachment_names"] = attachment_names or ("1x",)
            profile_value = (
                active_attachment_profile.get(attachment_profile_keys[category])
                if active_attachment_profile is not None
                else None
            )
            if profile_value in selector["attachment_names"]:
                attachment_indices[category] = selector["attachment_names"].index(
                    profile_value
                )
            attachment_indices[category] = min(
                attachment_indices[category],
                len(selector["attachment_names"]) - 1,
            )
            attachment_cards_by_category[category].setVisible(
                category in visible_categories
            )
            render_attachment(category)
        attachments_heading.setVisible(bool(visible_categories))

    def update_attachment_visibility(gun_name):
        has_shield_selected = "shield" in gun_name.lower()
        attachments_visible = (
            not attachment_visibility_locked["operator"] and not has_shield_selected
        )
        attachments_heading.setVisible(attachments_visible)
        for attachment_card in attachment_cards:
            if not attachments_visible:
                attachment_card.setVisible(False)
        if attachments_visible:
            configure_attachment_options(gun_name)

    defender_2_5x_weapons = {
        "tcsg12",
        "acs12",
        "mk14ebr",
        "ar1550",
    }

    def update_scope_options(side, gun_name):
        scope_selector = attachment_selectors["scopes"]
        can_use_2_5x = (
            side == "primary"
            and _normalize_gun_name(gun_name) in defender_2_5x_weapons
            and any(
                _normalize_gun_name(name) in defender_2_5x_weapons
                for name in scope_selector.get("operator_primary_guns", ())
            )
        )
        if scope_selector.get("defender_operator") and can_use_2_5x:
            scope_selector["attachment_names"] = ("1x", "2.5x")
        elif not scope_selector.get("defender_operator"):
            scope_selector["attachment_names"] = ("1x", "2.5x")
        else:
            scope_selector["attachment_names"] = ("1x",)
        saved_scope = (
            active_attachment_profile.get("scope")
            if active_attachment_profile is not None
            else None
        )
        if saved_scope in scope_selector["attachment_names"]:
            attachment_indices["scopes"] = scope_selector["attachment_names"].index(
                saved_scope
            )
        attachment_indices["scopes"] = min(
            attachment_indices["scopes"],
            len(scope_selector["attachment_names"]) - 1,
        )
        render_attachment("scopes")

    def select_gun_button(gun_name):
        page.selected_weapon = gun_name
        if active_operator_data is not None:
            active_operator_data["last_selected_weapon"] = gun_name
            _save_recoil_data(recoil_data)
        refresh_gun_icons()
        refresh_gun_completion()

    def cycle_weapons(side, direction):
        nonlocal active_attachment_profile
        selector = weapon_selectors.get(side)
        if selector is None or not selector["gun_names"]:
            return
        gun_names = selector["gun_names"]
        weapon_indices[side] = (weapon_indices[side] + direction) % len(gun_names)
        gun_name = gun_names[weapon_indices[side]]
        base_profile = gun_data.setdefault(gun_name, {})
        active_attachment_profile = page.operator_weapon_profiles.setdefault(
            gun_name,
            {
                key: base_profile.get(key)
                for key in ("scope", "barrel", "grip")
                if key in base_profile
            },
        )
        gun_button = selector["gun_button"]
        gun_button.setProperty("gunName", gun_name)
        gun_button.setToolTip(gun_name)
        icon_path = _gun_icon_path(gun_name, gun_icons)
        selector["gun_icon"] = icon_path
        if icon_path is None:
            gun_button.setIcon(QIcon())
            gun_button.setProperty("gunIcon", False)
        else:
            icon_source = QIcon(str(icon_path))
            gun_button.setIcon(icon_source)
            gun_button.setIconSize(QSize(58, 22))
            gun_button.setProperty("gunIconSource", icon_source)
            gun_button.setProperty("gunIcon", True)
        gun_button.setText("")
        weapon_type = (
            "primary"
            if gun_name in attachment_context["primary_guns"]
            else "secondary"
        )
        update_scope_options(weapon_type, gun_name)
        update_attachment_visibility(gun_name)
        select_gun_button(gun_name)

    def create_weapon_selector(side, gun_names):
        selector = {
            "gun_names": gun_names,
            "gun_button": None,
            "gun_name_label": None,
            "gun_card": None,
            "gun_icon": None,
        }
        selector_layout = QHBoxLayout()
        selector_layout.setContentsMargins(8, 4, 8, 4)
        selector_layout.setSpacing(6)

        gun_button = QPushButton()
        gun_button.setObjectName("operatorGunButton")
        gun_button.setFixedSize(64, 34)
        gun_button.setStyleSheet(
            "background: transparent; border: none; padding: 0px; "
            "text-align: center;"
        )
        selector["gun_button"] = gun_button
        selector_layout.addWidget(gun_button)

        gun_name_label = QLabel()
        gun_name_label.setObjectName("weaponValueLabel")
        gun_name_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        selector["gun_name_label"] = gun_name_label
        selector_layout.addWidget(
            gun_name_label,
            1,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        )

        weapon_arrows = QHBoxLayout()
        weapon_arrows.setContentsMargins(0, 0, 0, 0)
        weapon_arrows.setSpacing(2)
        for direction, arrow_text in ((-1, "<"), (1, ">")):
            arrow_button = QToolButton()
            arrow_button.setText(arrow_text)
            arrow_button.setObjectName("operatorWeaponArrow")
            arrow_button.setFixedSize(18, 30)
            arrow_button.clicked.connect(
                lambda checked=False, selected_side=side, selected_direction=direction:
                cycle_weapons(selected_side, selected_direction)
            )
            weapon_arrows.addWidget(arrow_button)
        selector_layout.addLayout(weapon_arrows)

        card = QFrame()
        card.setObjectName("primaryWeaponCard" if side == "primary" else "weaponSelectionCard")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        card.setFixedHeight(42)
        card.setLayout(selector_layout)
        selector["gun_card"] = card
        return selector, card

    def update_operator_details(operator_name, side, selected_button=None):
        nonlocal active_attachment_profile, active_operator_data
        if selected_button is not None:
            for button in operator_button_group.buttons():
                icon_visual = button.property("operatorIconVisual")
                icon_size = 68 if button is selected_button else 52
                icon_visual.setPixmap(button.property("operatorIconSource").pixmap(QSize(icon_size, icon_size)))
                offset = (52 - icon_size) // 2
                icon_visual.setGeometry(offset, offset, icon_size, icon_size)
                if button is selected_button:
                    icon_visual.raise_()
        selected_name.setText(operator_name)
        selected_name.hide()
        icon_directory = Path(__file__).resolve().parents[2] / "Images" / "Operator Icons" / (
            "Attackers" if side == "attackers" else "Defenders"
        )
        icon_path = icon_directory / f"{_operator_icon_name(operator_name)}.svg"
        selected_icon.setPixmap(QIcon(str(icon_path)).pixmap(QSize(60, 60)))

        data = _operator_data(operator_data, operator_name)
        active_operator_data = data
        page.operator_weapon_profiles = data.get("weapon_profiles", {})
        page.selected_attachments = {}
        primary_guns = data.get("primary_guns", [])
        secondary_guns = data.get("secondary_guns", [])
        sidearm_only = operator_name in {"Blitz", "Montagne"}
        available_weapons = secondary_guns if sidearm_only else primary_guns + secondary_guns
        page.selected_weapon = available_weapons[0] if available_weapons else None
        weapon_indices["weapon"] = 0
        attachment_context["primary_guns"] = tuple(primary_guns)
        attachment_context["secondary_guns"] = tuple(secondary_guns)
        active_attachment_profile = None
        scope_selector = attachment_selectors["scopes"]
        scope_selector["defender_operator"] = side == "defenders"
        scope_selector["operator_primary_guns"] = primary_guns
        if side == "defenders":
            scope_selector["attachment_names"] = ("1x",)
            attachment_indices["scopes"] = 0
        else:
            scope_selector["attachment_names"] = ("1x", "2.5x")
            attachment_indices["scopes"] = attachment_defaults["scopes"]
        for category in ("barrel", "grips"):
            attachment_indices[category] = attachment_defaults[category]
        for category in attachment_indices:
            attachment_selectors[category]["selected"] = False
            render_attachment(category)
        attachment_visibility_locked["operator"] = sidearm_only or operator_name == "Clash"
        weapon_selectors.clear()
        clear_layout(weapon_layout)
        selector, selector_card = create_weapon_selector("weapon", available_weapons)
        weapon_selectors["weapon"] = selector
        if available_weapons:
            saved_weapon = data.get("last_selected_weapon")
            if saved_weapon in available_weapons:
                weapon_indices["weapon"] = available_weapons.index(saved_weapon)
            cycle_weapons("weapon", 0)
        weapon_layout.addWidget(selector_card)
        page.selected_weapon = available_weapons[0] if available_weapons else None
        if page.selected_weapon is not None:
            update_attachment_visibility(page.selected_weapon)
        refresh_gun_icons()

    operator_content = QHBoxLayout()
    operator_content.setContentsMargins(0, 0, 0, 0)
    operator_content.setSpacing(14)
    operator_content.addWidget(operator_panel, 13)
    operator_content.addWidget(details_box, 0)
    layout.addLayout(operator_content, 1)

    def select_side(index):
        for button_index, button in enumerate(side_buttons):
            button.setChecked(button_index == index)
        _populate_operator_grid(
            operator_grid,
            "attackers" if index == 0 else "defenders",
            operator_buttons,
            operator_button_group,
            update_operator_details,
        )
    for index, button in enumerate(side_buttons):
        button.clicked.connect(lambda checked=False, button_index=index: select_side(button_index))

    _populate_operator_grid(
        operator_grid,
        "attackers",
        operator_buttons,
        operator_button_group,
        update_operator_details,
    )
    update_operator_details("Striker", "attackers")
    setattr(page, "feature_toggles", {"recoil": recoil_toggle, "rapid_fire": rapid_fire_toggle})
    return page
