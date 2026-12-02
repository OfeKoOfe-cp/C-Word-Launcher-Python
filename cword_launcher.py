# C-Word-Launcher-Python/cword_launcher.py
import glob
import json
import os
import random
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import traceback
import urllib.request
import winreg
import zipfile
from datetime import datetime

GITHUB_REPO = "OfeKoOfe-cp/C-Word-Launcher-Python"
BEPINEX_BUILDS_URL = "https://builds.bepinex.dev/projects/bepinex_be"
STEAM_APP_ID = "945360"

MOD_LOADER_ITEMS = {
    "bepinex",
    "dotnet",
    "corsaccosmetics",
    "winhttp.dll",
    "doorstop_config.ini",
    ".doorstop_version",
}

MOD_ROOT_MARKERS = {
    "bepinex",
    "dotnet",
    "winhttp.dll",
    "doorstop_config.ini",
    ".doorstop_version",
    "among us.exe",
}

IDLE_MEME_STATUSES = [
    "Czego chcesz?",
    "Klikaj i lecimy w kosmos, nie ma czasu",
    "Kto dziś jest impostorem? (pewnie ty)",
    "Wrzuć .zip obok .exe albo pobierz z GitHuba",
]


def get_launcher_dir() -> str:
    """Return directory containing the .exe (or .py when running from source)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


LAUNCHER_DIR = get_launcher_dir()
CONFIG_FILE = os.path.join(LAUNCHER_DIR, "launcher_config.json")
LOG_DIR = os.path.join(LAUNCHER_DIR, "Logs")


def log(msg: str) -> None:
    """Append a timestamped line to today's launcher log."""
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        path = os.path.join(LOG_DIR, f"{datetime.now().strftime('%Y-%m-%d')}.txt")
        ts = datetime.now().strftime("%H:%M:%S")
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
    except OSError:
        pass


def normalize_path(path: str) -> str:
    """Normalize and resolve a filesystem path for safe comparisons."""
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


def is_valid_game_folder(folder: str) -> bool:
    """Return True if folder exists and contains Among Us.exe."""
    if not folder or not os.path.isdir(folder):
        return False
    return os.path.isfile(os.path.join(folder, "Among Us.exe"))


def get_fixed_drives() -> list[str]:
    """Enumerate existing Windows drive roots (e.g. C:\\, D:\\)."""
    drives = []
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        root = f"{letter}:\\"
        if os.path.exists(root):
            drives.append(root)
    return drives


def parse_steam_library_folders(steam_root: str) -> list[str]:
    """Read Steam libraryfolders.vdf to discover all Steam library paths."""
    libs = [steam_root]
    vdf_path = os.path.join(steam_root, "steamapps", "libraryfolders.vdf")
    if not os.path.isfile(vdf_path):
        return libs
    try:
        with open(vdf_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        for match in re.finditer(r'"path"\s+"([^"]+)"', content):
            raw_path = match.group(1).replace("\\\\", "\\")
            if raw_path and os.path.isdir(raw_path):
                libs.append(raw_path)
    except OSError:
        pass
    return libs


def detect_among_us_installations() -> list[str]:
    """Auto-detect Among Us installations across Steam, Epic, MS Store, and drives."""
    candidates: list[str] = []

    steam_roots = []
    reg_queries = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
    ]
    for hive, subkey, value_name in reg_queries:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                val = winreg.QueryValueEx(key, value_name)[0]
                if val:
                    steam_roots.append(os.path.normpath(val))
        except OSError:
            pass

    for drive in get_fixed_drives():
        for rel in (
            r"Program Files (x86)\Steam",
            r"Program Files\Steam",
            r"Steam",
            r"Games\Steam",
            r"SteamLibrary",
        ):
            p = os.path.join(drive, rel)
            if os.path.isdir(p):
                steam_roots.append(p)

    for sroot in dict.fromkeys(steam_roots):
        for lib in parse_steam_library_folders(sroot):
            candidates.append(os.path.join(lib, "steamapps", "common", "Among Us"))
        candidates.append(os.path.join(sroot, "steamapps", "common", "Among Us"))

    mdir = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "Epic", "EpicGamesLauncher", "Data", "Manifests")
    if os.path.isdir(mdir):
        for item_path in glob.glob(os.path.join(mdir, "*.item")):
            try:
                with open(item_path, "r", encoding="utf-8", errors="ignore") as f:
                    data = json.load(f)
                name = (data.get("DisplayName") or data.get("AppName") or "").lower()
                loc = data.get("InstallLocation") or ""
                if "among us" in name and loc:
                    candidates.append(loc)
            except (OSError, json.JSONDecodeError):
                pass

    for drive in get_fixed_drives():
        for rel in (
            r"Program Files\Epic Games\AmongUs",
            r"Program Files (x86)\Epic Games\AmongUs",
            r"Epic Games\AmongUs",
            r"Games\AmongUs",
            r"Games\Among Us",
            r"XboxGames\Among Us\Content",
        ):
            candidates.append(os.path.join(drive, rel))

    found: list[str] = []
    seen_paths: set[str] = set()
    for path in candidates:
        if is_valid_game_folder(path):
            norm = normalize_path(path)
            if norm not in seen_paths:
                seen_paths.add(norm)
                found.append(os.path.normpath(path))

    return found


def detect_local_zips(directory: str = LAUNCHER_DIR) -> list[str]:
    """Find all .zip files in the launcher directory, sorted newest first."""
    zips = glob.glob(os.path.join(directory, "*.zip"))
    return sorted(zips, key=lambda p: os.path.getmtime(p), reverse=True)


