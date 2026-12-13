import ctypes
import sys
from pathlib import Path

from PyQt6.QtGui import QColor

LOGO_PATH = Path(__file__).resolve().parents[2] / "Images" / "Aimstar logo" / "aimstar logo.svg"
NAV_ICON_PATHS = {
    "Combat": Path(__file__).resolve().parents[2] / "Images" / "Side menu Icons" / "Combat.svg",
    "Recoil": Path(__file__).resolve().parents[2] / "Images" / "Side menu Icons" / "Recoil.svg",
    "Visuals": Path(__file__).resolve().parents[2] / "Images" / "Side menu Icons" / "Visual.svg",
    "Config": Path(__file__).resolve().parents[2] / "Images" / "Side menu Icons" / "Config.svg",
}
FONT_PATH = Path(__file__).resolve().parent / "fonts" / "NunitoVariable.ttf"
VS_CODE_DARK_BACKGROUND = "#121314"
DEFAULT_THEME_COLOR = "#ff4dc4"


def set_windows_title_bar_color(window, color):
    if sys.platform != "win32":
        return

    window_handle = int(window.winId())
    color_value = QColor(color)
    color_ref = ctypes.c_uint32(
        color_value.blue() << 16 | color_value.green() << 8 | color_value.red()
    )
    dwmapi = ctypes.windll.dwmapi
    dwmapi.DwmSetWindowAttribute(window_handle, 35, ctypes.byref(color_ref), ctypes.sizeof(color_ref))
    text_ref = ctypes.c_uint32(0x00FFFFFF)
    dwmapi.DwmSetWindowAttribute(window_handle, 36, ctypes.byref(text_ref), ctypes.sizeof(text_ref))


