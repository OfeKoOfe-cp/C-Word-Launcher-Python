import glob
import json
import os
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
MOD_LOADER_ITEMS = {"bepinex", "dotnet", "corsaccosmetics", "winhttp.dll", "doorstop_config.ini", ".doorstop_version"}
MOD_ROOT_MARKERS = MOD_LOADER_ITEMS | {"among us.exe"}


def get_launcher_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


LAUNCHER_DIR = get_launcher_dir()
CONFIG_FILE = os.path.join(LAUNCHER_DIR, "launcher_config.json")
LOG_DIR = os.path.join(LAUNCHER_DIR, "Logs")


def log(msg):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        path = os.path.join(LOG_DIR, f"{datetime.now().strftime('%Y-%m-%d')}.txt")
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}\n")
    except OSError:
        pass


def norm_path(p):
    return os.path.normcase(os.path.realpath(os.path.abspath(p)))


def has_game_exe(folder):
    return bool(folder) and os.path.isfile(os.path.join(folder, "Among Us.exe"))


def detect_among_us_installations():
    candidates = []
    steam_roots = []

    for hive, subkey, val_name in (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
    ):
        try:
            with winreg.OpenKey(hive, subkey) as key:
                val = winreg.QueryValueEx(key, val_name)[0]
                if val:
                    steam_roots.append(os.path.normpath(val))
        except OSError:
            pass

    drives = [f"{c}:\\" for c in "CDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{c}:\\")]
    for d in drives:
        for rel in (r"Program Files (x86)\Steam", r"Program Files\Steam", "Steam", r"Games\Steam", "SteamLibrary"):
            p = os.path.join(d, rel)
            if os.path.isdir(p):
                steam_roots.append(p)

    for sroot in dict.fromkeys(steam_roots):
        libs = [sroot]
        vdf = os.path.join(sroot, "steamapps", "libraryfolders.vdf")
        if os.path.isfile(vdf):
            try:
                text = open(vdf, "r", encoding="utf-8", errors="ignore").read()
                libs += [m.group(1).replace("\\\\", "\\") for m in re.finditer(r'"path"\s+"([^"]+)"', text)]
            except OSError:
                pass
        for lib in libs:
            candidates.append(os.path.join(lib, "steamapps", "common", "Among Us"))

    mdir = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "Epic", "EpicGamesLauncher", "Data", "Manifests")
    for item in glob.glob(os.path.join(mdir, "*.item")):
        try:
            data = json.load(open(item, "r", encoding="utf-8", errors="ignore"))
            if "among us" in (data.get("DisplayName") or data.get("AppName") or "").lower() and data.get("InstallLocation"):
                candidates.append(data["InstallLocation"])
        except (OSError, json.JSONDecodeError):
            pass

    for d in drives:
        for rel in (r"Program Files\Epic Games\AmongUs", r"Program Files (x86)\Epic Games\AmongUs", r"Epic Games\AmongUs", r"Games\AmongUs", r"Games\Among Us", r"XboxGames\Among Us\Content"):
            candidates.append(os.path.join(d, rel))

    found, seen = [], set()
    for p in candidates:
        if has_game_exe(p):
            np = norm_path(p)
            if np not in seen:
                seen.add(np)
                found.append(os.path.normpath(p))
    return found


def detect_local_zips(directory=LAUNCHER_DIR):
    return sorted(glob.glob(os.path.join(directory, "*.zip")), key=os.path.getmtime, reverse=True)


def compute_zip_strip_prefix(names):
    entries = [
        n.replace("\\", "/").strip("/")
        for n in names
        if not (n.endswith("/") or n.endswith("\\")) and n.strip("/").split("/")[0].lower() != "__macosx"
    ]
    entries = [e for e in entries if e]
    prefix = []
    while entries:
        heads = {e.split("/")[0] for e in entries}
        if len(heads) != 1 or any("/" not in e for e in entries):
            break
        sole = next(iter(heads))
        if sole.lower() in MOD_ROOT_MARKERS:
            break
        prefix.append(sole)
        entries = [e[len(sole) + 1 :] for e in entries]
    return "/".join(prefix)