def compute_zip_strip_prefix(names: list[str]) -> str:
    """Determine if all zip entries share a redundant wrapper directory to unwrap."""
    clean_entries = []
    for raw in names:
        if raw.endswith("/") or raw.endswith("\\"):
            continue
        norm = raw.replace("\\", "/").strip("/")
        if not norm:
            continue
        if norm.split("/")[0].lower() == "__macosx":
            continue
        clean_entries.append(norm)

    if not clean_entries:
        return ""

    prefix_parts: list[str] = []
    current = clean_entries
    while True:
        first_parts = {entry.split("/")[0] for entry in current}
        if len(first_parts) != 1:
            break
        sole = next(iter(first_parts))
        if sole.lower() in MOD_ROOT_MARKERS:
            break
        if any("/" not in entry for entry in current):
            break
        prefix_parts.append(sole)
        current = [entry[len(sole) + 1 :] for entry in current if "/" in entry]
        if not current:
            break

    return "/".join(prefix_parts)


def zip_contains_modloader(names: list[str], strip_prefix: str) -> bool:
    """Return True if the modpack zip ships its own BepInEx/Doorstop files."""
    prefix = f"{strip_prefix}/" if strip_prefix else ""
    for raw in names:
        norm = raw.replace("\\", "/").strip("/")
        if prefix:
            if not norm.startswith(prefix):
                continue
            norm = norm[len(prefix) :]
        if not norm:
            continue
        if norm.split("/")[0].lower() in {"bepinex", "winhttp.dll", "doorstop_config.ini"}:
            return True
    return False


def validate_destination_folder(dest: str, game_folder: str) -> tuple[bool, str]:
    """Ensure destination folder is separate from vanilla game, launcher dir, and roots."""
    if not dest or not dest.strip():
        return False, "Wybierz folder docelowy!"

    dest_norm = normalize_path(dest)
    game_norm = normalize_path(game_folder)
    launcher_norm = normalize_path(LAUNCHER_DIR)

    if dest_norm == game_norm:
        return False, "Folder z modami nie może być tym samym folderem co Among Us! Wybierz inny folder."

    if dest_norm == launcher_norm:
        return False, "Nie instaluj gry bezpośrednio do folderu z launcherem! Wybierz inny folder."

    _, tail = os.path.splitdrive(dest_norm)
    if tail in ("\\", "/", ""):
        return False, "Nie można zainstalować gry bezpośrednio na dysk główny!"

    if game_norm.startswith(dest_norm + os.sep) or launcher_norm.startswith(dest_norm + os.sep):
        return False, "Folder docelowy zawiera oryginalną grę albo launcher — wybierz inny folder!"

    for protected in (
        os.environ.get("USERPROFILE", ""),
        os.path.join(os.environ.get("USERPROFILE", ""), "Desktop"),
        os.path.join(os.environ.get("USERPROFILE", ""), "Downloads"),
        os.path.join(os.environ.get("USERPROFILE", ""), "Documents"),
        os.environ.get("WINDIR", r"C:\Windows"),
    ):
        if protected and dest_norm == normalize_path(protected):
            return False, "Ej no, nie rozwalaj folderu systemowego/użytkownika! Wybierz podfolder."

    return True, ""


def copy_vanilla_game(game_folder: str, modded_folder: str, skip_modloader: bool, progress_cb=None) -> int:
    """Copy base Among Us files from game_folder into modded_folder."""
    files_to_copy: list[tuple[str, str]] = []
    for root_dir, dirs, files in os.walk(game_folder):
        rel_root = os.path.relpath(root_dir, game_folder)
        if rel_root == "." and skip_modloader:
            dirs[:] = [d for d in dirs if d.lower() not in MOD_LOADER_ITEMS]
        for fname in files:
            if rel_root == "." and skip_modloader and fname.lower() in MOD_LOADER_ITEMS:
                continue
            src_file = os.path.join(root_dir, fname)
            rel_file = fname if rel_root == "." else os.path.join(rel_root, fname)
            files_to_copy.append((src_file, os.path.join(modded_folder, rel_file)))

    total = max(len(files_to_copy), 1)
    for idx, (src_file, dst_file) in enumerate(files_to_copy, 1):
        os.makedirs(os.path.dirname(dst_file), exist_ok=True)
        shutil.copy2(src_file, dst_file)
        if progress_cb and (idx % 10 == 0 or idx == total):
            progress_cb(10 + int((idx / total) * 45), f"Kopiuję grę, nie spierdalaj... ({idx}/{total})")

    return len(files_to_copy)


def extract_zip_to_folder(zip_path: str, modded_folder: str, progress_cb=None, start_pct: int = 55, end_pct: int = 98) -> tuple[int, str]:
    """Safely extract zip contents into modded_folder, unwrapping single wrapper dirs."""
    dest_real = os.path.realpath(modded_folder)
    with zipfile.ZipFile(zip_path, "r") as zf:
        all_names = zf.namelist()
        strip_prefix = compute_zip_strip_prefix(all_names)
        file_infos = [info for info in zf.infolist() if not info.is_dir()]
        prefix_slash = f"{strip_prefix}/" if strip_prefix else ""
        extracted_count = 0
        total = max(len(file_infos), 1)

        for idx, info in enumerate(file_infos, 1):
            norm = info.filename.replace("\\", "/").strip("/")
            if not norm or norm.split("/")[0].lower() == "__macosx":
                continue
            if prefix_slash:
                if not norm.startswith(prefix_slash):
                    continue
                rel_member = norm[len(prefix_slash) :]
            else:
                rel_member = norm

            rel_member = rel_member.strip("/")
            if not rel_member:
                continue

            parts = [p for p in rel_member.split("/") if p not in ("", ".")]
            if any(p == ".." for p in parts) or (parts and ":" in parts[0]):
                raise ValueError(f"Niebezpieczna ścieżka w archiwum: {info.filename}")

            out_path = os.path.realpath(os.path.join(dest_real, *parts))
            if not out_path.startswith(dest_real + os.sep) and out_path != dest_real:
                raise ValueError(f"Nieprawidłowa ścieżka wypakowania: {info.filename}")

            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            with zf.open(info, "r") as src_stream, open(out_path, "wb") as dst_stream:
                shutil.copyfileobj(src_stream, dst_stream, length=1024 * 128)
            extracted_count += 1

            if progress_cb and (idx % 5 == 0 or idx == total):
                pct = start_pct + int((idx / total) * (end_pct - start_pct))
                progress_cb(pct, f"Wypakowuję... ({idx}/{total})")

    return extracted_count, strip_prefix


