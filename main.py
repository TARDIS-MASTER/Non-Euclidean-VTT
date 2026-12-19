"""
main.py - Virtual Tabletop Main Launcher

Provides a main menu to:
  1. Select a map file
  2. Open the Map Editor
  3. Open DM View (map + token manager)
  4. Open Player View (fullscreen, second monitor)
  5. Return to main menu / swap maps on the fly

Map communication: All components read/write the same map.json and tokens.json.
Player view auto-updates when the DM modifies the files (file mtime polling).
"""

import os
import sys
import subprocess
import tkinter as tk
from tkinter import filedialog, messagebox

# Paths - adjust if your project is elsewhere
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MAP = os.path.join(PROJECT_DIR, "test_map.json")
SETTINGS_FILE = os.path.join(PROJECT_DIR, "launcher_settings.json")

PYTHON = sys.executable
EDITOR = os.path.join(PROJECT_DIR, "mapeditor.py")
DM_VIEWER = os.path.join(PROJECT_DIR, "mapviewer.py")
TOKENS = os.path.join(PROJECT_DIR, "tokens.json")


def load_settings():
    """Load persistent settings (last selected map)."""
    import json
    try:
        with open(SETTINGS_FILE, 'r') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_settings(settings):
    """Save persistent settings."""
    try:
        with open(SETTINGS_FILE, 'w') as f:
            import json
            json.dump(settings, f)
    except Exception as e:
        print(f"Failed to save settings: {e}")


def select_map():
    """Open file dialog to select a map, return path or None."""
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    path = filedialog.askopenfilename(
        title='Select Map File',
        initialdir=PROJECT_DIR,
        filetypes=[("Map JSON", "*.json"), ("All Files", "*.*")],
    )
    root.destroy()
    return path if path else None


def launch_component(script_path, args=None):
    """Launch a Python script as a subprocess."""
    cmd = [PYTHON, script_path]
    if args:
        cmd.extend(args)
    try:
        subprocess.Popen(cmd, cwd=PROJECT_DIR)
        return True
    except Exception as e:
        print(f"Failed to launch {script_path}: {e}")
        return False


def main():
    """Main menu loop."""
    settings = load_settings()
    selected_map = settings.get("last_map", DEFAULT_MAP)
    
    # Ensure the map exists, otherwise fall back to default
    if not os.path.exists(selected_map):
        selected_map = DEFAULT_MAP
    
    running = True
    
    while running:
        # Build menu
        root = tk.Tk()
        root.title("Virtual Tabletop - Main Menu")
        root.geometry("400x300")
        root.resizable(False, False)
        root.attributes('-topmost', True)

        # Center the window
        root.update_idletasks()
        width = 400
        height = 300
        x = (root.winfo_screenwidth() // 2) - (width // 2)
        y = (root.winfo_screenheight() // 2) - (height // 2)
        root.geometry(f'{width}x{height}+{x}+{y}')

        # Instruction label
        lbl = tk.Label(root,
                       text="Current map: " + os.path.basename(selected_map) + "\n\nChoose a mode:",
                       font=("Arial", 12),
                       justify="center")
        lbl.pack(pady=20)

        # Buttons frame
        btn_frame = tk.Frame(root)
        btn_frame.pack(expand=True)

        def open_editor():
            nonlocal selected_map
            if not os.path.exists(selected_map):
                chosen = select_map()
                if not chosen:
                    return
                selected_map = chosen
                settings["last_map"] = selected_map
                save_settings(settings)
            launch_component(EDITOR, [selected_map])

        def open_dm_view():
            nonlocal selected_map
            if not os.path.exists(selected_map):
                chosen = select_map()
                if not chosen:
                    return
                selected_map = chosen
                settings["last_map"] = selected_map
                save_settings(settings)
            launch_component(DM_VIEWER, [selected_map, "dm"])

        def open_player_view():
            nonlocal selected_map
            if not os.path.exists(selected_map):
                chosen = select_map()
                if not chosen:
                    return
                selected_map = chosen
                settings["last_map"] = selected_map
                save_settings(settings)
            launch_component(DM_VIEWER, [selected_map, "player"])

        def exit_app():
            nonlocal running
            running = False
            root.quit()
            root.destroy()

        def on_close():
            nonlocal running
            running = False
            root.quit()
            root.destroy()

        # Editor button
        btn_editor = tk.Button(btn_frame,
                               text="   Map Editor   ",
                               width=25,
                               height=2,
                               font=("Arial", 10),
                               command=open_editor,
                               bg="#4a90e2",
                               fg="white")
        btn_editor.pack(pady=5, fill="x")

        # DM View button
        btn_dm = tk.Frame(btn_frame)
        btn_dm.pack(pady=2, fill="x")
        tk.Button(btn_dm,
                  text="   DM View (Map + Token Manager)   ",
                  width=25,
                  height=2,
                  font=("Arial", 10),
                  command=open_dm_view,
                  bg="#7ed321",
                  fg="white").pack()

        # Player View button
        btn_player = tk.Frame(btn_frame)
        btn_player.pack(pady=2, fill="x")
        tk.Button(btn_player,
                  text="   Player View (Fullscreen)   ",
                  width=25,
                  height=2,
                  font=("Arial", 10),
                  command=open_player_view,
                  bg="#f5a623",
                  fg="white").pack()

        # Exit button
        btn_exit = tk.Button(btn_frame,
                             text="   Exit   ",
                             width=25,
                             height=2,
                             font=("Arial", 10),
                             command=exit_app,
                             bg="#e94e77",
                             fg="white")
        btn_exit.pack(pady=5, fill="x")

        # Handle window close
        root.protocol("WM_DELETE_WINDOW", on_close)

        root.mainloop()
        
        # If running is False, break the loop
        if not running:
            break


if __name__ == "__main__":
    main()