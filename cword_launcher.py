import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import os
import shutil
import json
import py7zr
import zipfile
import threading
from pathlib import Path
import glob
import sys
import urllib.request
import urllib.error
import ssl
import traceback
import re

CONFIG_FILE = "launcher_config.json"
GITHUB_REPO = "OfeKoOfe-cp/c-word-launcher"
LAUNCHER_VERSION = "1.0.4"

def get_launcher_dir():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

LAUNCHER_DIR = get_launcher_dir()
BACKUP_DIR_NAME = "_cword_backup"

class CWordLauncher:
    def __init__(self, root):
        self.root = root
        self.root.title("C-Word Launcher")
        self.root.geometry("780x600")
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

        self.config = self.load_config()
        self.detected_archives = self.detect_archives()
        self.detected_games = []
        self.available_release = None
        self.backup_exists = False
        self.mod_frame = None
        self.version_label = None
        self.setup_ui()
        self.check_for_updates()
        self.refresh_backup_status()

    def on_game_folder_selected(self, event):
        self.config["game_folder"] = self.game_folder_var.get()
        self.save_config()

    def on_game_folder_typed(self, event):
        self.config["game_folder"] = self.game_folder_var.get()
        self.save_config()

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f)
        return {"game_folder": "", "mod_file": "", "modded_folder": "", "installed": False, "mod_version": ""}

    def save_config(self):
        with open(CONFIG_FILE, 'w') as f:
            json.dump(self.config, f, indent=2)

    def detect_archives(self):
        archives = []
        for ext in ['*.7z', '*.zip', '*.rar']:
            archives.extend(glob.glob(os.path.join(LAUNCHER_DIR, ext)))
        return sorted(archives)

    def get_backup_path(self):
        game_folder = self.game_folder_var.get()
        if game_folder:
            return os.path.join(os.path.dirname(game_folder), BACKUP_DIR_NAME)
        return ""

    def refresh_backup_status(self):
        backup_path = self.get_backup_path()
        self.backup_exists = backup_path and os.path.exists(backup_path) and os.path.exists(os.path.join(backup_path, "Among Us.exe"))
        if hasattr(self, 'backup_status_label'):
            if self.backup_exists:
                self.backup_status_label.config(text="Backup istnieje", fg=self.success_color)
            else:
                self.backup_status_label.config(text="Brak backupu", fg=self.subtle_color)
        if hasattr(self, 'restore_btn'):
            cmd = self.restore_vanilla if self.backup_exists else self.backup_vanilla
            txt = "Przywróć oryginał" if self.backup_exists else "Wykonaj backup"
            self.restore_btn.config(text=txt, command=cmd)

    def setup_ui(self):
        self.main_frame = tk.Frame(self.root, bg=self.bg_color, padx=30, pady=15)
        self.main_frame.pack(fill=tk.BOTH, expand=True)

        header_frame = tk.Frame(self.main_frame, bg=self.bg_color)
        header_frame.pack(fill=tk.X, pady=(0, 10))

        title_label = tk.Label(header_frame, text="C-WORD LAUNCHER",
                              font=("Segoe UI", 22, "bold"),
                              fg=self.accent_color, bg=self.bg_color)
        title_label.pack(side=tk.LEFT)

        self.version_display = tk.Label(header_frame, text=f"v{LAUNCHER_VERSION}",
                                       font=("Segoe UI", 10),
                                       fg=self.subtle_color, bg=self.bg_color)
        self.version_display.pack(side=tk.LEFT, padx=(10, 0), pady=(8, 0))

        self.update_status_label = tk.Label(header_frame, text="", font=("Segoe UI", 9),
                                           fg=self.accent_color, bg=self.bg_color)
        self.update_status_label.pack(side=tk.RIGHT, pady=(8, 0))

        subtitle = tk.Label(self.main_frame, text="Launcher do modów Among Us",
                           font=("Segoe UI", 10),
                           fg=self.subtle_color, bg=self.bg_color, anchor=tk.W)
        subtitle.pack(fill=tk.X, pady=(0, 15))

        section_bg = self.section_bg
        section_pady = 8

        game_section = tk.LabelFrame(self.main_frame, text="Gra", font=("Segoe UI", 10, "bold"),
                                    fg=self.fg_color, bg=section_bg, padx=10, pady=10, relief=tk.FLAT,
                                    bd=0, highlightthickness=0)
        game_section.pack(fill=tk.X, pady=(0, section_pady))

        game_row = tk.Frame(game_section, bg=section_bg)
        game_row.pack(fill=tk.X)

        game_label = tk.Label(game_row, text="Folder Among Us:", font=("Segoe UI", 10),
                             fg=self.fg_color, bg=section_bg, width=18, anchor=tk.W)
        game_label.pack(side=tk.LEFT)

        game_entry_frame = tk.Frame(game_row, bg=self.button_color, relief=tk.FLAT)
        game_entry_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(10, 5))

        self.game_folder_var = tk.StringVar(value=self.config.get("game_folder", ""))
        self.game_folder_combo = ttk.Combobox(game_entry_frame, textvariable=self.game_folder_var,
                                              values=[], state="normal",
                                              font=("Segoe UI", 9))
        self.game_folder_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5, pady=3)
        self.game_folder_combo.bind('<<ComboboxSelected>>', self.on_game_folder_selected)
        self.game_folder_combo.bind('<KeyRelease>', self.on_game_folder_typed)

        detect_btn = tk.Button(game_entry_frame, text="Wykryj", font=("Segoe UI", 9),
                              bg=self.accent_color, fg=self.bg_color, relief=tk.FLAT,
                              activebackground=self.button_hover, command=self.detect_among_us)
        detect_btn.pack(side=tk.RIGHT, padx=2, pady=2)

        browse_game_btn = tk.Button(game_entry_frame, text="...", font=("Segoe UI", 9),
                                   bg=self.button_color, fg=self.fg_color, relief=tk.FLAT,
                                   activebackground=self.button_hover, command=self.browse_game_folder)
        browse_game_btn.pack(side=tk.RIGHT, padx=2, pady=2)

        mod_section = tk.LabelFrame(self.main_frame, text="Paczka modów", font=("Segoe UI", 10, "bold"),
                                   fg=self.fg_color, bg=section_bg, padx=10, pady=10, relief=tk.FLAT,
                                   bd=0, highlightthickness=0)
        mod_section.pack(fill=tk.X, pady=(0, section_pady))
        self.mod_section = mod_section

        self.create_mod_ui(mod_section, section_bg)

        dest_section = tk.LabelFrame(self.main_frame, text="Folder docelowy", font=("Segoe UI", 10, "bold"),
                                    fg=self.fg_color, bg=section_bg, padx=10, pady=10, relief=tk.FLAT,
                                    bd=0, highlightthickness=0)
        dest_section.pack(fill=tk.X, pady=(0, section_pady))

        dest_row = tk.Frame(dest_section, bg=section_bg)
        dest_row.pack(fill=tk.X)

        dest_label = tk.Label(dest_row, text="Zainstaluj do:", font=("Segoe UI", 10),
                             fg=self.fg_color, bg=section_bg, width=18, anchor=tk.W)
        dest_label.pack(side=tk.LEFT)

        dest_entry_frame = tk.Frame(dest_row, bg=self.button_color, relief=tk.FLAT)
        dest_entry_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(10, 5))

        self.modded_folder_var = tk.StringVar(value=self.config.get("modded_folder", ""))
        dest_entry = tk.Entry(dest_entry_frame, textvariable=self.modded_folder_var, font=("Segoe UI", 9),
                             bg=self.button_color, fg=self.fg_color, relief=tk.FLAT,
                             insertbackground=self.fg_color)
        dest_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5, pady=3)

        browse_dest_btn = tk.Button(dest_entry_frame, text="...", font=("Segoe UI", 9),
                                   bg=self.button_color, fg=self.fg_color, relief=tk.FLAT,
                                   activebackground=self.button_hover, command=self.browse_modded_folder)
        browse_dest_btn.pack(side=tk.RIGHT, padx=2, pady=2)

        backup_section = tk.LabelFrame(self.main_frame, text="Backup", font=("Segoe UI", 10, "bold"),
                                      fg=self.fg_color, bg=section_bg, padx=10, pady=10, relief=tk.FLAT,
                                      bd=0, highlightthickness=0)
        backup_section.pack(fill=tk.X, pady=(0, section_pady))

        backup_row = tk.Frame(backup_section, bg=section_bg)
        backup_row.pack(fill=tk.X)

        backup_label = tk.Label(backup_row, text="Oryginalne pliki:", font=("Segoe UI", 10),
                               fg=self.fg_color, bg=section_bg, width=18, anchor=tk.W)
        backup_label.pack(side=tk.LEFT)

        self.backup_status_label = tk.Label(backup_row, text="Sprawdzam...", font=("Segoe UI", 10),
                                           fg=self.subtle_color, bg=section_bg)
        self.backup_status_label.pack(side=tk.LEFT, padx=(10, 0))

        self.restore_btn = tk.Button(backup_row, text="...", font=("Segoe UI", 9),
                                    bg=self.button_color, fg=self.fg_color, relief=tk.FLAT,
                                    activebackground=self.button_hover, command=self.backup_vanilla)
        self.restore_btn.pack(side=tk.RIGHT, padx=2)

        self.status_frame = tk.Frame(self.main_frame, bg=self.bg_color)
        self.status_frame.pack(fill=tk.X, pady=10)

        self.status_var = tk.StringVar(value="Czego chcesz?")
        status_label = tk.Label(self.status_frame, textvariable=self.status_var,
                               font=("Segoe UI", 10),
                               fg=self.success_color if self.config.get("installed") else self.fg_color,
                               bg=self.bg_color)
        status_label.pack()

        self.progress = ttk.Progressbar(self.main_frame, mode='indeterminate', length=600)
        self.progress.pack(pady=5)
        self.progress.pack_forget()

        buttons_frame = tk.Frame(self.main_frame, bg=self.bg_color)
        buttons_frame.pack(pady=10)

        self.install_btn = self.create_button(buttons_frame,
                                             "AKTUALIZUJ MODY" if self.config.get("installed") else "ZAINSTALUJ MODY",
                                             self.install_mods, 0)

        self.launch_btn = self.create_button(buttons_frame, "URUCHOM GRĘ",
                                            self.launch_game, 1)

        self.update_ui_state()

        credits_label = tk.Label(self.root, text="By OfeKoOfe",
                                font=("Segoe UI", 9),
                                fg=self.subtle_color, bg=self.bg_color)
        credits_label.place(relx=1.0, rely=1.0, anchor=tk.SE, x=-10, y=-10)

    def create_mod_ui(self, parent, section_bg):
        for w in parent.winfo_children():
            w.destroy()

        mod_row = tk.Frame(parent, bg=section_bg)
        mod_row.pack(fill=tk.X)

        label = tk.Label(mod_row, text="Wybierz paczkę:", font=("Segoe UI", 10),
                        fg=self.fg_color, bg=section_bg, width=18, anchor=tk.W)
        label.pack(side=tk.LEFT)

        self.mod_file_var = tk.StringVar(value=self.config.get("mod_file", ""))

        if self.detected_archives:
            archive_names = [os.path.basename(a) for a in self.detected_archives]
            self.mod_dropdown = ttk.Combobox(mod_row, textvariable=self.mod_file_var,
                                            values=archive_names, state="readonly",
                                            width=30)
            self.mod_dropdown.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(10, 5))
            self.mod_dropdown.bind('<<ComboboxSelected>>', self.on_archive_selected)

            if self.config.get("mod_file"):
                default_name = os.path.basename(self.config["mod_file"])
                if default_name in archive_names:
                    self.mod_dropdown.set(default_name)
        else:
            entry_frame = tk.Frame(mod_row, bg=self.button_color, relief=tk.FLAT)
            entry_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(10, 5))

            entry = tk.Entry(entry_frame, font=("Segoe UI", 9),
                            bg=self.button_color, fg=self.fg_color, relief=tk.FLAT,
                            insertbackground=self.fg_color, state="readonly")
            entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5, pady=3)
            self.mod_file_var.set("Brak lokalnych paczek")

        download_btn = tk.Button(mod_row, text="Pobierz z GitHub", font=("Segoe UI", 9),
                                bg=self.accent_color, fg=self.bg_color, relief=tk.FLAT,
                                activebackground=self.button_hover, command=self.download_from_github)
        download_btn.pack(side=tk.RIGHT, padx=2)

        version_row = tk.Frame(parent, bg=section_bg)
        version_row.pack(fill=tk.X, pady=(5, 0))

        v_label = tk.Label(version_row, text="Wersja:", font=("Segoe UI", 9),
                          fg=self.subtle_color, bg=section_bg, width=18, anchor=tk.W)
        v_label.pack(side=tk.LEFT)

        installed_txt = self.config.get("mod_version", "") or "brak"
        self.version_label = tk.Label(version_row, text=f"Zainstalowana: {installed_txt}",
                                     font=("Segoe UI", 9),
                                     fg=self.success_color if self.config.get("installed") else self.subtle_color,
                                     bg=section_bg)
        self.version_label.pack(side=tk.LEFT, padx=(10, 0))

    def refresh_mod_section(self):
        if hasattr(self, 'mod_section'):
            self.create_mod_ui(self.mod_section, self.section_bg)

    def on_archive_selected(self, event):
        selected_name = self.mod_file_var.get()
        for archive_path in self.detected_archives:
            if os.path.basename(archive_path) == selected_name:
                self.config["mod_file"] = archive_path
                self.save_config()
                break

    def create_button(self, parent, text, command, column):
        btn = tk.Button(parent, text=text, font=("Segoe UI", 11, "bold"),
                       bg=self.accent_color, fg=self.bg_color, relief=tk.FLAT,
                       activebackground=self.button_hover, command=command,
                       padx=20, pady=10, cursor="hand2")
        btn.pack(side=tk.LEFT, padx=10)
        return btn

    def update_ui_state(self):
        if self.config.get("installed", False):
            self.install_btn.config(text="AKTUALIZUJ MODY")
            self.status_var.set("Mody sa, wlacz gre synek")
        else:
            self.install_btn.config(text="ZAINSTALUJ MODY")
            self.status_var.set("Nima modow :<")

    def browse_game_folder(self):
        folder = filedialog.askdirectory(title="Wybierz folder gry Among Us")
        if folder:
            self.game_folder_var.set(folder)
            self.config["game_folder"] = folder
            self.save_config()
            self.refresh_backup_status()

    def detect_among_us(self):
        found = []
        common_paths = [
            r"C:\Program Files (x86)\Steam\steamapps\common\Among Us",
            r"C:\Program Files\Epic Games\AmongUs",
            r"C:\Program Files (x86)\Epic Games\AmongUs",
        ]

        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")
            steam_path = winreg.QueryValueEx(key, "InstallPath")[0]
            common_paths.append(os.path.join(steam_path, "steamapps", "common", "Among Us"))
        except:
            pass

        for path in common_paths:
            if os.path.exists(path) and os.path.exists(os.path.join(path, "Among Us.exe")):
                found.append(path)

        if not found:
            messagebox.showinfo("Nie znaleziono", "Nie znalazłem gry, wskaż folder ręcznie, ślepy jesteś?")
            return

        found = list(dict.fromkeys(found))
        self.detected_games = found
        self.game_folder_combo["values"] = found

        if len(found) == 1:
            self.game_folder_var.set(found[0])
            self.config["game_folder"] = found[0]
            self.save_config()
            self.status_var.set(f"Znalazłem grę: {found[0]}")
        else:
            current = self.game_folder_var.get()
            if not current or current not in found:
                self.game_folder_var.set(found[0])
                self.config["game_folder"] = found[0]
                self.save_config()
            self.status_var.set(f"Znaleziono {len(found)} instalacje: wybierz z listy")
        self.refresh_backup_status()

    def browse_modded_folder(self):
        folder = filedialog.askdirectory(title="Wybierz folder dla zmodyfikowanej gry")
        if folder:
            self.modded_folder_var.set(folder)
            self.config["modded_folder"] = folder
            self.save_config()

    def check_for_updates(self):
        thread = threading.Thread(target=self._check_update_thread)
        thread.start()

    def _check_update_thread(self):
        try:
            ctx = ssl.create_default_context()
            url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
            req = urllib.request.Request(url, headers={"User-Agent": "C-Word-Launcher"})
            resp = urllib.request.urlopen(req, context=ctx, timeout=15)
            data = json.loads(resp.read())
            self.available_release = data

            tag = data.get("tag_name", "")
            latest_ver = re.sub(r'[^0-9.]', '', tag)
            current_ver = LAUNCHER_VERSION

            if latest_ver and self._compare_versions(latest_ver, current_ver) > 0:
                self.root.after(0, lambda: self._prompt_update(data["html_url"], tag))
            else:
                self.root.after(0, lambda: self.update_status_label.config(text=""))
        except:
            pass

    def _compare_versions(self, v1, v2):
        parts1 = [int(x) for x in v1.split('.')]
        parts2 = [int(x) for x in v2.split('.')]
        max_len = max(len(parts1), len(parts2))
        parts1.extend([0] * (max_len - len(parts1)))
        parts2.extend([0] * (max_len - len(parts2)))
        for a, b in zip(parts1, parts2):
            if a > b:
                return 1
            if a < b:
                return -1
        return 0

    def _prompt_update(self, html_url, tag):
        self.update_status_label.config(text=f"Dostępny update: {tag}")
        if messagebox.askyesno("Aktualizacja", f"Dostępna nowa wersja {tag}. Zaktualizować?"):
            self._perform_update()

    def _perform_update(self):
        if not self.available_release:
            return
        self.progress.pack(pady=5)
        self.progress.start()
        self.update_status_label.config(text="Pobieranie nowej wersji...")
        thread = threading.Thread(target=self._download_update_thread)
        thread.start()

    def _download_update_thread(self):
        try:
            ctx = ssl.create_default_context()
            assets = [a for a in self.available_release["assets"] if a["name"].endswith(".exe")]
            if not assets:
                self.root.after(0, lambda: self.show_error("Brak pliku .exe w release"))
                return

            asset = assets[0]
            dl_url = asset["browser_download_url"]
            save_path = os.path.join(LAUNCHER_DIR, f"_update_{asset['name']}")

            dl_req = urllib.request.Request(dl_url, headers={"User-Agent": "C-Word-Launcher"})
            dl_resp = urllib.request.urlopen(dl_req, context=ctx, timeout=120)
            with open(save_path, "wb") as f:
                shutil.copyfileobj(dl_resp, f)

            exe_name = os.path.basename(sys.executable if getattr(sys, 'frozen', False) else "C-Word Launcher.exe")
            current_exe = os.path.join(LAUNCHER_DIR, exe_name)

            bat_path = os.path.join(LAUNCHER_DIR, "_update.bat")
            with open(bat_path, "w") as f:
                f.write(f"""@echo off
chcp 65001 >nul
title C-Word Launcher - Aktualizacja...
echo Czekaj, aktualizuje launcher...
timeout /t 2 /nobreak >nul
del /f /q "{current_exe}"
copy /y "{save_path}" "{current_exe}"
del /f /q "{save_path}"
start "" "{current_exe}"
del /f /q "%~f0"
""")

            self.root.after(0, lambda: self._finish_update(bat_path))
        except Exception:
            tb = traceback.format_exc()
            self.root.after(0, lambda: self.show_error(f"Update failed:\n{tb}"))

    def _finish_update(self, bat_path):
        self.progress.stop()
        self.progress.pack_forget()
        os.startfile(bat_path)
        self.root.quit()

    def backup_vanilla(self):
        game_folder = self.game_folder_var.get()
        if not game_folder or not os.path.exists(os.path.join(game_folder, "Among Us.exe")):
            messagebox.showerror("Ej no", "Wskaż folder gry, nie pierdol!")
            return

        backup_path = self.get_backup_path()
        if not backup_path:
            return

        if os.path.exists(backup_path) and os.path.exists(os.path.join(backup_path, "Among Us.exe")):
            if messagebox.askyesno("Backup", "Backup już istnieje. Nadpisać?"):
                shutil.rmtree(backup_path)
            else:
                return

        self.status_var.set("Robie backup oryginalnych plików...")
        self.progress.pack(pady=5)
        self.progress.start()
        thread = threading.Thread(target=self._backup_thread, args=(game_folder, backup_path))
        thread.start()

    def _backup_thread(self, src, dst):
        try:
            os.makedirs(dst, exist_ok=True)
            for item in os.listdir(src):
                s = os.path.join(src, item)
                d = os.path.join(dst, item)
                if os.path.isdir(s):
                    shutil.copytree(s, d, dirs_exist_ok=True)
                else:
                    shutil.copy2(s, d)
            self.root.after(0, self._backup_done)
        except Exception as e:
            self.root.after(0, lambda: self.show_error(f"Backup sie spierdolil: {e}"))

    def _backup_done(self):
        self.progress.stop()
        self.progress.pack_forget()
        self.refresh_backup_status()
        self.status_var.set("Backup gotowy, możesz instalować mody")
        messagebox.showinfo("Sukces", "Backup oryginalnych plików zrobiony")

    def restore_vanilla(self):
        backup_path = self.get_backup_path()
        game_folder = self.game_folder_var.get()
        if not backup_path or not game_folder:
            return
        if not messagebox.askyesno("Przywracanie", "Przywrócić oryginalne pliki? Wszystkie zmodyfikowane pliki zostaną usunięte."):
            return

        self.status_var.set("Przywracam oryginalne pliki...")
        self.progress.pack(pady=5)
        self.progress.start()
        thread = threading.Thread(target=self._restore_thread, args=(backup_path, game_folder))
        thread.start()

    def _restore_thread(self, src, dst):
        try:
            self.clear_directory(dst)
            for item in os.listdir(src):
                s = os.path.join(src, item)
                d = os.path.join(dst, item)
                if os.path.isdir(s):
                    shutil.copytree(s, d, dirs_exist_ok=True)
                else:
                    shutil.copy2(s, d)
            self.root.after(0, self._restore_done)
        except Exception as e:
            self.root.after(0, lambda: self.show_error(f"Przywracanie sie spierdolilo: {e}"))

    def _restore_done(self):
        self.progress.stop()
        self.progress.pack_forget()
        self.config["installed"] = False
        self.config["mod_version"] = ""
        self.save_config()
        self.update_ui_state()
        self.refresh_mod_section()
        self.status_var.set("Oryginalne pliki przywrócone")
        messagebox.showinfo("Sukces", "Oryginalne pliki przywrócone")

    def download_from_github(self):
        self.progress.pack(pady=5)
        self.progress.start()
        self.status_var.set("Pobieranie paczek z GitHub...")
        thread = threading.Thread(target=self._download_thread)
        thread.start()

    def _download_thread(self):
        try:
            ctx = ssl.create_default_context()
            url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
            req = urllib.request.Request(url, headers={"User-Agent": "C-Word-Launcher"})
            resp = urllib.request.urlopen(req, context=ctx, timeout=15)
            data = json.loads(resp.read())

            assets = [a for a in data["assets"] if a["name"].endswith(".7z")]
            if not assets:
                self.root.after(0, lambda: self.show_error("Brak paczek .7z w ostatnim release"))
                return

            downloaded = []
            for asset in assets:
                dl_url = asset["browser_download_url"]
                name = asset["name"]
                save_path = os.path.join(LAUNCHER_DIR, name)

                dl_req = urllib.request.Request(dl_url, headers={"User-Agent": "C-Word-Launcher"})
                dl_resp = urllib.request.urlopen(dl_req, context=ctx, timeout=120)
                with open(save_path, "wb") as f:
                    shutil.copyfileobj(dl_resp, f)
                downloaded.append(name)

            self.detected_archives = self.detect_archives()
            self.root.after(0, lambda: self.download_complete(downloaded))
        except Exception:
            tb = traceback.format_exc()
            self.root.after(0, lambda: self.show_error(f"Nie udalo sie pobrac:\n{tb}"))

    def download_complete(self, names):
        self.progress.stop()
        self.progress.pack_forget()
        self.status_var.set("Paczki pobrane!")
        self.refresh_mod_section()
        messagebox.showinfo("Sukces", f"Pobrano: {', '.join(names)}")

    def show_error(self, msg):
        self.progress.stop()
        self.progress.pack_forget()
        self.install_btn.config(state=tk.NORMAL)
        self.status_var.set("Coś się spierdoliło!")
        messagebox.showerror("Ej no", msg)

    def install_mods(self):
        game_folder = self.game_folder_var.get()
        mod_file = self.mod_file_var.get()
        modded_folder = self.modded_folder_var.get()

        if not game_folder or not mod_file or not modded_folder:
            messagebox.showerror("Ej no kurwa", "Wypełnij wszystko, nie pierdol!")
            return

        if not os.path.isabs(mod_file):
            mod_file = os.path.join(LAUNCHER_DIR, mod_file)

        if not os.path.exists(game_folder):
            messagebox.showerror("Ej no kurwa", "Gdzie ta gra? Folder nie istnieje, debilu!")
            return

        if not hasattr(self, 'backup_exists') or not self.backup_exists:
            if messagebox.askyesno("Backup", "Nie masz backupu oryginalnych plików. Zrobić przed instalacją?"):
                self.backup_vanilla()
                return

        self.progress.pack(pady=5)
        self.progress.start()
        self.install_btn.config(state=tk.DISABLED)

        if not os.path.exists(mod_file):
            self.status_var.set("Nie ma lokalnej paczki, proboje pobrac z GitHub...")
            self.download_and_install(mod_file)
            return

        self.status_var.set("Robota wre, nie pierdol...")
        thread = threading.Thread(target=self._install_mods_thread, args=(game_folder, mod_file, modded_folder))
        thread.start()

    def download_and_install(self, wanted_name):
        thread = threading.Thread(target=self._download_and_install_thread, args=(wanted_name,))
        thread.start()

    def _download_and_install_thread(self, wanted_name):
        try:
            ctx = ssl.create_default_context()
            url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
            req = urllib.request.Request(url, headers={"User-Agent": "C-Word-Launcher"})
            resp = urllib.request.urlopen(req, context=ctx, timeout=15)
            data = json.loads(resp.read())

            assets = [a for a in data["assets"] if a["name"].endswith(".7z")]
            found = None
            for a in assets:
                if a["name"] == os.path.basename(wanted_name):
                    found = a
                    break

            if not found:
                self.root.after(0, lambda: self.show_error("Nie znaleziono paczki w release"))
                return

            dl_url = found["browser_download_url"]
            save_path = os.path.join(LAUNCHER_DIR, found["name"])

            dl_req = urllib.request.Request(dl_url, headers={"User-Agent": "C-Word-Launcher"})
            dl_resp = urllib.request.urlopen(dl_req, context=ctx, timeout=120)
            with open(save_path, "wb") as f:
                shutil.copyfileobj(dl_resp, f)

            game_folder = self.game_folder_var.get()
            modded_folder = self.modded_folder_var.get()

            os.makedirs(modded_folder, exist_ok=True)
            self.clear_directory(modded_folder)

            self.root.after(0, lambda: self.status_var.set("Kopiuje gre, nie spierdalaj..."))
            self.copy_game_files(game_folder, modded_folder)

            self.root.after(0, lambda: self.status_var.set("Wypakowuje mody, czekaj..."))
            self.extract_mods(save_path, modded_folder)

            self.config["installed"] = True
            self.config["mod_version"] = found["name"]
            self.config["mod_file"] = save_path
            self.save_config()

            self.detected_archives = self.detect_archives()
            self.root.after(0, self.refresh_mod_section)
            self.root.after(0, self.install_complete)
        except Exception:
            tb = traceback.format_exc()
            self.root.after(0, lambda: self.show_error(f"Nie udalo sie:\n{tb}"))

    def _install_mods_thread(self, game_folder, mod_file, modded_folder):
        try:
            os.makedirs(modded_folder, exist_ok=True)
            self.clear_directory(modded_folder)

            self.root.after(0, lambda: self.status_var.set("Kopiuje gre, nie spierdalaj..."))
            self.copy_game_files(game_folder, modded_folder)

            self.root.after(0, lambda: self.status_var.set("Wypakowuje mody, czekaj..."))
            self.extract_mods(mod_file, modded_folder)

            self.config["installed"] = True
            self.config["mod_version"] = os.path.basename(mod_file)
            self.save_config()

            self.root.after(0, self.install_complete)
        except Exception as e:
            self.root.after(0, lambda: self.install_error(str(e)))

    def clear_directory(self, folder):
        for item in os.listdir(folder):
            path = os.path.join(folder, item)
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)

    def copy_game_files(self, src, dst):
        for item in os.listdir(src):
            s = os.path.join(src, item)
            d = os.path.join(dst, item)
            if os.path.isdir(s):
                shutil.copytree(s, d, dirs_exist_ok=True)
            else:
                shutil.copy2(s, d)

    def extract_mods(self, mod_file, modded_folder):
        ext = os.path.splitext(mod_file)[1].lower()

        temp_extract = os.path.join(modded_folder, "_temp_extract")
        os.makedirs(temp_extract, exist_ok=True)

        if ext == '.7z':
            with py7zr.SevenZipFile(mod_file, mode='r') as archive:
                archive.extractall(path=temp_extract)
        elif ext == '.zip':
            with zipfile.ZipFile(mod_file, 'r') as archive:
                archive.extractall(temp_extract)
        else:
            raise Exception(f"Nieobsługiwany format: {ext}")

        items = os.listdir(temp_extract)
        if len(items) == 1 and os.path.isdir(os.path.join(temp_extract, items[0])):
            inner_folder = os.path.join(temp_extract, items[0])
            for item in os.listdir(inner_folder):
                s = os.path.join(inner_folder, item)
                d = os.path.join(modded_folder, item)
                if os.path.isdir(s):
                    shutil.copytree(s, d, dirs_exist_ok=True)
                else:
                    shutil.copy2(s, d)
        else:
            for item in os.listdir(temp_extract):
                s = os.path.join(temp_extract, item)
                d = os.path.join(modded_folder, item)
                if os.path.isdir(s):
                    shutil.copytree(s, d, dirs_exist_ok=True)
                else:
                    shutil.copy2(s, d)

        shutil.rmtree(temp_extract)

    def install_complete(self):
        self.progress.stop()
        self.progress.pack_forget()
        self.install_btn.config(state=tk.NORMAL)
        self.status_var.set("Gotowe, nie pierdol!")
        self.update_ui_state()
        self.refresh_mod_section()
        messagebox.showinfo("Sukces", "Mody zainstalowane, dawaj synek")

    def install_error(self, error):
        self.progress.stop()
        self.progress.pack_forget()
        self.install_btn.config(state=tk.NORMAL)
        self.status_var.set("Coś się spierdoliło, kurczaczki pieczone!")
        messagebox.showerror("Ej no", f"Coś się spierdoliło: {error}")

    def launch_game(self):
        modded_folder = self.modded_folder_var.get()
        if not modded_folder or not os.path.exists(modded_folder):
            messagebox.showerror("Ej no", "Gdzie folder z modami?")
            return

        exe_path = None
        for file in os.listdir(modded_folder):
            if file.lower() == "among us.exe":
                exe_path = os.path.join(modded_folder, file)
                break

        if not exe_path:
            messagebox.showerror("Ej no", "Gdzie exe od gry?")
            return

        os.startfile(exe_path)

if __name__ == "__main__":
    root = tk.Tk()
    app = CWordLauncher(root)
    root.mainloop()