def ensure_steam_appid(game_folder: str, modded_folder: str) -> bool:
    """Write steam_appid.txt for Steam installs so launching outside Steam stays in modded_folder."""
    is_steam = (
        os.path.isfile(os.path.join(modded_folder, "Among Us_Data", "Plugins", "x86_64", "steam_api64.dll"))
        and not os.path.isdir(os.path.join(game_folder, ".egstore"))
    )
    if is_steam:
        appid_path = os.path.join(modded_folder, "steam_appid.txt")
        if not os.path.exists(appid_path):
            with open(appid_path, "w", encoding="ascii") as f:
                f.write(STEAM_APP_ID)
    return is_steam


def clear_directory(folder: str) -> None:
    """Remove all files and subdirectories inside folder."""
    for item in os.listdir(folder):
        target = os.path.join(folder, item)
        if os.path.isdir(target):
            shutil.rmtree(target)
        else:
            os.remove(target)


def install_modpack(game_folder: str, zip_path: str, modded_folder: str, progress_cb=None) -> dict:
    """Clean modded_folder, copy vanilla Among Us, and extract modpack zip."""
    if not is_valid_game_folder(game_folder):
        raise FileNotFoundError("Nie znaleziono Among Us.exe w wybranym folderze gry.")
    if not os.path.isfile(zip_path):
        raise FileNotFoundError(f"Brak pliku paczki: {zip_path}")

    ok, err = validate_destination_folder(modded_folder, game_folder)
    if not ok:
        raise ValueError(err)

    def report(pct: int, msg: str) -> None:
        if progress_cb:
            progress_cb(pct, msg)

    report(2, "Sprawdzam paczkę .zip...")
    with zipfile.ZipFile(zip_path, "r") as zf:
        all_names = zf.namelist()
        strip_prefix = compute_zip_strip_prefix(all_names)
        replaces_modloader = zip_contains_modloader(all_names, strip_prefix)

    os.makedirs(modded_folder, exist_ok=True)
    report(5, "Czyszczę folder docelowy...")
    clear_directory(modded_folder)

    copied = copy_vanilla_game(game_folder, modded_folder, skip_modloader=replaces_modloader, progress_cb=progress_cb)
    extracted, strip_prefix = extract_zip_to_folder(zip_path, modded_folder, progress_cb=progress_cb)
    steam_appid = ensure_steam_appid(game_folder, modded_folder)

    report(100, "Gotowe, nie pierdol!")
    return {
        "copied_files": copied,
        "extracted_files": extracted,
        "strip_prefix": strip_prefix,
        "steam_appid_written": steam_appid,
    }


def fetch_latest_bepinex_url() -> tuple[str, str]:
    """Fetch the latest BepInEx-Unity.IL2CPP-win-x64 zip URL and filename from builds.bepinex.dev."""
    ctx = ssl.create_default_context()
    req = urllib.request.Request(BEPINEX_BUILDS_URL, headers={"User-Agent": "C-Word-Launcher"})
    with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
        html = resp.read().decode("utf-8", errors="ignore")
    matches = re.findall(r'href=["\']([^"\']*BepInEx-Unity\.IL2CPP-win-x64[^"\']*\.zip)["\']', html)
    if not matches:
        raise RuntimeError("Nie znaleziono paczki BepInEx IL2CPP x64 na builds.bepinex.dev")
    rel_url = matches[0]
    full_url = rel_url if rel_url.startswith("http") else f"https://builds.bepinex.dev{rel_url}"
    filename = os.path.basename(rel_url).replace("%2B", "+")
    return full_url, filename


def download_file(url: str, dest_path: str, progress_cb=None, label: str = "Pobieranie") -> int:
    """Download url to dest_path with optional progress callback."""
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": "C-Word-Launcher"})
    with urllib.request.urlopen(req, context=ctx, timeout=120) as resp:
        total = int(resp.headers.get("Content-Length", 0))
        written = 0
        with open(dest_path, "wb") as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                written += len(chunk)
                if progress_cb and total:
                    pct = int((written / total) * 100)
                    mb = written / (1024 * 1024)
                    progress_cb(pct, f"{label}... {pct}% ({mb:.1f} MB)")
    return written