STYLESHEET = """
* { color: #e8e8e8; font-family: "Nunito", sans-serif; font-weight: 500; }
QMainWindow { background: transparent; }
#root { background: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 1, stop: 0 #0f0f0f, stop: 0.55 #121212, stop: 1 #151515); border-radius: 14px; }
#header { padding-bottom: 4px; }
#logoMark { margin-right: 8px; }
#brand { color: #f0f0f0; font-family: "Nunito"; font-size: 22px; font-weight: 500; letter-spacing: 4px; }
#versionLabel { color: #e8e8e8; font-family: "Nunito"; font-size: 9px; font-weight: 500; }
#closeButton { background: #d9363e; border: none; border-radius: 6px; }
#closeButton:hover { background: #f04a52; }
#topNavigation { background: #161616; border: 1px solid #282828; border-radius: 8px; }
#settingsPanel { background: transparent; border: none; }
#navButton { background: transparent; border: none; color: #969696; font-size: 13px; font-weight: 600; padding: 0 16px; border-radius: 5px; }
#navButton:hover { background: transparent; color: #e8e8e8; }
#navButton:checked { background: transparent; color: THEME_COLOR; }
#navIndicator { background: THEME_COLOR; border-radius: 999px; }
#themeAccent { color: THEME_COLOR; }
#configBox { background: #1a1a1a; border: 1px solid #2a2a2a; border-radius: 8px; min-height: 36px; }
#configBox:hover { background: #1e1e1e; border-color: THEME_COLOR; }
#configLabel { color: #e8e8e8; font-family: "Nunito", sans-serif; font-size: 13px; font-weight: 500; }
#keyButton:checked { color: THEME_COLOR; border-color: THEME_COLOR; }
#performanceMetricRow { background: transparent; border-bottom: 1px solid #242424; }
#performanceMetricRow #configLabel { font-size: 11px; }
#performanceMetricValue { color: #f0f0f0; font-size: 11px; font-weight: 600; }
#keyButton { background: #171717; border: 1px solid #2a2a2a; border-radius: 6px; color: #e8e8e8; font-family: "Nunito", sans-serif; font-size: 12px; font-weight: 600; min-height: 22px; padding: 2px 8px; }
#keyButton:hover { color: THEME_COLOR; border-color: THEME_COLOR; }
#subheading { color: #f0f0f0; font-family: "Nunito", sans-serif; font-size: 16px; font-weight: 600; margin-top: 4px; margin-bottom: 2px; text-align: left; }
#visualSettingRow { background: #111111; border: 1px solid #242424; border-radius: 6px; min-height: 34px; }
#visualSettingRow:hover { border-color: THEME_COLOR; }
#visualSlider::groove:horizontal { height: 3px; background: #242424; }
#visualSlider::sub-page:horizontal { background: THEME_COLOR; }
#visualSlider::handle:horizontal { width: 10px; margin: -4px 0; background: THEME_COLOR; border-radius: 5px; }
#activeProfile { background: #161616; border: 1px solid #242424; color: #8a8a8a; padding: 8px 10px; font-size: 8px; line-height: 1.5; letter-spacing: 1px; border-radius: 7px; }
#pageTitle { color: #ffffff; font-size: 25px; font-weight: 500; }
#pageSubtitle { color: #ffffff; font-size: 11px; }
#panelTitle { color: #ffffff; font-size: 13px; font-weight: 600; }
#panelCaption { color: #ffffff; font-size: 8px; letter-spacing: 1px; }
#panelHeader { background: #181818; border: 1px solid #242526; border-radius: 8px; }
#combatPanel { background: #111111; border: 1px solid #2a2a2a; border-radius: 10px; }
#combatSettingRow { background: transparent; border: none; border-bottom: 1px solid #292929; }
#operatorButton { background: transparent; border: 1px solid transparent; color: #d9d9d9; padding: 2px; font-size: 10px; }
#operatorButton:hover { background: transparent; border-color: transparent; }
#operatorButton:checked { background: transparent; border: none; }
#recoilControlCard { background: #171717; border: 1px solid #2b2b2b; border-radius: 8px; }
#recoilControlCard:hover { border-color: THEME_COLOR; }
#recoilOperatorPanel { background: #111111; border: 1px solid #2a2a2a; border-radius: 10px; }
#recoilSideSelector { background: #181818; border: 1px solid #292929; border-radius: 7px; }
#recoilSideButton { background: transparent; border: none; border-bottom: 2px solid transparent; border-radius: 0px; color: #929292; font-family: "Nunito"; font-size: 12px; font-weight: 700; padding: 0 16px; }
#recoilSideButton:hover { color: THEME_COLOR; background: transparent; }
#recoilSideButton:checked { background: transparent; border-bottom-color: THEME_COLOR; color: THEME_COLOR; }
#operatorDetails { background: #111111; border: 1px solid #2a2a2a; border-radius: 10px; }
#operatorDetailsName { color: #ffffff; font-size: 17px; font-weight: 700; }
#operatorDetailsIcon { background: transparent; border: none; }
#operatorDetailsHeading { color: THEME_COLOR; font-size: 11px; font-weight: 700; }
#weaponSectionLabel { color: THEME_COLOR; font-family: "Nunito"; font-size: 12px; font-weight: 700; }
#weaponSelectionCard { background: #1b1b1b; border: 1px solid #303030; border-radius: 10px; }
#weaponSelectionCard:hover { border-color: #505050; }
#primaryWeaponCard { background: #1b1b1b; border: 1px solid #303030; border-radius: 10px; }
#primaryWeaponCard[settingsComplete="true"], #weaponSelectionCard[settingsComplete="true"] { border-color: #42d77d; }
#operatorGunButton { background: transparent; border: none; padding: 0px; }
#operatorAttachmentButton { background: #252525; border: none; border-radius: 7px; padding: 0px; }
#operatorAttachmentButton:hover { background: #303030; }
#weaponCategoryLabel { color: #8d8d8d; font-size: 10px; font-weight: 500; }
#weaponRecoilValue { color: #000000; }
#weaponRecoilValue QLineEdit { color: #000000; }
#weaponValueLabel { color: #f0f0f0; font-size: 13px; font-weight: 700; }
#primaryWeaponCard[settingsComplete="true"] #weaponValueLabel, #weaponSelectionCard[settingsComplete="true"] #weaponValueLabel { color: #42d77d; }
#operatorWeaponArrow { background: transparent; border: none; color: #ffffff; font-size: 18px; font-weight: 700; padding: 0px; }
#operatorWeaponArrow:hover { color: THEME_COLOR; }
#combatSettingTitle { background: transparent; border: none; color: #ffffff; font-size: 17px; font-weight: 600; }
#combatToggle { font-size: 18px; font-weight: 600; }
#combatToggle::indicator { width: 32px; height: 18px; border-radius: 9px; background: #2a2a2a; }
#combatToggle::indicator:checked { background: THEME_COLOR; }
#settingsLabel { color: #d9d9d9; font-size: 11px; font-weight: 500; }
#settingsValue { color: #f0f0f0; font-size: 11px; font-weight: 600; }
#settingsValueAccent { color: THEME_COLOR; font-size: 11px; font-weight: 700; }
#combatPanel #panelTitle { font-size: 17px; }
#combatPanel #settingsLabel { font-size: 14px; color: #d5d5d5; }
#combatPanel #settingsValue, #combatPanel #settingsValueAccent { font-size: 15px; }
#combatPanel #combatToggle { font-size: 24px; }
#combatPanel #combatToggle::indicator { width: 43px; height: 24px; border-radius: 12px; }
#combatPanel #keyButton { font-size: 16px; min-height: 29px; padding: 3px 11px; }
#combatPanel #keyButton { background: transparent; border: none; }
#combatPanel #keyButton:hover { background: transparent; border: none; }
#combatInput { background: #191919; border: 1px solid #353535; border-radius: 5px; color: #f0f0f0; padding: 4px 7px; min-height: 25px; }
#combatInput:focus { border-color: THEME_COLOR; }
#combatSlider::groove:horizontal { height: 4px; background: #303030; border: none; border-radius: 2px; }
#combatSlider::sub-page:horizontal { background: THEME_COLOR; border: none; border-radius: 2px; }
#combatSlider::add-page:horizontal { background: #303030; border: none; border-radius: 2px; }
#combatSlider::handle:horizontal { width: 14px; margin: -5px 0; background: THEME_COLOR; border: 2px solid #111111; border-radius: 7px; }
#settingRow { background: #181818; border: 1px solid #242526; border-radius: 8px; min-height: 38px; }
#settingRow:hover { background: #181818; }
 #rowTitle { color: #ffffff; font-size: 10px; }
#rowSubtitle { color: #ffffff; font-size: 9px; }
#valueLabel { color: #ffffff; font-size: 10px; }
QComboBox, QSpinBox { background: #1a1a1a; border: 1px solid #2a2a2a; border-radius: 6px; color: #e8e8e8; padding: 4px 6px; font-size: 13px; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView { background: #181818; color: #ffffff; selection-background-color: #181818; }
QSlider::groove:horizontal { height: 3px; background: #181818; }
QSlider::sub-page:horizontal { background: #181818; }
QSlider::handle:horizontal { background: #ffffff; width: 9px; margin: -3px 0; border-radius: 5px; }
QCheckBox { spacing: 0; }
QCheckBox::indicator { width: 28px; height: 14px; border: none; border-radius: 7px; background: #181818; }
QCheckBox::indicator:checked { background: #181818; }
QCheckBox::indicator:checked:after { background: #ffffff; }
"""


def build_stylesheet(theme_color=DEFAULT_THEME_COLOR):
    return STYLESHEET.replace("THEME_COLOR", "palette(highlight)")