def validate_destination(dest, game_folder):
    if not dest or not dest.strip():
        return False, "Wybierz folder docelowy"
    dn, gn, ln = norm_path(dest), norm_path(game_folder), norm_path(LAUNCHER_DIR)
    if dn in (gn, ln) or os.path.splitdrive(dn)[1] in ("\\", "/", ""):
        return False, "Wybierz osobny podfolder dla zmodowanej gry"
    if gn.startswith(dn + os.sep) or ln.startswith(dn + os.sep):
        return False, "Folder docelowy zawiera grę lub launcher"
    for p in ("", "Desktop", "Downloads", "Documents"):
        base = os.environ.get("USERPROFILE", "")
        full = os.path.join(base, p) if p else base
        if full and dn == norm_path(full):
            return False, "Wybierz dedykowany podfolder, nie folder użytkownika"
    return True, ""


def copy_game(game_folder, modded_folder, skip_modloader, progress_cb=None):
    ignore = (lambda d, names: [n for n in names if norm_path(d) == norm_path(game_folder) and n.lower() in MOD_LOADER_ITEMS]) if skip_modloader else None
    if progress_cb:
        progress_cb(20, "Kopiowanie gry...")
    shutil.copytree(game_folder, modded_folder, dirs_exist_ok=True, ignore=ignore)


def extract_zip(zip_path, modded_folder, progress_cb=None, start_pct=50, end_pct=98):
    dest_real = os.path.realpath(modded_folder)
    with zipfile.ZipFile(zip_path, "r") as zf:
        strip_prefix = compute_zip_strip_prefix(zf.namelist())
        prefix_slash = f"{strip_prefix}/" if strip_prefix else ""
        infos = [i for i in zf.infolist() if not i.is_dir()]
        total = max(len(infos), 1)
        count = 0
        for idx, info in enumerate(infos, 1):
            norm = info.filename.replace("\\", "/").strip("/")
            if not norm or norm.split("/")[0].lower() == "__macosx":
                continue
            if prefix_slash:
                if not norm.startswith(prefix_slash):
                    continue
                rel = norm[len(prefix_slash) :]
            else:
                rel = norm
            parts = [p for p in rel.strip("/").split("/") if p not in ("", ".")]
            if not parts or any(p == ".." for p in parts) or ":" in parts[0]:
                continue
            out = os.path.realpath(os.path.join(dest_real, *parts))
            if not out.startswith(dest_real + os.sep):
                raise ValueError(f"Nieprawidłowa ścieżka: {info.filename}")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with zf.open(info) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst, 131072)
            count += 1
            if progress_cb and (idx % 10 == 0 or idx == total):
                progress_cb(start_pct + int((idx / total) * (end_pct - start_pct)), f"Wypakowywanie ({idx}/{total})...")
    return count, strip_prefix


def ensure_steam_appid(game_folder, modded_folder):
    is_steam = os.path.isfile(os.path.join(modded_folder, "Among Us_Data", "Plugins", "x86_64", "steam_api64.dll")) and not os.path.isdir(os.path.join(game_folder, ".egstore"))
    if is_steam:
        p = os.path.join(modded_folder, "steam_appid.txt")
        if not os.path.exists(p):
            open(p, "w", encoding="ascii").write(STEAM_APP_ID)
    return is_steam


def download_url(url, dest_path, progress_cb=None, label="Pobieranie"):
    req = urllib.request.Request(url, headers={"User-Agent": "C-Word-Launcher"})
    with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=120) as resp:
        total = int(resp.headers.get("Content-Length", 0))
        written = 0
        with open(dest_path, "wb") as f:
            while chunk := resp.read(65536):
                f.write(chunk)
                written += len(chunk)
                if progress_cb and total:
                    pct = int(written / total * 100)
                    progress_cb(pct, f"{label} {pct}% ({written / 1048576:.1f} MB)")
    return written


def install_modpack(game_folder, zip_path, modded_folder, progress_cb=None):
    if not has_game_exe(game_folder):
        raise FileNotFoundError("Brak pliku Among Us.exe w wybranym folderze gry")
    if not os.path.isfile(zip_path):
        raise FileNotFoundError(f"Brak paczki: {zip_path}")
    ok, err = validate_destination(modded_folder, game_folder)
    if not ok:
        raise ValueError(err)

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        strip_prefix = compute_zip_strip_prefix(names)
        prefix = f"{strip_prefix}/" if strip_prefix else ""
        replaces_loader = any((n.replace("\\", "/").strip("/")[len(prefix):] if prefix and n.replace("\\", "/").strip("/").startswith(prefix) else n.replace("\\", "/").strip("/")).split("/")[0].lower() in {"bepinex", "winhttp.dll", "doorstop_config.ini"} for n in names)

    if os.path.isdir(modded_folder):
        shutil.rmtree(modded_folder)
    os.makedirs(modded_folder, exist_ok=True)
    copy_game(game_folder, modded_folder, skip_modloader=replaces_loader, progress_cb=progress_cb)
    extracted, strip_prefix = extract_zip(zip_path, modded_folder, progress_cb=progress_cb)
    steam_appid = ensure_steam_appid(game_folder, modded_folder)
    if progress_cb:
        progress_cb(100, "Gotowe")
    return {"extracted_files": extracted, "strip_prefix": strip_prefix, "steam_appid_written": steam_appid}