def install_clean_bepinex(game_folder: str, modded_folder: str, progress_cb=None) -> dict:
    """Install clean BepInEx IL2CPP x64 into modded_folder (copying vanilla game if missing)."""
    if not is_valid_game_folder(game_folder):
        raise FileNotFoundError("Nie znaleziono Among Us.exe w wybranym folderze gry.")

    ok, err = validate_destination_folder(modded_folder, game_folder)
    if not ok:
        raise ValueError(err)

    def report(pct: int, msg: str) -> None:
        if progress_cb:
            progress_cb(pct, msg)

    report(2, "Szukam najnowszego BepInEx IL2CPP...")
    url, filename = fetch_latest_bepinex_url()

    os.makedirs(modded_folder, exist_ok=True)
    copied = 0
    if not is_valid_game_folder(modded_folder):
        copied = copy_vanilla_game(game_folder, modded_folder, skip_modloader=True, progress_cb=progress_cb)

    tmp_dir = tempfile.mkdtemp(prefix="cword_bepinex_")
    try:
        zip_path = os.path.join(tmp_dir, filename)
        download_file(
            url,
            zip_path,
            progress_cb=lambda p, m: report(55 + int(p * 0.25), m),
            label="Pobieranie BepInEx",
        )
        extracted, _ = extract_zip_to_folder(
            zip_path,
            modded_folder,
            progress_cb=progress_cb,
            start_pct=80,
            end_pct=98,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    for sub in ("plugins", "config", "patchers"):
        os.makedirs(os.path.join(modded_folder, "BepInEx", sub), exist_ok=True)

    ensure_steam_appid(game_folder, modded_folder)
    report(100, "BepInEx zainstalowany!")
    return {"bepinex_file": filename, "copied_files": copied, "extracted_files": extracted}


class CWordLauncher:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("C-Word Launcher")
        self.root.geometry("760x510")
        self.root.resizable(False, False)

        self.bg_color = "#1e1e2e"
        self.fg_color = "#cdd6f4"
        self.accent_color = "#89b4fa"
        self.button_color = "#313244"
        self.button_hover = "#45475a"
        self.success_color = "#a6e3a1"
        self.error_color = "#f38ba8"
        self.subtle_color = "#6c7086"
        self.section_bg = "#181825"

        self.root.configure(bg=self.bg_color)

        log("=== C-Word Launcher uruchomiony ===")
        self.config = self.load_config()
        self.detected_games: list[str] = []
        self.detected_zips: list[str] = []
        self.github_assets: dict[str, dict] = {}
        self.zip_display_map: dict[str, str] = {}
        self.close_after_launch = tk.BooleanVar(value=bool(self.config.get("close_after_launch", False)))
        self.busy = False

        self.setup_ui()
        self.detect_among_us(silent=True)
        self.refresh_zips(silent=True)
        self.fetch_github_mods()
        self.update_ui_state()
        log(f"Launcher uruchomiony: dir={LAUNCHER_DIR}")

    def load_config(self) -> dict:
        default_cfg = {
            "game_folder": "",
            "mod_file": "",
            "modded_folder": os.path.join(LAUNCHER_DIR, "Among Us Modded"),
            "installed": False,
            "mod_version": "",
            "close_after_launch": False,
        }
        if os.path.isfile(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    default_cfg.update(loaded)
            except (OSError, json.JSONDecodeError):
                pass
        return default_cfg

    def save_config(self) -> None:
        try:
            self.config["close_after_launch"] = bool(self.close_after_launch.get())
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=2, ensure_ascii=False)
        except OSError as e:
            log(f"Błąd zapisu configu: {e}")

    def setup_ui(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Dark.TCombobox",
            fieldbackground=self.button_color,
            background=self.button_color,
            foreground=self.fg_color,
            arrowcolor=self.accent_color,
            borderwidth=0,
        )
        style.configure(
            "Meme.Horizontal.TProgressbar",
            troughcolor=self.section_bg,
            background=self.accent_color,
            borderwidth=0,
        )

        self.main_frame = tk.Frame(self.root, bg=self.bg_color, padx=28, pady=18)
        self.main_frame.pack(fill=tk.BOTH, expand=True)

        header_frame = tk.Frame(self.main_frame, bg=self.bg_color)
        header_frame.pack(fill=tk.X, pady=(0, 14))

        tk.Label(
            header_frame,
            text="C-WORD LAUNCHER",
            font=("Segoe UI", 22, "bold"),
            fg=self.accent_color,
            bg=self.bg_color,
        ).pack(side=tk.LEFT)

        # --- Sekcja 1: Gra ---
        game_section = tk.LabelFrame(
            self.main_frame,
            text="Gra",
            font=("Segoe UI", 10, "bold"),
            fg=self.fg_color,
            bg=self.section_bg,
            padx=12,
            pady=12,
            relief=tk.FLAT,
            bd=0,
        )
        game_section.pack(fill=tk.X, pady=(0, 10))

        game_row = tk.Frame(game_section, bg=self.section_bg)
        game_row.pack(fill=tk.X)

        tk.Label(
            game_row,
            text="Folder Among Us:",
            font=("Segoe UI", 10),
            fg=self.fg_color,
            bg=self.section_bg,
            width=16,
            anchor=tk.W,
        ).pack(side=tk.LEFT)

        self.game_folder_var = tk.StringVar(value=self.config.get("game_folder", ""))
        self.game_folder_combo = ttk.Combobox(
            game_row,
            textvariable=self.game_folder_var,
            values=[],
            state="normal",
            font=("Segoe UI", 9),
            style="Dark.TCombobox",
        )
        self.game_folder_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 6))
        self.game_folder_combo.bind("<<ComboboxSelected>>", self.on_game_folder_changed)
        self.game_folder_combo.bind("<KeyRelease>", self.on_game_folder_changed)

        self._make_small_btn(game_row, "...", self.browse_game_folder).pack(side=tk.LEFT, padx=(0, 4))
        self._make_small_btn(game_row, "Wykryj", self.on_detect_clicked, accent=True).pack(side=tk.LEFT)

        # --- Sekcja 2: Paczka modów ---
        mod_section = tk.LabelFrame(
            self.main_frame,
            text="Paczka modów",
            font=("Segoe UI", 10, "bold"),
            fg=self.fg_color,
            bg=self.section_bg,
            padx=12,
            pady=12,
            relief=tk.FLAT,
            bd=0,
        )
        mod_section.pack(fill=tk.X, pady=(0, 10))

        mod_row = tk.Frame(mod_section, bg=self.section_bg)
        mod_row.pack(fill=tk.X)

        tk.Label(
            mod_row,
            text="Wybierz paczkę:",
            font=("Segoe UI", 10),
            fg=self.fg_color,
            bg=self.section_bg,
            width=16,
            anchor=tk.W,
        ).pack(side=tk.LEFT)

        self.zip_display_var = tk.StringVar(value="")
        self.mod_dropdown = ttk.Combobox(
            mod_row,
            textvariable=self.zip_display_var,
            values=[],
            state="readonly",
            font=("Segoe UI", 9),
            style="Dark.TCombobox",
        )
        self.mod_dropdown.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 6))
        self.mod_dropdown.bind("<<ComboboxSelected>>", self.on_zip_selected)

        self._make_small_btn(mod_row, "...", self.browse_zip_file).pack(side=tk.LEFT, padx=(0, 4))
        self._make_small_btn(mod_row, "Odśwież", self.refresh_all_mods).pack(side=tk.LEFT, padx=(0, 4))
        self._make_small_btn(mod_row, "Pobierz z GitHub", self.download_from_github, accent=True).pack(side=tk.LEFT)

        # --- Sekcja 3: Folder docelowy ---
        dest_section = tk.LabelFrame(
            self.main_frame,
            text="Folder docelowy",
            font=("Segoe UI", 10, "bold"),
            fg=self.fg_color,
            bg=self.section_bg,
            padx=12,
            pady=12,
            relief=tk.FLAT,
            bd=0,
        )
        dest_section.pack(fill=tk.X, pady=(0, 14))

        dest_row = tk.Frame(dest_section, bg=self.section_bg)
        dest_row.pack(fill=tk.X)

        tk.Label(
            dest_row,
            text="Zainstaluj do:",
            font=("Segoe UI", 10),
            fg=self.fg_color,
            bg=self.section_bg,
            width=16,
            anchor=tk.W,
        ).pack(side=tk.LEFT)

        self.modded_folder_var = tk.StringVar(value=self.config.get("modded_folder", ""))
        dest_entry = tk.Entry(
            dest_row,
            textvariable=self.modded_folder_var,
            font=("Segoe UI", 9),
            bg=self.button_color,
            fg=self.fg_color,
            relief=tk.FLAT,
            insertbackground=self.fg_color,
        )
        dest_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 6), ipady=3)
        dest_entry.bind("<KeyRelease>", self.on_modded_folder_changed)

        self._make_small_btn(dest_row, "...", self.browse_modded_folder).pack(side=tk.LEFT, padx=(0, 4))
        self._make_small_btn(dest_row, "Otwórz", self.open_modded_folder).pack(side=tk.LEFT)

        # --- Status + Progress ---
        self.status_var = tk.StringVar(value=random.choice(IDLE_MEME_STATUSES))
        self.status_label = tk.Label(
            self.main_frame,
            textvariable=self.status_var,
            font=("Segoe UI", 10, "bold"),
            fg=self.fg_color,
            bg=self.bg_color,
        )
        self.status_label.pack(pady=(2, 6))

        self.progress_frame = tk.Frame(self.main_frame, bg=self.bg_color)
        self.progress = ttk.Progressbar(
            self.progress_frame,
            mode="determinate",
            length=660,
            style="Meme.Horizontal.TProgressbar",
        )
        self.progress.pack()
        self.progress_label = tk.Label(
            self.progress_frame,
            text="",
            font=("Segoe UI", 9),
            fg=self.subtle_color,
            bg=self.bg_color,
        )
        self.progress_label.pack(pady=(3, 0))

        # --- Przyciski główne ---
        buttons_frame = tk.Frame(self.main_frame, bg=self.bg_color)
        buttons_frame.pack(pady=(10, 8))

        self.install_btn = tk.Button(
            buttons_frame,
            text="ZAINSTALUJ MODY",
            font=("Segoe UI", 10, "bold"),
            bg=self.accent_color,
            fg=self.bg_color,
            relief=tk.FLAT,
            activebackground=self.button_hover,
            activeforeground=self.fg_color,
            command=self.install_mods,
            padx=16,
            pady=10,
            cursor="hand2",
        )
        self.install_btn.pack(side=tk.LEFT, padx=6)

        self.bepinex_btn = tk.Button(
            buttons_frame,
            text="ZAINSTALUJ BEPINEX",
            font=("Segoe UI", 10, "bold"),
            bg=self.button_color,
            fg=self.fg_color,
            relief=tk.FLAT,
            activebackground=self.button_hover,
            activeforeground=self.fg_color,
            command=self.install_bepinex,
            padx=16,
            pady=10,
            cursor="hand2",
        )
        self.bepinex_btn.pack(side=tk.LEFT, padx=6)

        self.launch_btn = tk.Button(
            buttons_frame,
            text="URUCHOM GRĘ",
            font=("Segoe UI", 10, "bold"),
            bg=self.success_color,
            fg=self.bg_color,
            relief=tk.FLAT,
            activebackground=self.button_hover,
            activeforeground=self.fg_color,
            command=self.launch_game,
            padx=18,
            pady=10,
            cursor="hand2",
        )
        self.launch_btn.pack(side=tk.LEFT, padx=6)

        close_cb = tk.Checkbutton(
            self.main_frame,
            text="Zamknij launcher po starcie gry",
            variable=self.close_after_launch,
            command=self.save_config,
            font=("Segoe UI", 9),
            fg=self.subtle_color,
            bg=self.bg_color,
            selectcolor=self.bg_color,
            activebackground=self.bg_color,
            activeforeground=self.fg_color,
        )
        close_cb.pack(pady=(2, 0))

        tk.Label(
            self.root,
            text="By OfeKoOfe-cp",
            font=("Segoe UI", 9),
            fg=self.subtle_color,
            bg=self.bg_color,
        ).place(relx=1.0, rely=1.0, anchor=tk.SE, x=-10, y=-10)

    def _make_small_btn(self, parent, text: str, command, accent: bool = False) -> tk.Button:
        bg = self.accent_color if accent else self.button_color
        fg = self.bg_color if accent else self.fg_color
        return tk.Button(
            parent,
            text=text,
            font=("Segoe UI", 9, "bold" if accent else "normal"),
            bg=bg,
            fg=fg,
            relief=tk.FLAT,
            activebackground=self.button_hover,
            activeforeground=self.fg_color,
            command=command,
            padx=8,
            pady=2,
            cursor="hand2",
        )

    def detect_among_us(self, silent: bool = False) -> None:
        self.detected_games = detect_among_us_installations()
        self.game_folder_combo["values"] = self.detected_games

        current = self.game_folder_var.get().strip()
        if is_valid_game_folder(current):
            self.config["game_folder"] = current
            self.save_config()
        elif self.detected_games:
            self.game_folder_var.set(self.detected_games[0])
            self.config["game_folder"] = self.detected_games[0]
            self.save_config()
            log(f"Auto-wykryto grę: {self.detected_games[0]}")
        elif not silent:
            messagebox.showinfo("Nie znaleziono", "Nie znalazłem gry, wskaż folder ręcznie, ślepy jesteś?")

    def on_detect_clicked(self) -> None:
        self.detect_among_us(silent=False)
        if len(self.detected_games) == 1:
            self.status_var.set(f"Znalazłem grę: {self.detected_games[0]}")
        elif len(self.detected_games) > 1:
            self.status_var.set(f"Znaleziono {len(self.detected_games)} instalacje: wybierz z listy")

    def on_game_folder_changed(self, event=None) -> None:
        self.config["game_folder"] = self.game_folder_var.get().strip()
        self.save_config()

    def fetch_github_mods(self) -> None:
        threading.Thread(target=self._fetch_github_mods_thread, daemon=True).start()

    def _fetch_github_mods_thread(self) -> None:
        try:
            ctx = ssl.create_default_context()
            url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
            req = urllib.request.Request(url, headers={"User-Agent": "C-Word-Launcher"})
            with urllib.request.urlopen(req, context=ctx, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            assets = {}
            for asset in data.get("assets", []):
                name = asset.get("name", "")
                if name.lower().endswith(".zip"):
                    assets[name] = asset
            self.github_assets = assets
            self.root.after(0, lambda: self.refresh_zips(silent=True))
        except Exception as e:
            log(f"GitHub release check info: {e}")

    def refresh_all_mods(self) -> None:
        self.refresh_zips(silent=False)
        self.fetch_github_mods()

    def refresh_zips(self, silent: bool = False) -> None:
        self.detected_zips = detect_local_zips(LAUNCHER_DIR)
        self.zip_display_map.clear()

        display_values: list[str] = []
        local_basenames: set[str] = set()
        for zp in self.detected_zips:
            name = os.path.basename(zp)
            local_basenames.add(name)
            self.zip_display_map[name] = zp
            display_values.append(name)

        saved_mod = self.config.get("mod_file", "")
        if (
            saved_mod
            and not saved_mod.startswith("github://")
            and os.path.isfile(saved_mod)
            and normalize_path(os.path.dirname(saved_mod)) != normalize_path(LAUNCHER_DIR)
        ):
            lbl = os.path.basename(saved_mod)
            if lbl not in self.zip_display_map:
                self.zip_display_map[lbl] = saved_mod
                display_values.append(lbl)

        for gname in self.github_assets:
            lbl = f"[GitHub] {gname}"
            self.zip_display_map[lbl] = f"github://{gname}"
            display_values.append(lbl)

        self.mod_dropdown["values"] = display_values

        selected_label = ""
        if saved_mod:
            if saved_mod.startswith("github://"):
                gname = saved_mod.replace("github://", "", 1)
                candidate = f"[GitHub] {gname}"
                if candidate in self.zip_display_map:
                    selected_label = candidate
            elif os.path.isfile(saved_mod):
                for lbl, path in self.zip_display_map.items():
                    if not path.startswith("github://") and normalize_path(path) == normalize_path(saved_mod):
                        selected_label = lbl
                        break

        if not selected_label and display_values:
            selected_label = display_values[0]
            self.config["mod_file"] = self.zip_display_map[selected_label]
            self.save_config()

        if selected_label:
            self.zip_display_var.set(selected_label)
        else:
            self.zip_display_var.set("Brak lokalnych paczek")
            if not silent:
                self.status_var.set("Brak paczek .zip obok .exe :<")

    def on_zip_selected(self, event=None) -> None:
        lbl = self.zip_display_var.get()
        val = self.zip_display_map.get(lbl, "")
        if val:
            self.config["mod_file"] = val
            self.save_config()

    def browse_game_folder(self) -> None:
        folder = filedialog.askdirectory(title="Wybierz folder gry Among Us")
        if folder:
            self.game_folder_var.set(os.path.normpath(folder))
            self.on_game_folder_changed()
            log(f"Ręcznie wybrany folder gry: {folder}")

    def browse_zip_file(self) -> None:
        file_path = filedialog.askopenfilename(
            title="Wybierz paczkę modów (.zip)",
            initialdir=LAUNCHER_DIR,
            filetypes=[("Archiwa ZIP", "*.zip"), ("Wszystkie pliki", "*.*")],
        )
        if file_path:
            self.config["mod_file"] = os.path.normpath(file_path)
            self.save_config()
            self.refresh_zips(silent=True)
            log(f"Ręcznie wybrana paczka: {file_path}")

    def browse_modded_folder(self) -> None:
        folder = filedialog.askdirectory(title="Wybierz folder dla zmodyfikowanej gry")
        if folder:
            self.modded_folder_var.set(os.path.normpath(folder))
            self.on_modded_folder_changed()

    def on_modded_folder_changed(self, event=None) -> None:
        self.config["modded_folder"] = self.modded_folder_var.get().strip()
        self.save_config()
        self.update_ui_state()

    def open_modded_folder(self) -> None:
        folder = self.modded_folder_var.get().strip()
        if folder and os.path.isdir(folder):
            os.startfile(folder)
        else:
            messagebox.showinfo("Brak folderu", "Ten folder jeszcze nie istnieje!")

    def update_ui_state(self) -> None:
        modded_folder = self.modded_folder_var.get().strip()
        has_modded = is_valid_game_folder(modded_folder) and os.path.isdir(os.path.join(modded_folder, "BepInEx"))
        installed_flag = bool(self.config.get("installed", False)) and has_modded

        if installed_flag:
            self.install_btn.config(text="AKTUALIZUJ MODY")
            if not self.busy:
                self.status_var.set("Mody sa, wlacz gre synek")
                self.status_label.config(fg=self.success_color)
        else:
            self.install_btn.config(text="ZAINSTALUJ MODY")
            if not self.busy:
                self.status_var.set("Nima modow :<")
                self.status_label.config(fg=self.fg_color)

    def show_progress(self, value: int = 0, text: str = "") -> None:
        if not self.progress_frame.winfo_ismapped():
            self.progress_frame.pack(fill=tk.X, pady=(0, 6), before=self.install_btn.master)
        self.progress["value"] = value
        self.progress_label.config(text=text)

    def hide_progress(self) -> None:
        if self.progress_frame.winfo_ismapped():
            self.progress_frame.pack_forget()
        self.progress["value"] = 0
        self.progress_label.config(text="")

    def set_busy(self, is_busy: bool) -> None:
        self.busy = is_busy
        state = tk.DISABLED if is_busy else tk.NORMAL
        self.install_btn.config(state=state)
        self.bepinex_btn.config(state=state)
        self.launch_btn.config(state=state)

    def download_from_github(self) -> None:
        mod_file = self.config.get("mod_file", "")
        if not mod_file.startswith("github://"):
            if self.github_assets:
                first_name = next(iter(self.github_assets))
                mod_name = first_name
            else:
                messagebox.showerror("Brak", "Brak paczek .zip w najnowszym release na GitHubie")
                return
        else:
            mod_name = mod_file.replace("github://", "", 1)

        asset = self.github_assets.get(mod_name)
        if not asset:
            messagebox.showerror("Brak", f"Nie znaleziono {mod_name} w release")
            return

        self.set_busy(True)
        self.status_label.config(fg=self.accent_color)
        self.status_var.set(f"Pobieranie {mod_name}...")
        self.show_progress(0, f"Pobieranie {mod_name}...")
        threading.Thread(target=self._download_github_thread, args=(asset,), daemon=True).start()

    def _download_github_thread(self, asset: dict) -> None:
        try:
            mod_name = asset["name"]
            save_path = os.path.join(LAUNCHER_DIR, mod_name)
            written = download_file(
                asset["browser_download_url"],
                save_path,
                progress_cb=lambda p, m: self.root.after(0, lambda v=p, msg=m: self.show_progress(v, msg)),
                label=mod_name,
            )
            log(f"Pobrano z GitHub: {mod_name} ({written} bytes)")
            self.config["mod_file"] = save_path
            self.save_config()
            self.root.after(0, lambda: self._download_done(mod_name))
        except Exception as exc:
            tb = traceback.format_exc()
            log(f"Błąd pobierania z GitHub: {tb}")
            self.root.after(0, lambda e=str(exc): self._action_failed(f"Nie udało się pobrać:\n{e}"))

    def _download_done(self, mod_name: str) -> None:
        self.set_busy(False)
        self.hide_progress()
        self.refresh_zips(silent=True)
        self.status_var.set(f"Paczka pobrana: {mod_name}")
        self.status_label.config(fg=self.success_color)
        messagebox.showinfo("Sukces", "Paczka pobrana i gotowa do instalacji")

    def _confirm_destination_if_needed(self, modded_folder: str) -> bool:
        if os.path.isdir(modded_folder):
            existing = os.listdir(modded_folder)
            looks_like_game = os.path.isfile(os.path.join(modded_folder, "Among Us.exe"))
            if existing and not looks_like_game:
                return messagebox.askyesno(
                    "Uwaga!",
                    f"Folder:\n{modded_folder}\nnie jest pusty.\n\nWyczyścić wszystko przed instalacją?",
                )
        return True

    def install_mods(self) -> None:
        game_folder = self.game_folder_var.get().strip()
        mod_file = self.config.get("mod_file", "").strip()
        modded_folder = self.modded_folder_var.get().strip()

        if not game_folder or not mod_file or not modded_folder:
            messagebox.showerror("Ej no kurwa", "Wypełnij wszystko, nie pierdol!")
            return

        if not is_valid_game_folder(game_folder):
            messagebox.showerror("Ej no kurwa", "Gdzie ta gra? Folder nie istnieje, debilu!")
            return

        ok, err = validate_destination_folder(modded_folder, game_folder)
        if not ok:
            messagebox.showerror("Ej no kurwa", err)
            return

        if not mod_file.startswith("github://") and not os.path.isfile(mod_file):
            messagebox.showerror("Brak paczki", "Nie ma wybranego pliku .zip!")
            return

        if not self._confirm_destination_if_needed(modded_folder):
            return

        self.set_busy(True)
        self.status_label.config(fg=self.accent_color)
        self.status_var.set("Robota wre, nie pierdol...")
        self.show_progress(0, "Przygotowywanie...")
        log(f"Instalacja modów: src={game_folder}, mod={mod_file}, dst={modded_folder}")

        threading.Thread(
            target=self._install_mods_thread,
            args=(game_folder, mod_file, modded_folder),
            daemon=True,
        ).start()

    def _install_mods_thread(self, game_folder: str, mod_file: str, modded_folder: str) -> None:
        try:
            def on_progress(pct: int, msg: str) -> None:
                self.root.after(0, lambda v=pct, m=msg: self.show_progress(v, m))

            actual_zip = mod_file
            if mod_file.startswith("github://"):
                mod_name = mod_file.replace("github://", "", 1)
                local_path = os.path.join(LAUNCHER_DIR, mod_name)
                if not os.path.isfile(local_path):
                    asset = self.github_assets.get(mod_name)
                    if not asset:
                        raise FileNotFoundError(f"Nie znaleziono {mod_name} w release na GitHubie")
                    download_file(
                        asset["browser_download_url"],
                        local_path,
                        progress_cb=lambda p, m: on_progress(int(p * 0.2), m),
                        label=mod_name,
                    )
                actual_zip = local_path

            stats = install_modpack(game_folder, actual_zip, modded_folder, progress_cb=on_progress)
            self.config["installed"] = True
            self.config["mod_version"] = os.path.basename(actual_zip)
            self.config["game_folder"] = game_folder
            self.config["modded_folder"] = modded_folder
            self.config["mod_file"] = actual_zip
            self.save_config()
            log(f"Instalacja OK: {stats}")
            self.root.after(0, self._install_done)
        except Exception as exc:
            tb = traceback.format_exc()
            log(f"Błąd instalacji: {tb}")
            self.root.after(0, lambda e=str(exc): self._action_failed(f"Coś się spierdoliło: {e}"))

    def install_bepinex(self) -> None:
        game_folder = self.game_folder_var.get().strip()
        modded_folder = self.modded_folder_var.get().strip()

        if not is_valid_game_folder(game_folder):
            messagebox.showerror("Ej no kurwa", "Gdzie ta gra? Wskaż folder Among Us!")
            return

        ok, err = validate_destination_folder(modded_folder, game_folder)
        if not ok:
            messagebox.showerror("Ej no kurwa", err)
            return

        if not is_valid_game_folder(modded_folder) and not self._confirm_destination_if_needed(modded_folder):
            return

        self.set_busy(True)
        self.status_label.config(fg=self.accent_color)
        self.status_var.set("Instaluję czystego BepInExa...")
        self.show_progress(0, "Szukam BepInEx...")
        log(f"Instalacja BepInEx: src={game_folder}, dst={modded_folder}")

        threading.Thread(
            target=self._install_bepinex_thread,
            args=(game_folder, modded_folder),
            daemon=True,
        ).start()

    def _install_bepinex_thread(self, game_folder: str, modded_folder: str) -> None:
        try:
            def on_progress(pct: int, msg: str) -> None:
                self.root.after(0, lambda v=pct, m=msg: self.show_progress(v, m))

            stats = install_clean_bepinex(game_folder, modded_folder, progress_cb=on_progress)
            self.config["installed"] = True
            self.config["mod_version"] = stats["bepinex_file"]
            self.config["game_folder"] = game_folder
            self.config["modded_folder"] = modded_folder
            self.save_config()
            log(f"BepInEx OK: {stats}")
            self.root.after(0, lambda f=stats["bepinex_file"]: self._bepinex_done(f))
        except Exception as exc:
            tb = traceback.format_exc()
            log(f"Błąd instalacji BepInEx: {tb}")
            self.root.after(0, lambda e=str(exc): self._action_failed(f"BepInEx się wywalił: {e}"))

    def _install_done(self) -> None:
        self.set_busy(False)
        self.hide_progress()
        self.refresh_zips(silent=True)
        self.update_ui_state()
        self.status_var.set("Gotowe, nie pierdol!")
        self.status_label.config(fg=self.success_color)
        messagebox.showinfo("Sukces", "Mody zainstalowane, dawaj synek")

    def _bepinex_done(self, filename: str) -> None:
        self.set_busy(False)
        self.hide_progress()
        self.update_ui_state()
        self.status_var.set("BepInEx siedzi, wrzucaj .dllki albo odpalaj!")
        self.status_label.config(fg=self.success_color)
        messagebox.showinfo("Sukces", f"Zainstalowano czystego BepInExa:\n{filename}")

    def _action_failed(self, msg: str) -> None:
        self.set_busy(False)
        self.hide_progress()
        self.status_var.set("Coś się spierdoliło, kurczaczki pieczone!")
        self.status_label.config(fg=self.error_color)
        messagebox.showerror("Ej no", msg)

    def launch_game(self) -> None:
        modded_folder = self.modded_folder_var.get().strip()
        if not modded_folder or not os.path.isdir(modded_folder):
            messagebox.showerror("Ej no", "Gdzie folder z modami?")
            return

        exe_path = os.path.join(modded_folder, "Among Us.exe")
        if not os.path.isfile(exe_path):
            messagebox.showerror("Ej no", "Gdzie exe od gry?")
            return

        killed = False
        for proc in ("Among Us.exe", "Among Us_x64.exe"):
            try:
                out = subprocess.check_output(
                    ["tasklist", "/fi", f"IMAGENAME eq {proc}", "/fo", "csv"],
                    text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                if proc.lower() in out.lower():
                    subprocess.run(
                        ["taskkill", "/f", "/im", proc],
                        capture_output=True,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                    killed = True
            except OSError:
                pass

        if killed:
            log("Zabito procesy Among Us przed uruchomieniem")
            self.status_var.set("Zabito stare procesy, odpalanie...")

        env = os.environ.copy()
        if os.path.isfile(os.path.join(modded_folder, "steam_appid.txt")):
            env["SteamAppId"] = STEAM_APP_ID
            env["SteamGameId"] = STEAM_APP_ID

        log(f"Uruchamianie gry: {exe_path}")
        subprocess.Popen([exe_path], cwd=modded_folder, env=env)
        if self.close_after_launch.get():
            self.root.after(500, self.root.quit)


if __name__ == "__main__":
    root = tk.Tk()
    app = CWordLauncher(root)
    root.mainloop()
