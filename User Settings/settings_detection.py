import json
import sys
import time
from pathlib import Path


def find_r6_settings():
    base = Path.home() / "OneDrive" / "Documents" / "My Games" / "Rainbow Six - Siege"

    if not base.exists():
        raise FileNotFoundError(f"R6 settings folder not found: {base}")

    settings_files = list(base.glob("*/GameSettings.ini"))

    if not settings_files:
        raise FileNotFoundError("No GameSettings.ini files found.")

    # Most recently modified settings file
    settings_file = max(
        settings_files,
        key=lambda file: file.stat().st_mtime
    )

    account_id = settings_file.parent.name

    return settings_file, account_id


settings_labels = {
    "MouseYawSensitivity": "Horizontal",
    "MousePitchSensitivity": "Veritcal",
    "ADSMouseSensitivityGlobal": "Global Sensitivity",
    "ADSMouseUseSpecific": "Global Enabled",
    "ADSMouseSensitivity1x": "1x",
    "ADSMouseSensitivity2xHalf": "2.5x",
    "ADSMouseSensitivity4x": "3.5x",
    "XFactorAiming": "Mulitpler",
}

def read_game_settings(settings_file):
    settings = {}
    for line in settings_file.read_text(
        encoding="utf-8", errors="replace"
    ).splitlines():
        key, separator, raw_value = line.partition("=")
        label = settings_labels.get(key.strip())
        if label is None or not separator:
            continue
        value = raw_value.strip()
        try:
            value = float(value) if "." in value else int(value)
        except ValueError:
            pass
        settings[label] = value
    return settings


def write_user_settings(settings):
    user_settings_file = Path(__file__).with_name("user_settings.json")
    try:
        current_settings = json.loads(
            user_settings_file.read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError):
        current_settings = None
    if current_settings != settings:
        user_settings_file.write_text(
            json.dumps(settings, indent=2) + "\n",
            encoding="utf-8",
        )


def update_user_settings():
    settings_file, _account_id = find_r6_settings()
    settings = read_game_settings(settings_file)
    write_user_settings(settings)
    return settings


def watch_game_settings():
    last_source = None
    last_modified = None
    last_error = None
    while True:
        try:
            settings_file, _account_id = find_r6_settings()
            modified = settings_file.stat().st_mtime_ns
            if settings_file != last_source or modified != last_modified:
                settings = read_game_settings(settings_file)
                write_user_settings(settings)
                last_source = settings_file
                last_modified = modified
            last_error = None
        except FileNotFoundError as error:
            last_source = None
            last_modified = None
            message = str(error)
            if message != last_error:
                print(f"R6 settings monitor: {message}", flush=True)
                last_error = message
        time.sleep(1)


if __name__ == "__main__":
    if "--watch" in sys.argv:
        watch_game_settings()
    else:
        for value in update_user_settings().values():
            print(value)