def fetch_latest_bepinex_url():
    req = urllib.request.Request(BEPINEX_BUILDS_URL, headers={"User-Agent": "C-Word-Launcher"})
    html = urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=15).read().decode("utf-8", errors="ignore")
    matches = re.findall(r'href=["\']([^"\']*BepInEx-Unity\.IL2CPP-win-x64[^"\']*\.zip)["\']', html)
    if not matches:
        raise RuntimeError("Nie znaleziono BepInEx IL2CPP x64 na builds.bepinex.dev")
    rel = matches[0]
    url = rel if rel.startswith("http") else f"https://builds.bepinex.dev{rel}"
    return url, os.path.basename(rel).replace("%2B", "+")


def install_clean_bepinex(game_folder, modded_folder, progress_cb=None):
    if not has_game_exe(game_folder):
        raise FileNotFoundError("Brak pliku Among Us.exe w wybranym folderze gry")
    ok, err = validate_destination(modded_folder, game_folder)
    if not ok:
        raise ValueError(err)

    if progress_cb:
        progress_cb(5, "Pobieranie BepInEx...")
    url, filename = fetch_latest_bepinex_url()
    os.makedirs(modded_folder, exist_ok=True)
    if not has_game_exe(modded_folder):
        copy_game(game_folder, modded_folder, skip_modloader=True, progress_cb=progress_cb)

    tmp = tempfile.mkdtemp(prefix="cword_bep_")
    try:
        zpath = os.path.join(tmp, filename)
        download_url(url, zpath, progress_cb=lambda p, m: progress_cb(50 + int(p * 0.3), m) if progress_cb else None, label="Pobieranie BepInEx")
        extracted, _ = extract_zip(zpath, modded_folder, progress_cb=progress_cb, start_pct=80, end_pct=98)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    for sub in ("plugins", "config", "patchers"):
        os.makedirs(os.path.join(modded_folder, "BepInEx", sub), exist_ok=True)
    ensure_steam_appid(game_folder, modded_folder)
    if progress_cb:
        progress_cb(100, "Gotowe")
    return {"bepinex_file": filename, "extracted_files": extracted}


