from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QColorDialog,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

DEFAULT_VISUALS = {
    "outline_enabled": True,
    "outline_thickness": 3,
    "outline_color": "#ff4dc4",
    "fov_circle_enabled": False,
    "fov_circle_color": "#ff4dc4",
    "target_line_enabled": False,
    "target_line_color": "#ffffff",
}


def _color_value(value, fallback="#ffffff"):
    color = QColor(str(value or fallback))
    return color.name() if color.isValid() else fallback


def _color_button(color, on_changed):
    color = _color_value(color)
    button = QPushButton()
    button.setFixedSize(34, 26)

    def update_button(value):
        button.setStyleSheet(
            f"background: {value}; border: 1px solid #444444; border-radius: 4px;"
        )

    def choose_color():
        selected = QColorDialog.getColor(
            QColor(button.property("color")), button, "Choose color"
        )
        if selected.isValid():
            value = selected.name()
            button.setProperty("color", value)
            update_button(value)
            on_changed(value)

    button.setProperty("color", color)
    update_button(color)
    button.clicked.connect(choose_color)
    return button


def _setting_row(label_text, control):
    row = QFrame()
    row.setObjectName("visualSettingRow")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(12, 8, 12, 8)
    label = QLabel(label_text)
    label.setObjectName("settingsLabel")
    layout.addWidget(label)
    layout.addStretch()
    layout.addWidget(control)
    return row


def build_visuals_page(settings=None, on_setting_changed=None):
    settings = settings or {}
    visuals = {**DEFAULT_VISUALS, **settings.get("visuals", {})}

    def save(name, value):
        if on_setting_changed:
            on_setting_changed(name, value)

    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(27, 12, 27, 27)
    layout.setSpacing(8)
    heading = QLabel("VISUALS")
    heading.setObjectName("subheading")
    layout.addWidget(heading)

    outline_toggle = QCheckBox()
    outline_toggle.setObjectName("combatToggle")
    outline_toggle.setChecked(bool(visuals["outline_enabled"]))
    outline_toggle.toggled.connect(lambda value: save("outline_enabled", value))
    layout.addWidget(_setting_row("Detected player outline", outline_toggle))

    thickness = QSlider(Qt.Orientation.Horizontal)
    thickness.setObjectName("visualSlider")
    thickness.setRange(1, 12)
    thickness.setSingleStep(1)
    thickness.setPageStep(1)
    thickness.setValue(max(1, min(12, int(visuals["outline_thickness"]))))
    thickness.setFixedWidth(180)
    thickness.valueChanged.connect(lambda value: save("outline_thickness", value))
    layout.addWidget(_setting_row("Outline thickness", thickness))

    outline_color = _color_button(
        visuals["outline_color"],
        lambda value: save("outline_color", value),
    )
    layout.addWidget(_setting_row("Outline color", outline_color))

    fov_toggle = QCheckBox()
    fov_toggle.setObjectName("combatToggle")
    fov_toggle.setChecked(bool(visuals["fov_circle_enabled"]))
    fov_toggle.toggled.connect(lambda value: save("fov_circle_enabled", value))
    layout.addWidget(_setting_row("Show FOV circle", fov_toggle))

    fov_color = _color_button(
        visuals["fov_circle_color"],
        lambda value: save("fov_circle_color", value),
    )
    layout.addWidget(_setting_row("FOV circle color", fov_color))

    target_line_toggle = QCheckBox()
    target_line_toggle.setObjectName("combatToggle")
    target_line_toggle.setChecked(bool(visuals["target_line_enabled"]))
    target_line_toggle.toggled.connect(lambda value: save("target_line_enabled", value))
    layout.addWidget(_setting_row("Center to targeted bone line", target_line_toggle))

    target_line_color = _color_button(
        visuals["target_line_color"],
        lambda value: save("target_line_color", value),
    )
    layout.addWidget(_setting_row("Target line color", target_line_color))

    layout.addStretch()
    return page
