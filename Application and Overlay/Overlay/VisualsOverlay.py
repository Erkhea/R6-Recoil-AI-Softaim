import os
import sys
from pathlib import Path

os.environ.setdefault("QSG_RHI_BACKEND", "d3d11")

from PyQt6.QtCore import QUrl, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QWidget
from PyQt6.QtQuickWidgets import QQuickWidget


if sys.platform != "win32":
    raise RuntimeError("The DirectX11 overlay is supported on Windows only.")


class VisualsOverlayWindow(QWidget):
    def __init__(self):
        super().__init__(None)
        transparent_input = getattr(
            Qt.WindowType,
            "WindowTransparentForInput",
            Qt.WindowType(0),
        )
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.Tool
            | transparent_input
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        self.quick_surface = QQuickWidget(self)
        self.quick_surface.setResizeMode(
            QQuickWidget.ResizeMode.SizeRootObjectToView
        )
        self.quick_surface.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.quick_surface.setEnabled(False)
        self.quick_surface.setClearColor(QColor(0, 0, 0, 0))
        self.quick_surface.setSource(
            QUrl.fromLocalFile(str(Path(__file__).with_name("VisualsOverlay.qml")))
        )
        self._last_detection_signature = None
        self._last_target_signature = None

    def resizeEvent(self, event):
        self.quick_surface.setGeometry(self.rect())
        super().resizeEvent(event)

    def set_screen_geometry(self, geometry):
        self.setGeometry(geometry)

    def set_visual_setting(self, name, value):
        root = self.quick_surface.rootObject()
        if root is None:
            return
        properties = {
            "fov": "fovDegrees",
            "outline_enabled": "outlineEnabled",
            "outline_thickness": "outlineThickness",
            "outline_color": "outlineColor",
            "fov_circle_enabled": "fovCircleEnabled",
            "fov_circle_color": "fovCircleColor",
            "target_line_enabled": "targetLineEnabled",
            "target_line_color": "targetLineColor",
        }
        property_name = properties.get(name)
        if property_name is not None:
            if name in {"outline_enabled", "fov_circle_enabled", "target_line_enabled"}:
                value = bool(value)
            elif name == "outline_thickness":
                value = max(1, int(value))
            elif name in {"outline_color", "fov_circle_color", "target_line_color"}:
                value = QColor(str(value))
            root.setProperty(property_name, value)

    def set_outline_enabled(self, enabled):
        self.set_visual_setting("outline_enabled", enabled)

    def set_outline_color(self, color):
        self.set_visual_setting("outline_color", color)

    def coordinate_size(self):
        root = self.quick_surface.rootObject()
        if root is None:
            return max(1, self.width()), max(1, self.height())
        return max(1.0, float(root.width())), max(1.0, float(root.height()))

    def set_detection_state(
        self,
        detections,
        source_size=None,
    ):
        root = self.quick_surface.rootObject()
        if root is None:
            return
        detections = tuple(detections or ())
        display_width, display_height = self.coordinate_size()
        source_width, source_height = source_size or (display_width, display_height)
        scale_x = display_width / max(1.0, float(source_width))
        scale_y = display_height / max(1.0, float(source_height))
        display_detections = []
        for detection in detections:
            display_detection = dict(detection)
            display_detection["x1"] = float(detection.get("x1", 0.0)) * scale_x
            display_detection["x2"] = float(detection.get("x2", 0.0)) * scale_x
            display_detection["y1"] = float(detection.get("y1", 0.0)) * scale_y
            display_detection["y2"] = float(detection.get("y2", 0.0)) * scale_y
            display_detections.append(display_detection)
        detection_signature = tuple(
            (
                detection.get("track_id"),
                detection["x1"],
                detection["y1"],
                detection["x2"],
                detection["y2"],
                detection.get("state"),
            )
            for detection in display_detections
        )
        if detection_signature != self._last_detection_signature:
            root.setProperty("detections", display_detections)
            self._last_detection_signature = detection_signature

    def set_target_state(
        self,
        visible,
        x,
        y,
        width=80,
        height=160,
        aligned=False,
        in_fov=False,
        alignment_radius=0.0,
    ):
        root = self.quick_surface.rootObject()
        if root is None:
            return
        signature = (
            bool(visible),
            bool(aligned),
            bool(in_fov),
            float(x),
            float(y),
            float(width),
            float(height),
            float(alignment_radius),
        )
        if signature == self._last_target_signature:
            return
        root.setProperty("targetVisible", bool(visible))
        root.setProperty("targetAligned", bool(aligned))
        root.setProperty("targetInFov", bool(in_fov))
        root.setProperty("targetX", float(x))
        root.setProperty("targetY", float(y))
        root.setProperty("targetWidth", float(width))
        root.setProperty("targetHeight", float(height))
        root.setProperty("alignmentRadius", float(alignment_radius))
        self._last_target_signature = signature
