import json
from pathlib import Path


SETTINGS_PATH = Path(__file__).resolve().parents[2] / "User Settings" / "config.json"
DEFAULT_SETTINGS = {
    "keybinds": {
        "softaim": "F3",
        "triggerbot": "F2",
        "recoil": "F1",
        "rapid_fire": "F4",
        "ui": "Ctrl",
    },
    "enabled": {
        "recoil": False,
        "auto_detect": False,
        "rapid_fire": False,
        "softaim": False,
        "triggerbot": False,
    },
    "softaim": {
        "fov": 100,
        "strength": 50,
        "aligned_size": 15,
        "smoothing": 50,
        "target_bone": "Head",
    },
    "triggerbot": {
        "delay": 1,
    },
    "visuals": {
        "outline_enabled": True,
        "outline_thickness": 3,
        "outline_color": "#ff4dc4",
        "fov_circle_enabled": False,
        "fov_circle_color": "#ff4dc4",
        "target_line_enabled": False,
        "target_line_color": "#ffffff",
    },
    "visual_detection": {
        "confidence_threshold": 0.50,
        "max_lost_frames": 3,
        "max_track_age_ms": 250,
        "max_detection_age_ms": 60,
    },
    "ui": {
        "theme_color": "#ff4dc4",
        "monitor_index": 0,
    },
}


def _merge_settings(saved):
    settings = {
        "keybinds": DEFAULT_SETTINGS["keybinds"].copy(),
        "enabled": DEFAULT_SETTINGS["enabled"].copy(),
        "softaim": DEFAULT_SETTINGS["softaim"].copy(),
        "triggerbot": DEFAULT_SETTINGS["triggerbot"].copy(),
        "visuals": DEFAULT_SETTINGS["visuals"].copy(),
        "visual_detection": DEFAULT_SETTINGS["visual_detection"].copy(),
        "ui": DEFAULT_SETTINGS["ui"].copy(),
    }
    if isinstance(saved, dict):
        if isinstance(saved.get("keybinds"), dict):
            settings["keybinds"].update(saved["keybinds"])
        if isinstance(saved.get("enabled"), dict):
            settings["enabled"].update(saved["enabled"])
        if isinstance(saved.get("softaim"), dict):
            settings["softaim"].update(saved["softaim"])
        if isinstance(saved.get("triggerbot"), dict):
            settings["triggerbot"].update(saved["triggerbot"])
        if isinstance(saved.get("visuals"), dict):
            settings["visuals"].update(saved["visuals"])
        if isinstance(saved.get("visual_detection"), dict):
            settings["visual_detection"].update(saved["visual_detection"])
        if isinstance(saved.get("ui"), dict):
            settings["ui"].update(saved["ui"])
    target_bone = settings["softaim"].get("target_bone", 1)
    if isinstance(target_bone, str):
        settings["softaim"]["target_bone"] = 1 if target_bone.lower() == "head" else 0
    else:
        settings["softaim"]["target_bone"] = 1 if int(target_bone) == 1 else 0
    if isinstance(saved, dict) and isinstance(saved.get("visuals"), dict):
        old_visuals = saved["visuals"]
        if "fov_enabled" in old_visuals and "fov_circle_enabled" not in old_visuals:
            settings["visuals"]["fov_circle_enabled"] = bool(old_visuals["fov_enabled"])
        if "fov_color" in old_visuals and "fov_circle_color" not in old_visuals:
            settings["visuals"]["fov_circle_color"] = old_visuals["fov_color"]
    return settings


def load_settings():
    try:
        with SETTINGS_PATH.open("r", encoding="utf-8") as file:
            settings = _merge_settings(json.load(file))
    except (OSError, json.JSONDecodeError):
        settings = _merge_settings({})
    save_settings(settings)
    return settings


def save_settings(settings):
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with SETTINGS_PATH.open("w", encoding="utf-8") as file:
        json.dump(_merge_settings(settings), file, indent=2)
        file.write("\n")