class CWordLauncher:
    def __init__(self, root):
        self.root = root
        self.root.title("C-Word Launcher")
        self.root.geometry("760x500")
        self.root.resizable(False, False)
        self.bg, self.fg, self.accent, self.btn_bg, self.hover, self.ok, self.err, self.sub, self.sec = (
            "#1e1e2e", "#cdd6f4", "#89b4fa", "#313244", "#45475a", "#a6e3a1", "#f38ba8", "#6c7086", "#181825"
        )
        self.root.configure(bg=self.bg)

        self.config = self.load_config()
        self.detected_games = []
        self.github_assets = {}
        self.zip_map = {}
        self.close_after_launch = tk.BooleanVar(value=bool(self.config.get("close_after_launch", False)))
        self.busy = False

        self.setup_ui()
        self.detect_among_us(silent=True)
        self.refresh_zips(silent=True)
        self.fetch_github_mods()
        self.update_ui_state()

    def load_config(self):
        cfg = {"game_folder": "", "mod_file": "", "modded_folder": os.path.join(LAUNCHER_DIR, "Among Us Modded"), "installed": False, "close_after_launch": False}
        if os.path.isfile(CONFIG_FILE):
            try:
                cfg.update(json.load(open(CONFIG_FILE, "r", encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                pass
        return cfg

    def save_config(self):
        try:
            self.config["close_after_launch"] = bool(self.close_after_launch.get())
            json.dump(self.config, open(CONFIG_FILE, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
        except OSError:
            pass

    def _small_btn(self, parent, text, cmd, accent=False):
        return tk.Button(
            parent, text=text, font=("Segoe UI", 9, "bold" if accent else "normal"),
            bg=self.accent if accent else self.btn_bg, fg=self.bg if accent else self.fg,
            relief=tk.FLAT, activebackground=self.hover, activeforeground=self.fg,
            command=cmd, padx=8, pady=2, cursor="hand2",
        )

    def _section(self, title):
        f = tk.LabelFrame(self.main_frame, text=title, font=("Segoe UI", 10, "bold"), fg=self.fg, bg=self.sec, padx=12, pady=12, relief=tk.FLAT, bd=0)
        f.pack(fill=tk.X, pady=(0, 10))
        row = tk.Frame(f, bg=self.sec)
        row.pack(fill=tk.X)
        return row

    def setup_ui(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Dark.TCombobox", fieldbackground=self.btn_bg, background=self.btn_bg, foreground=self.fg, arrowcolor=self.accent, borderwidth=0)
        style.configure("Meme.Horizontal.TProgressbar", troughcolor=self.sec, background=self.accent, borderwidth=0)

        self.main_frame = tk.Frame(self.root, bg=self.bg, padx=28, pady=18)
        self.main_frame.pack(fill=tk.BOTH, expand=True)

        tk.Label(self.main_frame, text="C-WORD LAUNCHER", font=("Segoe UI", 22, "bold"), fg=self.accent, bg=self.bg, anchor=tk.W).pack(fill=tk.X, pady=(0, 14))

        row1 = self._section("Gra")
        tk.Label(row1, text="Folder Among Us:", font=("Segoe UI", 10), fg=self.fg, bg=self.sec, width=16, anchor=tk.W).pack(side=tk.LEFT)
        self.game_var = tk.StringVar(value=self.config.get("game_folder", ""))
        self.game_combo = ttk.Combobox(row1, textvariable=self.game_var, values=[], font=("Segoe UI", 9), style="Dark.TCombobox")
        self.game_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 6))
        self.game_combo.bind("<<ComboboxSelected>>", self.on_game_changed)
        self.game_combo.bind("<KeyRelease>", self.on_game_changed)
        self._small_btn(row1, "...", self.browse_game).pack(side=tk.LEFT, padx=(0, 4))
        self._small_btn(row1, "Wykryj", lambda: self.detect_among_us(False), accent=True).pack(side=tk.LEFT)

        row2 = self._section("Paczka modów")
        tk.Label(row2, text="Wybierz paczkę:", font=("Segoe UI", 10), fg=self.fg, bg=self.sec, width=16, anchor=tk.W).pack(side=tk.LEFT)
        self.zip_var = tk.StringVar()
        self.mod_combo = ttk.Combobox(row2, textvariable=self.zip_var, values=[], state="readonly", font=("Segoe UI", 9), style="Dark.TCombobox")
        self.mod_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 6))
        self.mod_combo.bind("<<ComboboxSelected>>", self.on_zip_selected)
        self._small_btn(row2, "...", self.browse_zip).pack(side=tk.LEFT, padx=(0, 4))
        self._small_btn(row2, "Odśwież", self.refresh_all).pack(side=tk.LEFT, padx=(0, 4))
        self._small_btn(row2, "Pobierz z GitHub", self.download_github, accent=True).pack(side=tk.LEFT)

        row3 = self._section("Folder docelowy")
        tk.Label(row3, text="Zainstaluj do:", font=("Segoe UI", 10), fg=self.fg, bg=self.sec, width=16, anchor=tk.W).pack(side=tk.LEFT)
        self.dest_var = tk.StringVar(value=self.config.get("modded_folder", ""))
        dest_entry = tk.Entry(row3, textvariable=self.dest_var, font=("Segoe UI", 9), bg=self.btn_bg, fg=self.fg, relief=tk.FLAT, insertbackground=self.fg)
        dest_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 6), ipady=3)
        dest_entry.bind("<KeyRelease>", self.on_dest_changed)
        self._small_btn(row3, "...", self.browse_dest).pack(side=tk.LEFT, padx=(0, 4))
        self._small_btn(row3, "Otwórz", self.open_dest).pack(side=tk.LEFT)

        self.status_var = tk.StringVar(value="Czego chcesz")
        self.status_lbl = tk.Label(self.main_frame, textvariable=self.status_var, font=("Segoe UI", 10, "bold"), fg=self.fg, bg=self.bg)
        self.status_lbl.pack(pady=(6, 6))

        self.progress_frame = tk.Frame(self.main_frame, bg=self.bg)
        self.progress = ttk.Progressbar(self.progress_frame, mode="determinate", length=660, style="Meme.Horizontal.TProgressbar")
        self.progress.pack()
        self.progress_lbl = tk.Label(self.progress_frame, text="", font=("Segoe UI", 9), fg=self.sub, bg=self.bg)
        self.progress_lbl.pack(pady=(3, 0))

        self.btns = tk.Frame(self.main_frame, bg=self.bg)
        self.btns.pack(pady=(10, 8))
        self.install_btn = tk.Button(self.btns, text="ZAINSTALUJ MODY", font=("Segoe UI", 10, "bold"), bg=self.accent, fg=self.bg, relief=tk.FLAT, activebackground=self.hover, command=self.install_mods, padx=16, pady=10, cursor="hand2")
        self.install_btn.pack(side=tk.LEFT, padx=6)
        self.bep_btn = tk.Button(self.btns, text="ZAINSTALUJ BEPINEX", font=("Segoe UI", 10, "bold"), bg=self.btn_bg, fg=self.fg, relief=tk.FLAT, activebackground=self.hover, command=self.install_bepinex, padx=16, pady=10, cursor="hand2")
        self.bep_btn.pack(side=tk.LEFT, padx=6)
        self.launch_btn = tk.Button(self.btns, text="URUCHOM GRĘ", font=("Segoe UI", 10, "bold"), bg=self.ok, fg=self.bg, relief=tk.FLAT, activebackground=self.hover, command=self.launch_game, padx=18, pady=10, cursor="hand2")
        self.launch_btn.pack(side=tk.LEFT, padx=6)

        tk.Checkbutton(
            self.main_frame, text="Zamknij launcher po starcie gry", variable=self.close_after_launch, command=self.save_config,
            font=("Segoe UI", 9), fg=self.sub, bg=self.bg, selectcolor=self.bg, activebackground=self.bg, activeforeground=self.fg,
        ).pack(pady=(2, 0))

        tk.Label(self.root, text="By OfeKoOfe-cp", font=("Segoe UI", 9), fg=self.sub, bg=self.bg).place(relx=1.0, rely=1.0, anchor=tk.SE, x=-10, y=-10)

    def detect_among_us(self, silent=False):
        self.detected_games = detect_among_us_installations()
        self.game_combo["values"] = self.detected_games
        cur = self.game_var.get().strip()
        if not has_game_exe(cur) and self.detected_games:
            self.game_var.set(self.detected_games[0])
            self.config["game_folder"] = self.detected_games[0]
            self.save_config()
        elif not self.detected_games and not silent:
            messagebox.showinfo("Info", "Nie znaleziono Among Us, wskaż folder ręcznie")
        if not silent and self.detected_games:
            self.status_var.set(f"Znaleziono: {self.detected_games[0]}" if len(self.detected_games) == 1 else f"Znaleziono {len(self.detected_games)} instalacje")

    def fetch_github_mods(self):
        threading.Thread(target=self._fetch_gh_thread, daemon=True).start()

    def _fetch_gh_thread(self):
        try:
            req = urllib.request.Request(f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest", headers={"User-Agent": "C-Word-Launcher"})
            data = json.loads(urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=10).read().decode("utf-8"))
            self.github_assets = {a["name"]: a for a in data.get("assets", []) if a.get("name", "").lower().endswith(".zip")}
            self.root.after(0, lambda: self.refresh_zips(True))
        except Exception as e:
            log(f"GitHub release check: {e}")

    def refresh_all(self):
        self.refresh_zips(False)
        self.fetch_github_mods()

    def refresh_zips(self, silent=False):
        self.zip_map.clear()
        values = []
        for zp in detect_local_zips(LAUNCHER_DIR):
            name = os.path.basename(zp)
            self.zip_map[name] = zp
            values.append(name)

        saved = self.config.get("mod_file", "")
        if saved and not saved.startswith("github://") and os.path.isfile(saved) and norm_path(os.path.dirname(saved)) != norm_path(LAUNCHER_DIR):
            name = os.path.basename(saved)
            if name not in self.zip_map:
                self.zip_map[name] = saved
                values.append(name)

        for gname in self.github_assets:
            lbl = f"[GitHub] {gname}"
            self.zip_map[lbl] = f"github://{gname}"
            values.append(lbl)

        self.mod_combo["values"] = values
        sel = ""
        if saved:
            if saved.startswith("github://"):
                cand = f"[GitHub] {saved[9:]}"
                if cand in self.zip_map:
                    sel = cand
            elif os.path.isfile(saved):
                sel = next((k for k, v in self.zip_map.items() if not v.startswith("github://") and norm_path(v) == norm_path(saved)), "")
        if not sel and values:
            sel = values[0]
            self.config["mod_file"] = self.zip_map[sel]
            self.save_config()
        self.zip_var.set(sel or "Brak lokalnych paczek")
        if not sel and not silent:
            self.status_var.set("Brak paczek .zip obok .exe")

    def on_game_changed(self, _=None):
        self.config["game_folder"] = self.game_var.get().strip()
        self.save_config()

    def on_zip_selected(self, _=None):
        val = self.zip_map.get(self.zip_var.get(), "")
        if val:
            self.config["mod_file"] = val
            self.save_config()

    def on_dest_changed(self, _=None):
        self.config["modded_folder"] = self.dest_var.get().strip()
        self.save_config()
        self.update_ui_state()

    def browse_game(self):
        if f := filedialog.askdirectory(title="Wybierz folder gry Among Us"):
            self.game_var.set(os.path.normpath(f))
            self.on_game_changed()

    def browse_zip(self):
        if p := filedialog.askopenfilename(title="Wybierz paczkę (.zip)", initialdir=LAUNCHER_DIR, filetypes=[("ZIP", "*.zip"), ("Wszystkie", "*.*")]):
            self.config["mod_file"] = os.path.normpath(p)
            self.save_config()
            self.refresh_zips(True)

    def browse_dest(self):
        if f := filedialog.askdirectory(title="Wybierz folder docelowy"):
            self.dest_var.set(os.path.normpath(f))
            self.on_dest_changed()

    def open_dest(self):
        d = self.dest_var.get().strip()
        if d and os.path.isdir(d):
            os.startfile(d)
        else:
            messagebox.showinfo("Info", "Folder jeszcze nie istnieje")

    def update_ui_state(self):
        dest = self.dest_var.get().strip()
        ready = bool(self.config.get("installed")) and has_game_exe(dest) and os.path.isdir(os.path.join(dest, "BepInEx"))
        self.install_btn.config(text="AKTUALIZUJ MODY" if ready else "ZAINSTALUJ MODY")
        if not self.busy:
            self.status_var.set("Mody są, włącz grę" if ready else "Nima modów")
            self.status_lbl.config(fg=self.ok if ready else self.fg)

    def _set_busy(self, busy, text=""):
        self.busy = busy
        state = tk.DISABLED if busy else tk.NORMAL
        for b in (self.install_btn, self.bep_btn, self.launch_btn):
            b.config(state=state)
        if busy:
            self.status_lbl.config(fg=self.accent)
            self.status_var.set(text)
            self._progress(0, text)
        else:
            if self.progress_frame.winfo_ismapped():
                self.progress_frame.pack_forget()

    def _progress(self, val, text):
        if not self.progress_frame.winfo_ismapped():
            self.progress_frame.pack(fill=tk.X, pady=(0, 6), before=self.btns)
        self.progress["value"] = val
        self.progress_lbl.config(text=text)

    def _confirm_wipe(self, folder):
        if os.path.isdir(folder) and os.listdir(folder) and not has_game_exe(folder):
            return messagebox.askyesno("Uwaga", f"Folder {folder} nie jest pusty. Wyczyścić przed instalacją?")
        return True

    def download_github(self):
        mf = self.config.get("mod_file", "")
        name = mf[9:] if mf.startswith("github://") else next(iter(self.github_assets), "")
        asset = self.github_assets.get(name)
        if not asset:
            messagebox.showerror("Błąd", "Brak paczek .zip w najnowszym release na GitHub")
            return
        self._set_busy(True, f"Pobieranie {name}...")
        threading.Thread(target=self._run_bg, args=(lambda cb: self._dl_gh_job(asset, cb), lambda _: self._done("Paczka pobrana")), daemon=True).start()

    def _dl_gh_job(self, asset, cb):
        save_path = os.path.join(LAUNCHER_DIR, asset["name"])
        download_url(asset["browser_download_url"], save_path, progress_cb=cb, label=asset["name"])
        self.config["mod_file"] = save_path
        self.save_config()

    def install_mods(self):
        game, mod, dest = self.game_var.get().strip(), self.config.get("mod_file", "").strip(), self.dest_var.get().strip()
        if not game or not mod or not dest:
            messagebox.showerror("Błąd", "Wypełnij wszystkie pola")
            return
        if not has_game_exe(game):
            messagebox.showerror("Błąd", "Brak Among Us.exe w wybranym folderze gry")
            return
        ok, err = validate_destination(dest, game)
        if not ok:
            messagebox.showerror("Błąd", err)
            return
        if not mod.startswith("github://") and not os.path.isfile(mod):
            messagebox.showerror("Błąd", "Brak wybranego pliku .zip")
            return
        if not self._confirm_wipe(dest):
            return

        self._set_busy(True, "Instalowanie modów...")
        threading.Thread(target=self._run_bg, args=(lambda cb: self._install_job(game, mod, dest, cb), lambda _: self._done("Mody zainstalowane")), daemon=True).start()

    def _install_job(self, game, mod, dest, cb):
        if mod.startswith("github://"):
            name = mod[9:]
            local = os.path.join(LAUNCHER_DIR, name)
            if not os.path.isfile(local):
                asset = self.github_assets.get(name)
                if not asset:
                    raise FileNotFoundError(f"Brak {name} w release")
                download_url(asset["browser_download_url"], local, progress_cb=lambda p, m: cb(int(p * 0.2), m), label=name)
            mod = local
        install_modpack(game, mod, dest, progress_cb=cb)
        self.config.update({"installed": True, "game_folder": game, "modded_folder": dest, "mod_file": mod})
        self.save_config()

    def install_bepinex(self):
        game, dest = self.game_var.get().strip(), self.dest_var.get().strip()
        if not has_game_exe(game):
            messagebox.showerror("Błąd", "Brak Among Us.exe w wybranym folderze gry")
            return
        ok, err = validate_destination(dest, game)
        if not ok:
            messagebox.showerror("Błąd", err)
            return
        if not has_game_exe(dest) and not self._confirm_wipe(dest):
            return

        self._set_busy(True, "Instalowanie BepInEx...")
        threading.Thread(target=self._run_bg, args=(lambda cb: self._bep_job(game, dest, cb), lambda res: self._done(f"Zainstalowano BepInEx: {res['bepinex_file']}")), daemon=True).start()

    def _bep_job(self, game, dest, cb):
        res = install_clean_bepinex(game, dest, progress_cb=cb)
        self.config.update({"installed": True, "game_folder": game, "modded_folder": dest})
        self.save_config()
        return res

    def _run_bg(self, fn, on_ok):
        try:
            res = fn(lambda p, m: self.root.after(0, lambda v=p, msg=m: self._progress(v, msg)))
            self.root.after(0, lambda: on_ok(res))
        except Exception as exc:
            log(traceback.format_exc())
            self.root.after(0, lambda e=str(exc): self._fail(e))

    def _done(self, msg):
        self._set_busy(False)
        self.refresh_zips(True)
        self.update_ui_state()
        self.status_var.set("Gotowe")
        self.status_lbl.config(fg=self.ok)
        messagebox.showinfo("Gotowe", msg)

    def _fail(self, msg):
        self._set_busy(False)
        self.status_var.set("Błąd")
        self.status_lbl.config(fg=self.err)
        messagebox.showerror("Błąd", msg)

    def launch_game(self):
        dest = self.dest_var.get().strip()
        exe = os.path.join(dest, "Among Us.exe")
        if not os.path.isfile(exe):
            messagebox.showerror("Błąd", "Brak Among Us.exe w folderze docelowym")
            return
        for proc in ("Among Us.exe", "Among Us_x64.exe"):
            try:
                out = subprocess.check_output(["tasklist", "/fi", f"IMAGENAME eq {proc}", "/fo", "csv"], text=True, creationflags=subprocess.CREATE_NO_WINDOW)
                if proc.lower() in out.lower():
                    subprocess.run(["taskkill", "/f", "/im", proc], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            except OSError:
                pass
        env = os.environ.copy()
        if os.path.isfile(os.path.join(dest, "steam_appid.txt")):
            env["SteamAppId"] = STEAM_APP_ID
            env["SteamGameId"] = STEAM_APP_ID
        subprocess.Popen([exe], cwd=dest, env=env)
        if self.close_after_launch.get():
            self.root.after(500, self.root.quit)


if __name__ == "__main__":
    root = tk.Tk()
    CWordLauncher(root)
    root.mainloop()
