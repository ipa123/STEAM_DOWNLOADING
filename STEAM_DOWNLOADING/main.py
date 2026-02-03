import os
import re
import time
import platform
from datetime import datetime

def get_steam_path_windows():
    import winreg

    candidates = [
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamExe"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    ]

    for root, key_path, value_name in candidates:
        try:
            with winreg.OpenKey(root, key_path) as k:
                val, _ = winreg.QueryValueEx(k, value_name)
                if not val:
                    continue
                val = str(val)
                if value_name.lower().endswith("exe") and val.lower().endswith("steam.exe"):
                    val = os.path.dirname(val)
                return os.path.normpath(val)
        except OSError:
            pass

    return None

def tail_text(path, max_bytes=600_000):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_bytes), os.SEEK_SET)
            data = f.read()
        return data.decode("utf-8", errors="ignore")
    except OSError:
        return ""

def parse_library_paths(steam_path):
    steamapps_main = os.path.join(steam_path, "steamapps")
    dirs = [steamapps_main]
    vdf_path = os.path.join(steamapps_main, "libraryfolders.vdf")
    try:
        with open(vdf_path, "r", encoding="utf-8", errors="ignore") as f:
            txt = f.read()
    except OSError:
        txt = ""

    for m in re.finditer(r'"\s*path\s*"\s*"([^"]+)"', txt, flags=re.IGNORECASE):
        p = m.group(1).replace("\\\\", "\\")
        dirs.append(os.path.join(p, "steamapps"))

# убираем дубли
    out, seen = [], set()
    for d in dirs:
        nd = os.path.normpath(d)
        if nd not in seen:
            seen.add(nd)
            out.append(nd)
    return out

def find_game_name(appid, steamapps_dirs):
    manifest_name = f"appmanifest_{appid}.acf"
    for steamapps in steamapps_dirs:
        manifest_path = os.path.join(steamapps, manifest_name)
        if os.path.isfile(manifest_path):
            try:
                with open(manifest_path, "r", encoding="utf-8", errors="ignore") as f:
                    txt = f.read()
                m = re.search(r'"\s*name\s*"\s*"([^"]+)"', txt, flags=re.IGNORECASE)
                if m:
                    return m.group(1).strip()
            except OSError:
                pass
    return None

def parse_status_and_rate(content_log_text):
    lines = content_log_text.splitlines()
#Ищем последнюю строку со скоростью и запоминаем индекс
    rate = None
    rate_value = None
    rate_idx = None
    rate_re = re.compile(
        r"Current download rate:\s*([0-9]+(?:[.,][0-9]+)?)\s*([A-Za-z/]+)",
        re.IGNORECASE
    )

    for idx in range(len(lines) - 1, -1, -1):
        m = rate_re.search(lines[idx])
        if m:
            num = m.group(1).replace(",", ".")
            unit = m.group(2)
            rate = f"{num} {unit}"
            try:
                rate_value = float(num)
            except ValueError:
                rate_value = None
            rate_idx = idx
            break

#Ищем AppID рядом чуть выше от строки скорости либо с конца
    appid = None
    start = rate_idx if rate_idx is not None else len(lines) - 1
    appid_re = re.compile(r"AppID\s+(\d+)", re.IGNORECASE)

    for i in range(start, max(-1, start - 2000), -1):
        m = appid_re.search(lines[i])
        if m:
            appid = m.group(1)
            break

#Определяем паузу если в последних строках есть Update Paused
    tail = lines[-800:] if len(lines) > 800 else lines
    paused = any("Update Paused" in l for l in tail)

#Статус
    if rate_value is not None and rate_value > 0.01:
        status = "DOWNLOADING"
    elif paused:
        status = "PAUSED"
    else:
        status = "NO_DOWNLOAD"

    return rate, appid, status


def main():
    if platform.system().lower() != "windows":
        print("Скрипт рассчитан на Windows (путь к Steam берём из реестра).")
        return

    steam_path = get_steam_path_windows()
    if not steam_path or not os.path.isdir(steam_path):
        print("Не нашёл Steam через реестр. Убедись, что Steam установлен и запускался хотя бы раз.")
        return

    content_log = os.path.join(steam_path, "logs", "content_log.txt")
    if not os.path.isfile(content_log):
        print(f"Не нашёл файл логов: {content_log}")
        print("Запусти Steam и начни скачивание/обновление игры — файл обычно появляется.")
        return

    steamapps_dirs = parse_library_paths(steam_path)

# 5 минут
    for i in range(5):
        text = tail_text(content_log)
        rate, appid, st = parse_status_and_rate(text)

        if appid:
            game = find_game_name(appid, steamapps_dirs) or f"AppID {appid}"
        else:
            game = "-"

        if st == "DOWNLOADING":
            st_ru = "СКАЧИВАЕТСЯ"
        elif st == "PAUSED":
            st_ru = "НА ПАУЗЕ"
        else:
            st_ru = "НЕТ АКТИВНЫХ ЗАГРУЗОК"

        rate_out = rate if rate else "нет данных"
        now = datetime.now().strftime("%H:%M:%S")
        print(f"[{now}] Игра: {game} | Статус: {st_ru} | Скорость: {rate_out}")

        if i < 4:
            time.sleep(10)

if __name__ == "__main__":
    main()
