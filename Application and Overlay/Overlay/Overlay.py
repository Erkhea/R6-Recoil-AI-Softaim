import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QSG_RHI_BACKEND", "d3d11")

from PyQt6.QtCore import QTimer, QUrl, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication, QWidget
from PyQt6.QtQuickWidgets import QQuickWidget


if sys.platform != "win32":
	raise RuntimeError("The DirectX11 overlay is supported on Windows only.")


SETTINGS_PATH = Path(__file__).resolve().parents[2] / "User Settings" / "config.json"


def force_window_topmost(window):
	import ctypes

	hwnd = int(window.winId())
	if not hwnd:
		return
	ctypes.windll.user32.SetWindowPos(
		hwnd,
		-1,
		0,
		0,
		0,
		0,
		0x0001 | 0x0002 | 0x0010 | 0x0040,
	)


class OverlayWindow(QWidget):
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
			QUrl.fromLocalFile(str(Path(__file__).with_name("Overlay.qml")))
		)

	def showEvent(self, event):
		super().showEvent(event)
		force_window_topmost(self)

	def resizeEvent(self, event):
		self.quick_surface.setGeometry(self.rect())
		super().resizeEvent(event)

	def set_screen_geometry(self, geometry):
		self.setGeometry(geometry)

	def set_theme_color(self, color):
		root = self.quick_surface.rootObject()
		if root is not None:
			root.setProperty("themeColor", color)

	def set_feature_state(self, name, enabled):
		root = self.quick_surface.rootObject()
		if root is not None and name in {"recoil", "rapid_fire", "softaim", "triggerbot"}:
			root.setProperty(f"{name}Enabled", bool(enabled))

def load_overlay_settings():
	try:
		with SETTINGS_PATH.open("r", encoding="utf-8") as file:
			settings = json.load(file)
	except (OSError, json.JSONDecodeError):
		settings = {}
	return {
		"keybind": settings.get("keybinds", {}).get("ui", "Ctrl"),
		"monitor_index": settings.get("ui", {}).get("monitor_index", 0),
		"theme_color": settings.get("ui", {}).get("theme_color", "#ff4dc4"),
		"enabled": settings.get("enabled", {}),
	}


def virtual_key(name):
	keys = {
		"Ctrl": 0x11,
		"Shift": 0x10,
		"Alt": 0x12,
		"Win": 0x5B,
		"Caps Lock": 0x14,
	}
	if name in keys:
		return keys[name]
	if name.startswith("F") and name[1:].isdigit():
		function_number = int(name[1:])
		if 1 <= function_number <= 24:
			return 0x6F + function_number
	if len(name) == 1 and name.isalnum():
		return ord(name.upper())
	return None


def install_hotkey_toggle(app, view, keybind):
	import ctypes
	from ctypes import wintypes

	user32 = ctypes.windll.user32
	get_async_key_state = user32.GetAsyncKeyState
	get_async_key_state.argtypes = [wintypes.INT]
	get_async_key_state.restype = wintypes.SHORT
	key_codes = [virtual_key(part.strip()) for part in keybind.split("+")]
	key_codes = [code for code in key_codes if code is not None]
	if not key_codes:
		return None
	was_pressed = False

	def check_keybind():
		nonlocal was_pressed
		is_pressed = all(get_async_key_state(code) & 0x8000 for code in key_codes)
		if is_pressed and not was_pressed:
			view.setVisible(not view.isVisible())
			if view.isVisible():
				view.raise_()
		was_pressed = is_pressed

	timer = QTimer(app)
	timer.setInterval(25)
	timer.timeout.connect(check_keybind)
	timer.start()
	return timer


def main():
	os.environ.setdefault("QT_QPA_PLATFORM", "windows")
	app = QApplication(sys.argv)
	app.setQuitOnLastWindowClosed(True)

	view = OverlayWindow()

	overlay_settings = load_overlay_settings()
	screens = QApplication.screens()
	monitor_index = int(overlay_settings["monitor_index"])
	monitor_index = min(max(monitor_index, 0), max(len(screens) - 1, 0))
	screen = screens[monitor_index] if screens else None
	if screen is None:
		raise RuntimeError("No display was found for the DirectX11 overlay.")
	view.set_screen_geometry(screen.geometry())
	view.show()
	install_hotkey_toggle(app, view, overlay_settings["keybind"])
	return app.exec()


if __name__ == "__main__":
	sys.exit(main())
