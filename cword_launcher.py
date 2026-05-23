# chuj z tad wyciagniesz idioto, prosciej tego chujostwa zrobic sie nie dalo.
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

CONFIG_FILE = "launcher_config.json"
GITHUB_REPO = "OfeKoOfe-cp/c-word-launcher"

def get_launcher_dir():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

LAUNCHER_DIR = get_launcher_dir()

class CWordLauncher:
    def __init__(self, root):
        self.root = root
        self.root.title("C-Word Launcher")
        self.root.geometry("700x500")
        self.root.resizable(False, False)
        
        self.bg_color = "#1e1e2e"
        self.fg_color = "#cdd6f4"
        self.accent_color = "#89b4fa"
        self.button_color = "#313244"
        self.button_hover = "#45475a"
        self.success_color = "#a6e3a1"
        self.error_color = "#f38ba8"
        
        self.root.configure(bg=self.bg_color)
        
        self.config = self.load_config()
        self.detected_archives = self.detect_archives()
        self.mod_frame = None
        self.detected_games = []
        self.setup_ui()
        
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
    
    def setup_ui(self):
        self.main_frame = tk.Frame(self.root, bg=self.bg_color, padx=30, pady=20)
        self.main_frame.pack(fill=tk.BOTH, expand=True)
        
        title_label = tk.Label(self.main_frame, text="C-WORD LAUNCHER", 
                              font=("Segoe UI", 24, "bold"), 
                              fg=self.accent_color, bg=self.bg_color)
        title_label.pack(pady=(0, 20))
        
        subtitle = tk.Label(self.main_frame, text="Launcher do modów", 
                           font=("Segoe UI", 10), 
                           fg="#6c7086", bg=self.bg_color)
        subtitle.pack(pady=(0, 20))
        
        game_frame = tk.Frame(self.main_frame, bg=self.bg_color)
        game_frame.pack(fill=tk.X, pady=8)
        
        game_label = tk.Label(game_frame, text="Folder gry Among Us:", font=("Segoe UI", 10), 
                             fg=self.fg_color, bg=self.bg_color, width=20, anchor=tk.W)
        game_label.pack(side=tk.LEFT)
        
        game_entry_frame = tk.Frame(game_frame, bg=self.button_color, relief=tk.FLAT)
        game_entry_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)
        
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
        
        self.mod_frame = self.create_mod_section(self.main_frame)
        
        self.create_path_section(self.main_frame, "Folder docelowy:", 
                                self.modded_folder_var if hasattr(self, 'modded_folder_var') else None,
                                self.browse_modded_folder, 2)
        
        self.status_frame = tk.Frame(self.main_frame, bg=self.bg_color)
        self.status_frame.pack(fill=tk.X, pady=15)
        
        self.status_var = tk.StringVar(value="Czego chcesz?")
        status_label = tk.Label(self.status_frame, textvariable=self.status_var, 
                               font=("Segoe UI", 10), 
                               fg=self.success_color if self.config.get("installed") else self.fg_color, 
                               bg=self.bg_color)
        status_label.pack()
        
        self.progress = ttk.Progressbar(self.main_frame, mode='indeterminate', length=500)
        self.progress.pack(pady=5)
        self.progress.pack_forget()
        
        buttons_frame = tk.Frame(self.main_frame, bg=self.bg_color)
        buttons_frame.pack(pady=20)
        
        self.install_btn = self.create_button(buttons_frame, 
                                             "AKTUALIZUJ MODY" if self.config.get("installed") else "ZAINSTALUJ MODY",
                                             self.install_mods, 0)
        
        self.launch_btn = self.create_button(buttons_frame, "URUCHOM GRĘ", 
                                            self.launch_game, 1)
        
        self.update_ui_state()
        
        credits_label = tk.Label(self.root, text="By - OfeKoOfe", 
                                font=("Segoe UI", 9), 
                                fg="#6c7086", bg=self.bg_color)
        credits_label.place(relx=1.0, rely=1.0, anchor=tk.SE, x=-10, y=-10)
    
    def create_path_section(self, parent, label_text, var, browse_cmd, row, detect_cmd=None):
        frame = tk.Frame(parent, bg=self.bg_color)
        frame.pack(fill=tk.X, pady=8)
        
        label = tk.Label(frame, text=label_text, font=("Segoe UI", 10), 
                        fg=self.fg_color, bg=self.bg_color, width=20, anchor=tk.W)
        label.pack(side=tk.LEFT)
        
        entry_frame = tk.Frame(frame, bg=self.button_color, relief=tk.FLAT)
        entry_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)
        
        if var is None:
            var = tk.StringVar(value=self.config.get("game_folder", "") if row == 0 else self.config.get("modded_folder", ""))
            if row == 0:
                self.game_folder_var = var
            else:
                self.modded_folder_var = var
        
        entry = tk.Entry(entry_frame, textvariable=var, font=("Segoe UI", 9), 
                        bg=self.button_color, fg=self.fg_color, relief=tk.FLAT,
                        insertbackground=self.fg_color)
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5, pady=3)
        
        if detect_cmd:
            detect_btn = tk.Button(entry_frame, text="Wykryj", font=("Segoe UI", 9), 
                                  bg=self.accent_color, fg=self.bg_color, relief=tk.FLAT,
                                  activebackground=self.button_hover, command=detect_cmd)
            detect_btn.pack(side=tk.RIGHT, padx=2, pady=2)
        
        browse_btn = tk.Button(entry_frame, text="...", font=("Segoe UI", 9), 
                              bg=self.button_color, fg=self.fg_color, relief=tk.FLAT,
                              activebackground=self.button_hover, command=browse_cmd)
        browse_btn.pack(side=tk.RIGHT, padx=2, pady=2)
    
    def create_mod_section(self, parent):
        frame = tk.Frame(parent, bg=self.bg_color)
        frame.pack(fill=tk.X, pady=8)
        
        label = tk.Label(frame, text="Paczka modów:", font=("Segoe UI", 10), 
                        fg=self.fg_color, bg=self.bg_color, width=20, anchor=tk.W)
        label.pack(side=tk.LEFT)
        
        self.mod_file_var = tk.StringVar(value=self.config.get("mod_file", ""))
        
        if self.detected_archives:
            archive_names = [os.path.basename(a) for a in self.detected_archives]
            self.mod_dropdown = ttk.Combobox(frame, textvariable=self.mod_file_var, 
                                            values=archive_names, state="readonly",
                                            width=35)
            self.mod_dropdown.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)
            self.mod_dropdown.bind('<<ComboboxSelected>>', self.on_archive_selected)
            
            if self.config.get("mod_file"):
                default_name = os.path.basename(self.config["mod_file"])
                if default_name in archive_names:
                    self.mod_dropdown.set(default_name)
        else:
            self.mod_file_var = tk.StringVar(value="")
            entry_frame = tk.Frame(frame, bg=self.button_color, relief=tk.FLAT)
            entry_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)
            
            entry = tk.Entry(entry_frame, textvariable=self.mod_file_var, font=("Segoe UI", 9), 
                            bg=self.button_color, fg=self.fg_color, relief=tk.FLAT,
                            insertbackground=self.fg_color, state="readonly")
            entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5, pady=3)
            self.mod_file_var.set("Brak lokalnych paczek")
        
        download_btn = tk.Button(frame, text="Pobierz z GitHub", font=("Segoe UI", 9), 
                                bg=self.accent_color, fg=self.bg_color, relief=tk.FLAT,
                                activebackground=self.button_hover, command=self.download_from_github)
        download_btn.pack(side=tk.RIGHT, padx=2)
        
        return frame
    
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
            labels = [f"{i+1}. {os.path.basename(os.path.dirname(p))} - {p}" for i, p in enumerate(found)]
            self.status_var.set(f"Znaleziono {len(found)} instalacje: wybierz z listy")
    
    def browse_mod_file(self):
        file = filedialog.askopenfilename(title="Wybierz plik moda", 
                                         filetypes=[("Archiwa", "*.7z *.zip *.rar"), ("Wszystkie pliki", "*.*")])
        if file:
            self.mod_file_var.set(file)
            self.config["mod_file"] = file
            self.save_config()
    
    def browse_modded_folder(self):
        folder = filedialog.askdirectory(title="Wybierz folder dla zmodyfikowanej gry")
        if folder:
            self.modded_folder_var.set(folder)
            self.config["modded_folder"] = folder
            self.save_config()
    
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
        self.status_var.set("Coś się spierdoliło przy pobieraniu!")
        messagebox.showerror("Ej no", msg)
    
    def refresh_mod_section(self):
        if self.mod_frame:
            self.mod_frame.destroy()
        self.mod_frame = self.create_mod_section(self.main_frame)
    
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
