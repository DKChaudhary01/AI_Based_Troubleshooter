import ctypes
import difflib
import shutil
import subprocess
import tkinter as tk
from tkinter import messagebox, ttk
from urllib.parse import quote_plus

from ai_classifier import IssueClassifier
from chatgpt_client import (
    chat_with_agent,
    get_api_status,
    get_chatgpt_solutions_with_status,
)
from diagnostics import (
    auto_diagnose_issues,
    get_health,
    get_startup_apps,
    recommend_heavy_startup_apps,
)
from knowledge_base import KnowledgeBase
from safe_executor import normalize_action, run_safe, run_safe_as_admin


class SmartFixApp:
    def __init__(self, root):
        self.root = root
        self.root.title("SmartFix OS Agent")
        self.root.geometry("1220x780")
        self.root.minsize(1100, 720)
        self.root.configure(bg="#d6dde8")

        self.classifier = IssueClassifier()
        self.kb = KnowledgeBase()
        self._cleanup_known_noise()

        self.current_signature = ""
        self.current_solutions = []
        self.last_solution = ""
        self.pending_actions = []
        self.last_agent_message = ""
        self.live_window = None
        self.live_status_var = None
        self.live_input = None
        self.live_paused = False
        self.mic_enabled = True
        self.camera_enabled = False
        self.api_status_var = tk.StringVar(value="Gemini not checked")
        self.session_status_var = tk.StringVar(value="Session ready")

        self._configure_styles()
        self._ui()
        self.root.after(80, self._apply_window_effects)

    def _configure_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("App.TFrame", background="#d6dde8")
        style.configure("Hero.TFrame", background="#dfe7f2")
        style.configure("Card.TFrame", background="#eef3f9")
        style.configure("SectionTitle.TLabel", background="#eef3f9", foreground="#132033", font=("Bahnschrift SemiBold", 11))
        style.configure("HeroTitle.TLabel", background="#dfe7f2", foreground="#0f172a", font=("Bahnschrift SemiBold", 24))
        style.configure("HeroSub.TLabel", background="#dfe7f2", foreground="#5b6b80", font=("Segoe UI", 10))
        style.configure("Pill.TLabel", background="#edf4ff", foreground="#295ea8", font=("Segoe UI Semibold", 9), padding=(10, 6))
        style.configure("StatusValue.TLabel", background="#eef3f9", foreground="#334155", font=("Segoe UI", 9))
        style.configure("Accent.TButton", background="#4f8cff", foreground="#ffffff", borderwidth=0, focusthickness=0, padding=(14, 10), font=("Segoe UI Semibold", 9))
        style.map("Accent.TButton", background=[("active", "#397ae8")])
        style.configure("Neutral.TButton", background="#f4f7fb", foreground="#0f172a", borderwidth=0, focusthickness=0, padding=(12, 10), font=("Segoe UI", 9))
        style.map("Neutral.TButton", background=[("active", "#e7edf6")])
        style.configure("Ghost.TButton", background="#eef3f9", foreground="#0f172a", borderwidth=1, padding=(12, 10), font=("Segoe UI", 9))
        style.map("Ghost.TButton", background=[("active", "#f7f9fc")])

    def _apply_window_effects(self):
        try:
            self.root.attributes("-alpha", 0.97)
        except Exception:
            pass
        self._enable_windows_blur()

    def _enable_windows_blur(self):
        try:
            hwnd = self.root.winfo_id()

            class ACCENT_POLICY(ctypes.Structure):
                _fields_ = [
                    ("AccentState", ctypes.c_int),
                    ("AccentFlags", ctypes.c_int),
                    ("GradientColor", ctypes.c_uint),
                    ("AnimationId", ctypes.c_int),
                ]

            class WINDOW_COMPOSITION_ATTRIB_DATA(ctypes.Structure):
                _fields_ = [
                    ("Attribute", ctypes.c_int),
                    ("Data", ctypes.c_void_p),
                    ("SizeOfData", ctypes.c_size_t),
                ]

            accent = ACCENT_POLICY()
            accent.AccentState = 3
            accent.GradientColor = 0xD0F6F9FF
            data = WINDOW_COMPOSITION_ATTRIB_DATA()
            data.Attribute = 19
            data.Data = ctypes.cast(ctypes.pointer(accent), ctypes.c_void_p)
            data.SizeOfData = ctypes.sizeof(accent)

            set_attr = ctypes.windll.user32.SetWindowCompositionAttribute
            set_attr.argtypes = [ctypes.c_void_p, ctypes.POINTER(WINDOW_COMPOSITION_ATTRIB_DATA)]
            set_attr.restype = ctypes.c_int
            set_attr(hwnd, ctypes.byref(data))
        except Exception:
            pass

    def _cleanup_known_noise(self):
        self.kb.delete_matching("performance_slow", ["brightness", "volume"])

    def _seed_signature_defaults(self, signature: str):
        if signature == "drivers_missing":
            self.kb.seed(
                signature,
                {
                    "label": "Open Device Manager",
                    "kind": "cmd",
                    "command": ["cmd", "/c", "start", "", "devmgmt.msc"],
                    "requires_admin": False,
                    "reason": "Open Device Manager to review devices with warning icons.",
                },
            )
        elif signature == "hardware_temp":
            self.kb.seed(
                signature,
                {
                    "label": "Open Task Manager performance tab",
                    "kind": "cmd",
                    "command": ["taskmgr"],
                    "requires_admin": False,
                    "reason": "Open Task Manager for a quick live performance view.",
                },
            )

    def _ui(self):
        hero = ttk.Frame(self.root, style="Hero.TFrame", padding=(22, 18))
        hero.pack(fill="x", padx=18, pady=(18, 12))

        title_wrap = ttk.Frame(hero, style="Hero.TFrame")
        title_wrap.pack(side="left", fill="x", expand=True)
        ttk.Label(title_wrap, text="SmartFix OS Agent", style="HeroTitle.TLabel").pack(anchor="w")
        ttk.Label(
            title_wrap,
            text="Desktop assistant for troubleshooting, installs, diagnostics, and live actions.",
            style="HeroSub.TLabel",
        ).pack(anchor="w", pady=(6, 0))

        status_wrap = ttk.Frame(hero, style="Hero.TFrame")
        status_wrap.pack(side="right")
        ttk.Label(status_wrap, textvariable=self.api_status_var, style="Pill.TLabel").pack(anchor="e")
        ttk.Label(status_wrap, textvariable=self.session_status_var, style="HeroSub.TLabel").pack(anchor="e", pady=(8, 0))

        shell = ttk.Frame(self.root, style="App.TFrame")
        shell.pack(fill="both", expand=True, padx=18, pady=(0, 18))

        query_card = tk.Frame(shell, bg="#eef3f9", highlightthickness=1, highlightbackground="#f8fbff")
        query_card.pack(fill="x", pady=(0, 14))

        query_head = tk.Frame(query_card, bg="#eef3f9")
        query_head.pack(fill="x", padx=16, pady=(14, 4))
        tk.Label(query_head, text="Describe What You Want", bg="#eef3f9", fg="#102033", font=("Bahnschrift SemiBold", 12)).pack(anchor="w")
        tk.Label(
            query_head,
            text="Use natural language: troubleshoot, install apps, play media, or inspect the system.",
            bg="#eef3f9",
            fg="#64748b",
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(4, 0))

        self.query_box = tk.Text(
            query_card,
            height=5,
            bg="#f5f8fd",
            fg="#0f172a",
            insertbackground="#0f172a",
            relief="flat",
            wrap="word",
            font=("Consolas", 12),
            padx=12,
            pady=10,
        )
        self.query_box.pack(fill="x", padx=16, pady=(8, 12))

        action_rows = tk.Frame(query_card, bg="#eef3f9")
        action_rows.pack(fill="x", padx=16, pady=(0, 14))

        primary_row = ttk.Frame(action_rows, style="Card.TFrame")
        primary_row.pack(fill="x")
        ttk.Button(primary_row, text="Chat Reply", style="Accent.TButton", command=self.chat_reply).pack(side="left")
        ttk.Button(primary_row, text="Analyze", style="Neutral.TButton", command=self.analyze).pack(side="left", padx=8)
        ttk.Button(primary_row, text="Auto Diagnose", style="Neutral.TButton", command=self.auto_diagnose).pack(side="left")
        ttk.Button(primary_row, text="Run Suggested", style="Accent.TButton", command=self.run_suggested_action).pack(side="left", padx=8)
        ttk.Button(primary_row, text="Run Selected", style="Neutral.TButton", command=self.apply_fix).pack(side="left")
        ttk.Button(primary_row, text="Run As Admin", style="Neutral.TButton", command=self.apply_fix_as_admin).pack(side="left", padx=8)

        secondary_row = ttk.Frame(action_rows, style="Card.TFrame")
        secondary_row.pack(fill="x", pady=(10, 0))
        ttk.Button(secondary_row, text="API Status", style="Ghost.TButton", command=self.show_api_status).pack(side="left")
        ttk.Button(secondary_row, text="Live Panel", style="Ghost.TButton", command=self.open_live_panel).pack(side="left", padx=8)
        ttk.Button(secondary_row, text="Clear Session", style="Ghost.TButton", command=self.clear_session).pack(side="left")
        ttk.Button(secondary_row, text="Mark Worked", style="Ghost.TButton", command=lambda: self.feedback(True)).pack(side="left", padx=8)
        ttk.Button(secondary_row, text="Mark Failed", style="Ghost.TButton", command=lambda: self.feedback(False)).pack(side="left")

        content = ttk.Frame(shell, style="App.TFrame")
        content.pack(fill="both", expand=True)
        content.grid_columnconfigure(0, weight=3)
        content.grid_columnconfigure(1, weight=5)
        content.grid_rowconfigure(0, weight=1)

        solutions_card = tk.Frame(content, bg="#eef3f9", highlightthickness=1, highlightbackground="#f8fbff")
        solutions_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        tk.Label(solutions_card, text="Action Queue", bg="#eef3f9", fg="#102033", font=("Bahnschrift SemiBold", 12)).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(
            solutions_card,
            text="Ranked actions you can run directly or mark as helpful.",
            bg="#eef3f9",
            fg="#64748b",
            font=("Segoe UI", 9),
        ).pack(anchor="w", padx=16, pady=(0, 10))
        self.listbox = tk.Listbox(
            solutions_card,
            height=18,
            bg="#f6f9fe",
            fg="#0f172a",
            selectbackground="#0f766e",
            selectforeground="#ffffff",
            relief="flat",
            activestyle="none",
            font=("Segoe UI", 10),
            bd=0,
        )
        self.listbox.pack(fill="both", expand=True, padx=16, pady=(0, 16))

        logs_card = tk.Frame(content, bg="#eef3f9", highlightthickness=1, highlightbackground="#f8fbff")
        logs_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        tk.Label(logs_card, text="Activity Feed", bg="#eef3f9", fg="#102033", font=("Bahnschrift SemiBold", 12)).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(
            logs_card,
            text="Live reasoning, command output, and assistant responses.",
            bg="#eef3f9",
            fg="#64748b",
            font=("Segoe UI", 9),
        ).pack(anchor="w", padx=16, pady=(0, 10))
        self.logs = tk.Text(
            logs_card,
            bg="#162033",
            fg="#f3f7ff",
            insertbackground="#f3f7ff",
            relief="flat",
            wrap="word",
            font=("Consolas", 11),
            padx=14,
            pady=12,
        )
        self.logs.pack(fill="both", expand=True, padx=16, pady=(0, 16))

    def log(self, text: str):
        self.logs.insert(tk.END, text + "\n")
        self.logs.see(tk.END)

    def _solution_label(self, row):
        action = normalize_action(row["solution"])
        if action["kind"] in {"cmd", "powershell"}:
            suffix = " [Admin]" if action.get("requires_admin") else ""
            return f"[{row['score']:.2f}] {action['label']}{suffix}"
        return f"[{row['score']:.2f}] {action['label']}"

    def refresh_list(self):
        self.listbox.delete(0, tk.END)
        for row in self.current_solutions:
            self.listbox.insert(tk.END, self._solution_label(row))

    def show_api_status(self):
        ok, msg = get_api_status()
        self.api_status_var.set(("Gemini ready" if ok else "Gemini not ready") + " | " + msg[:80])
        self.log("[Gemini] " + ("OK: " if ok else "NOT READY: ") + msg)

    def _set_agent_message(self, message: str):
        self.last_agent_message = (message or "").strip()
        if message:
            self.log("Agent: " + message)

    def _speak_text(self, text: str):
        cleaned = (text or "").strip()
        if not cleaned:
            return False, "There is no agent reply to speak yet."

        escaped = cleaned.replace("'", "''")
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$voice.Speak('{escaped}')"
        )
        try:
            subprocess.Popen(["powershell", "-NoProfile", "-Command", script])
            return True, "Speaking the latest agent reply."
        except Exception as ex:
            return False, f"Text-to-speech failed: {ex}"

    def speak_last_response(self):
        ok, message = self._speak_text(self.last_agent_message)
        self.log(("[Voice] " if ok else "[Voice Error] ") + message)

    def clear_session(self):
        self.logs.delete("1.0", tk.END)
        self.listbox.delete(0, tk.END)
        self.current_solutions = []
        self.pending_actions = []
        self.last_solution = ""
        self.current_signature = ""
        self.last_agent_message = ""
        self.session_status_var.set("Session cleared")
        self.log("Session cleared.")
        self._update_live_status()

    def _update_live_status(self):
        if self.live_status_var is None:
            return
        state = "Paused" if self.live_paused else "Listening"
        mic = "Mic on" if self.mic_enabled else "Mic muted"
        cam = "Camera on" if self.camera_enabled else "Camera blocked"
        self.live_status_var.set(f"{state} | {mic} | {cam}")

    def toggle_live_pause(self):
        self.live_paused = not self.live_paused
        self._update_live_status()
        self.session_status_var.set("Live paused" if self.live_paused else "Live active")
        self.log("[Live] " + ("Live interaction paused." if self.live_paused else "Live interaction resumed."))

    def toggle_mic(self):
        self.mic_enabled = not self.mic_enabled
        self._update_live_status()
        self.session_status_var.set("Mic enabled" if self.mic_enabled else "Mic muted")
        self.log("[Live] " + ("Microphone enabled." if self.mic_enabled else "Microphone muted."))

    def toggle_camera(self):
        self.camera_enabled = not self.camera_enabled
        self._update_live_status()
        self.session_status_var.set("Camera enabled" if self.camera_enabled else "Camera blocked")
        self.log("[Live] " + ("Camera enabled for live mode." if self.camera_enabled else "Camera blocked in live mode."))

    def submit_live_message(self):
        if self.live_input is None:
            return
        query = self.live_input.get().strip()
        if not query:
            return
        self.query_box.delete("1.0", tk.END)
        self.query_box.insert("1.0", query)
        self.live_input.delete(0, tk.END)
        self.chat_reply()
        self.speak_last_response()

    def open_live_panel(self):
        if self.live_window is not None and self.live_window.winfo_exists():
            self.live_window.deiconify()
            self.live_window.lift()
            self.live_window.focus_force()
            return

        live = tk.Toplevel(self.root)
        live.title("SmartFix Live")
        live.geometry("420x220")
        live.attributes("-topmost", True)
        live.resizable(False, False)
        self.live_window = live

        def close_live():
            self.live_window = None
            self.live_status_var = None
            self.live_input = None
            live.destroy()

        live.protocol("WM_DELETE_WINDOW", close_live)

        tk.Label(live, text="SmartFix Live", font=("Segoe UI", 14, "bold")).pack(pady=(10, 4))
        tk.Label(live, text="Compact live panel for fast interaction", font=("Segoe UI", 9)).pack()

        self.live_status_var = tk.StringVar()
        self._update_live_status()
        tk.Label(live, textvariable=self.live_status_var, font=("Segoe UI", 9, "bold")).pack(pady=(8, 10))

        self.live_input = tk.Entry(live, font=("Segoe UI", 10))
        self.live_input.pack(fill="x", padx=12)
        self.live_input.bind("<Return>", lambda _event: self.submit_live_message())

        row1 = tk.Frame(live)
        row1.pack(fill="x", padx=12, pady=(10, 6))
        tk.Button(row1, text="Send", width=10, command=self.submit_live_message).pack(side="left")
        tk.Button(row1, text="Speak", width=10, command=self.speak_last_response).pack(side="left", padx=6)
        tk.Button(row1, text="Pause/Resume", width=12, command=self.toggle_live_pause).pack(side="left")

        row2 = tk.Frame(live)
        row2.pack(fill="x", padx=12)
        tk.Button(row2, text="Mic On/Off", width=10, command=self.toggle_mic).pack(side="left")
        tk.Button(row2, text="Cam On/Off", width=10, command=self.toggle_camera).pack(side="left", padx=6)
        tk.Button(row2, text="Clear", width=10, command=self.clear_session).pack(side="left")

    @staticmethod
    def _ps_quote(value: str) -> str:
        return "'" + value.replace("'", "''") + "'"

    @staticmethod
    def _build_app_search_action(subject: str, app_name: str, window_title: str, shortcut: str, label: str, attempt_play: bool = False):
        quoted_subject = SmartFixApp._ps_quote(subject)
        quoted_app = SmartFixApp._ps_quote(app_name)
        quoted_title = SmartFixApp._ps_quote(window_title)
        playback_tail = ""
        if attempt_play:
            playback_tail = (
                " ; Start-Sleep -Seconds 2; "
                "$ws.SendKeys('{TAB}'); "
                "Start-Sleep -Milliseconds 300; "
                "$ws.SendKeys('{TAB}'); "
                "Start-Sleep -Milliseconds 300; "
                "$ws.SendKeys('~'); "
                "Start-Sleep -Milliseconds 800; "
                "$ws.SendKeys(' ')"
            )
        script = (
            f"$term = {quoted_subject}; "
            "Set-Clipboard -Value $term; "
            f"Start-Process {quoted_app}; "
            "Start-Sleep -Seconds 4; "
            "$ws = New-Object -ComObject WScript.Shell; "
            f"if ($ws.AppActivate({quoted_title})) {{ "
            f"$ws.SendKeys('{shortcut}'); "
            "Start-Sleep -Milliseconds 500; "
            "$ws.SendKeys('^v'); "
            "Start-Sleep -Milliseconds 250; "
            "$ws.SendKeys('~')"
            f"{playback_tail} "
            "} else { throw 'Could not activate the app window for search automation.' }"
        )
        return {
            "label": f"{label}: {subject}",
            "kind": "powershell",
            "command": script,
            "requires_admin": False,
            "reason": f"Open the local {label.split(':')[0].split()[-1]} app and search for {subject}.",
        }


    @staticmethod
    def _system_control_action_from_query(query: str):
        q = query.strip()
        lowered = q.lower()

        def extract_percent(text: str):
            digits = "".join(ch if ch.isdigit() else " " for ch in text).split()
            if not digits:
                return None
            value = int(digits[0])
            return max(0, min(100, value))

        if "brightness" in lowered and any(token in lowered for token in ("set", "change", "increase", "decrease")):
            value = extract_percent(lowered)
            if value is not None:
                action = {
                    "label": f"Set brightness to {value}%",
                    "kind": "powershell",
                    "command": (
                        "$methods = Get-WmiObject -Namespace root\\wmi -Class WmiMonitorBrightnessMethods -ErrorAction SilentlyContinue; "
                        f"if ($methods) {{ $methods.WmiSetBrightness(1, {value}) }} else {{ Write-Output 'Brightness control is not supported on this display.' }}"
                    ),
                    "requires_admin": False,
                    "reason": f"Set the display brightness to {value} percent.",
                }
                return {
                    "signature": f"system_control::brightness::{value}",
                    "response": f"I can set your screen brightness to {value}%.",
                    "actions": [action],
                }

        if "volume" in lowered and any(token in lowered for token in ("set", "change", "mute", "unmute")):
            value = extract_percent(lowered)
            if "mute" in lowered and value is None:
                value = 0
            if value is not None:
                action = {
                    "label": f"Set system volume to {value}%",
                    "kind": "manual",
                    "command": "",
                    "requires_admin": False,
                    "reason": f"Set the Windows output volume to {value} percent.",
                }
                return {
                    "signature": f"system_control::volume::{value}",
                    "response": f"I recognized that as a direct system control request for volume {value}%.",
                    "actions": [action],
                }

        return None

    @staticmethod
    def _media_action_from_query(query: str):
        q = query.strip()
        lowered = q.lower()

        service_patterns = {
            "apple music": {
                "verbs": ("play ", "open "),
                "label": "Search in Apple Music app",
                "app_alias": "AppleMusic.exe",
                "window_title": "Apple Music",
                "shortcut": "^f",
                "web_base": "https://music.apple.com/us/search?term={}",
            },
            "spotify": {
                "verbs": ("play ", "open "),
                "label": "Search in Spotify app",
                "app_alias": "Spotify.exe",
                "window_title": "Spotify",
                "shortcut": "^l",
                "web_base": "https://open.spotify.com/search/{}",
            },
            "netflix": {
                "verbs": ("play ", "watch ", "open "),
                "label": "Open Netflix search in browser",
                "app_alias": "Netflix.exe",
                "window_title": "Netflix",
                "shortcut": "^l",
                "web_base": "https://www.netflix.com/search?q={}",
            },
        }

        for service, config in service_patterns.items():
            marker = f" on {service}"
            if marker not in lowered:
                continue

            service_index = lowered.rfind(marker)
            raw_subject = q[:service_index].strip()
            requested_verb = "open"
            subject = raw_subject
            for verb in config["verbs"]:
                if raw_subject.lower().startswith(verb):
                    requested_verb = verb.strip()
                    subject = raw_subject[len(verb):].strip()
                    break

            if not subject:
                return None

            encoded = quote_plus(subject)
            signature = f"media::{service}::{subject.lower()}"
            app_alias = config["app_alias"]
            if shutil.which(app_alias):
                attempt_play = requested_verb in {"play", "watch"}
                action = SmartFixApp._build_app_search_action(
                    subject,
                    app_alias,
                    config["window_title"],
                    config["shortcut"],
                    config["label"],
                    attempt_play=attempt_play,
                )
                if attempt_play:
                    response = (
                        f"I can open the local {service.title()} app, search for '{subject}', and try to start the top result. "
                        "This is a best-effort desktop automation, so app layout changes can affect it."
                    )
                else:
                    response = f"I can open the local {service.title()} app and search for '{subject}'."
                return {"signature": signature, "response": response, "action": action}

            url = config["web_base"].format(encoded)
            fallback_label = config["label"]
            if service == "netflix":
                response = (
                    f"I couldn't find a local Netflix app on this PC, so I'll open Netflix search for '{subject}' in your browser instead. "
                    "Desktop browser automation for autoplay is not reliable enough to fake a real app play action."
                )
            else:
                response = (
                    f"I couldn't find the local {service.title()} app alias on this PC, so I'll open search results for '{subject}' in your browser instead."
                )
            action = {
                "label": f"Open in {service.title()}: {subject}",
                "kind": "cmd",
                "command": ["cmd", "/c", "start", "", url],
                "requires_admin": False,
                "reason": f"Open {service.title()} search results for {subject}.",
            }
            return {"signature": signature, "response": response, "action": action, "fallback": fallback_label}

        return None

    @staticmethod
    def _installer_action_from_query(query: str):
        q = query.strip()
        lowered = q.lower()
        if not lowered.startswith(("install ", "download and install ", "setup ")):
            return None

        target = q
        for prefix in ("download and install ", "install ", "setup "):
            if lowered.startswith(prefix):
                target = q[len(prefix):].strip()
                break

        if not target:
            return None

        target_lower = target.lower()
        known_installers = {
            "valorant": {
                "label": "Download and launch VALORANT installer",
                "download_url": "https://valorant.secure.dyn.riotcdn.net/channels/public/x/installer/current/live.live.eu.exe",
                "official_page": "https://playvalorant.com/en-gb/download/",
                "filename": "Install_VALORANT.exe",
                "source_note": "Official Riot download page",
            },
        }

        if target_lower not in known_installers:
            close = difflib.get_close_matches(target_lower, known_installers.keys(), n=1, cutoff=0.75)
            if close:
                target_lower = close[0]
                target = target_lower

        if target_lower in known_installers:
            config = known_installers[target_lower]
            download_url = SmartFixApp._ps_quote(config["download_url"])
            destination = SmartFixApp._ps_quote("%USERPROFILE%\\Downloads\\" + config["filename"])
            official_page = config["official_page"]
            script = (
                f"$url = {download_url}; "
                f"$dest = [Environment]::ExpandEnvironmentVariables({destination}); "
                "Invoke-WebRequest -Uri $url -OutFile $dest; "
                "Start-Process $dest"
            )
            response = (
                f"I can download the official {target} installer and launch it. "
                f"Your disk is still quite full, so the install may fail if free space runs out. Source: {config['source_note']} ({official_page})."
            )
            action = {
                "label": config["label"],
                "kind": "powershell",
                "command": script,
                "requires_admin": False,
                "reason": f"Download the official {target} installer and run it.",
            }
            return {
                "signature": f"install::{target_lower}",
                "response": response,
                "actions": [action],
            }

        search_url = f"https://www.google.com/search?q={quote_plus(target + ' official download windows')}"
        response = f"I don't have a built-in installer flow for {target}, so I can open an official-download search for you."
        action = {
            "label": f"Search official download for {target}",
            "kind": "cmd",
            "command": ["cmd", "/c", "start", "", search_url],
            "requires_admin": False,
            "reason": f"Open browser results for the official Windows download of {target}.",
        }
        return {
            "signature": f"install::{target_lower}",
            "response": response,
            "actions": [action],
        }

    @staticmethod
    def _out_of_scope_message(query: str):
        q = query.lower()
        media_words = ["apple music", "spotify", "youtube", "song", "music", "play ", "netflix", "movie", "video"]
        if any(word in q for word in media_words):
            return (
                "That looks like a media/app request, not a system troubleshooting issue. "
                "SmartFix is focused on diagnosing Windows/system problems, so I won't force this into a fake error match."
            )
        return ""

    def _local_chat_fallback(self, query: str):
        control_request = self._system_control_action_from_query(query)
        if control_request:
            self.current_signature = control_request["signature"]
            self.pending_actions = control_request["actions"]
            self.last_solution = ""
            self.current_solutions = [{"solution": action, "score": 1.0} for action in control_request["actions"]]
            self.refresh_list()
            self._set_agent_message(control_request["response"])
            self.log("Suggested actions:")
            for i, action in enumerate(control_request["actions"], start=1):
                normalized = normalize_action(action)
                self.log(f"  {i}. {normalized['label']} [{normalized['kind']}]")
            return

        out_of_scope = self._out_of_scope_message(query)
        if out_of_scope:
            self.log("=" * 56)
            self.log("Issue routing skipped: request is outside troubleshooting scope.")
            self._set_agent_message(out_of_scope)
            self.pending_actions = []
            return

        info = self.classifier.classify(query)
        self.current_signature = info["signature"]
        self.kb.seed(self.current_signature, info["baseline_solution"])
        self._seed_signature_defaults(self.current_signature)
        self.current_solutions = self.kb.top(self.current_signature, limit=10)
        self.refresh_list()

        quick = [normalize_action(x["solution"])["label"] for x in self.current_solutions[:3]]
        response = (
            f"I think this is '{info['issue']}' ({info['category']}, confidence {info['confidence']}). "
            "Try these steps first:\n- " + "\n- ".join(quick)
        )
        return response

    def chat_reply(self):
        query = self.query_box.get("1.0", tk.END).strip()
        if not query:
            messagebox.showwarning("SmartFix", "Please enter your problem first.")
            return

        self.log("=" * 56)
        self.log("You: " + query)

        control_request = self._system_control_action_from_query(query)
        if control_request:
            self.current_signature = control_request["signature"]
            self.pending_actions = control_request["actions"]
            self.last_solution = ""
            self.current_solutions = [{"solution": action, "score": 1.0} for action in control_request["actions"]]
            self.refresh_list()
            self._set_agent_message(control_request["response"])
            self.log("Suggested actions:")
            for i, action in enumerate(control_request["actions"], start=1):
                normalized = normalize_action(action)
                self.log(f"  {i}. {normalized['label']} [{normalized['kind']}]")
            self.log("Use 'Run Suggested' or 'Run Selected' to execute it.")
            return

        control_request = self._system_control_action_from_query(query)
        if control_request:
            self.current_signature = control_request["signature"]
            self.pending_actions = control_request["actions"]
            self.last_solution = ""
            self.current_solutions = [{"solution": action, "score": 1.0} for action in control_request["actions"]]
            self.refresh_list()
            self.log("=" * 56)
            self.log("System control request detected.")
            self._set_agent_message(control_request["response"])
            return

        installer_request = self._installer_action_from_query(query)
        if installer_request:
            self.current_signature = installer_request["signature"]
            self.pending_actions = installer_request["actions"]
            self.last_solution = ""
            self.current_solutions = [{"solution": action, "score": 1.0} for action in installer_request["actions"]]
            self.refresh_list()
            self._set_agent_message(installer_request["response"])
            self.log("Suggested actions:")
            for i, action in enumerate(installer_request["actions"], start=1):
                normalized = normalize_action(action)
                self.log(f"  {i}. {normalized['label']} [{normalized['kind']}]")
            self.log("Use 'Run Suggested' or 'Run Selected' to execute it.")
            return

        media_request = self._media_action_from_query(query)
        if media_request:
            self.current_signature = media_request["signature"]
            self.pending_actions = [media_request["action"]]
            self.last_solution = ""
            self.current_solutions = [{"solution": media_request["action"], "score": 1.0}]
            self.refresh_list()
            self._set_agent_message(media_request["response"])
            self.log("Suggested actions:")
            action = normalize_action(media_request["action"])
            kind = action["kind"]
            self.log(f"  1. {action['label']} [{kind}]")
            self.log("Use 'Run Suggested' or 'Run Selected' to open it.")
            return

        out_of_scope = self._out_of_scope_message(query)
        if out_of_scope:
            self.log("Agent: " + out_of_scope)
            self.pending_actions = []
            return

        info = self.classifier.classify(query)
        self.current_signature = info["signature"]
        self.kb.seed(self.current_signature, info["baseline_solution"])

        health = get_health()
        local = self.kb.top(self.current_signature, limit=5)
        context = {
            "issue_match": info,
            "health": health,
            "local_solutions": [x["solution"] for x in local],
        }

        chat = chat_with_agent(query, context)
        if chat["ok"]:
            self._set_agent_message(chat["response"] or "I analyzed your issue.")
            self.pending_actions = chat["actions"]
            if self.pending_actions:
                self.log("Suggested actions:")
                for i, action in enumerate(self.pending_actions, start=1):
                    normalized = normalize_action(action)
                    label = normalized["label"]
                    kind = normalized["kind"]
                    admin = " | admin" if normalized.get("requires_admin") else ""
                    self.log(f"  {i}. {label} [{kind}{admin}]")
                    self.kb.seed(self.current_signature, normalized)
                self.log("Use 'Run Suggested' or 'Run As Admin' for executable actions.")
        else:
            self._set_agent_message("API unavailable -> using local reasoning.")
            self.log("API error: " + chat["error"])
            fallback = self._local_chat_fallback(query)
            if fallback:
                self._set_agent_message(fallback)

        self.current_solutions = self.kb.top(self.current_signature, limit=12)
        self.refresh_list()

    @staticmethod
    def _is_startup_query(query: str, signature: str) -> bool:
        q = query.lower()
        keywords = [
            "boot",
            "startup",
            "start up",
            "slow start",
            "high boot time",
            "takes long to start",
            "login slow",
        ]
        return signature.startswith("performance") or any(k in q for k in keywords)

    def _log_startup_analysis(self, query: str = ""):
        apps = get_startup_apps(limit=50)
        if not apps:
            self.log("Startup scan: no startup apps found or access denied.")
            return

        self.log(f"Startup scan: found {len(apps)} configured startup apps.")

        q = (query or "").lower()
        request_all = (
            "name all" in q
            or "list all" in q
            or "all startup" in q
            or "all entries" in q
        )

        display_apps = apps if request_all else apps[:12]
        self.log("All startup entries:" if request_all else "Top startup entries:")
        for app in display_apps:
            self.log(f" - {app['name']} | {app['location']}")

        if (not request_all) and len(apps) > 12:
            self.log(f"... and {len(apps) - 12} more startup entries. Type 'name all startup entries' to print all.")

        heavy = recommend_heavy_startup_apps(apps, top_n=6)
        if heavy:
            self.log("Heavy running apps that are good disable candidates:")
            names = []
            for item in heavy:
                self.log(f" - {item['app']} (~{item['rss_mb']} MB RAM)")
                names.append(item["app"])

            recommendation = "Disable these from Task Manager > Startup Apps first: " + ", ".join(names)
            self.kb.seed(self.current_signature, recommendation)
        else:
            self.log("No clearly heavy running startup app detected right now.")
            self.kb.seed(
                self.current_signature,
                "Open Task Manager > Startup apps, sort by Startup impact, and disable non-essential high impact apps.",
            )

    def auto_diagnose(self):
        report = auto_diagnose_issues()
        self.current_signature = "auto_diagnose"

        self.log("=" * 56)
        self.log("Auto Diagnose started...")
        self.log(
            f"Health: CPU {report['health']['cpu']}% | RAM {report['health']['ram']}% | Disk {report['health']['disk']}%"
        )
        self.log(f"Network: {'Online' if report['is_online'] else 'Offline/Unreachable'}")
        self.log(f"Startup entries found: {len(report['startup_apps'])}")

        if report["heavy_startup"]:
            self.log("Heavy startup-related running apps:")
            for item in report["heavy_startup"]:
                self.log(f" - {item['app']} (~{item['rss_mb']} MB RAM)")

        if not report["findings"]:
            self.kb.seed(
                self.current_signature,
                "No critical issue detected in auto-diagnose. Keep startup apps minimal and monitor Task Manager.",
            )
            self.log("No critical issue detected.")
        else:
            self.log("Detected issues:")
            for issue in report["findings"]:
                self.log(f" - {issue['title']}")
                for rec in issue["recommendations"]:
                    self.kb.seed(self.current_signature, rec)

        self.current_solutions = self.kb.top(self.current_signature, limit=12)
        self.refresh_list()

    def analyze(self):
        query = self.query_box.get("1.0", tk.END).strip()
        if not query:
            messagebox.showwarning("SmartFix", "Please enter your problem first.")
            return

        installer_request = self._installer_action_from_query(query)
        if installer_request:
            self.current_signature = installer_request["signature"]
            self.pending_actions = installer_request["actions"]
            self.last_solution = ""
            self.current_solutions = [{"solution": action, "score": 1.0} for action in installer_request["actions"]]
            self.refresh_list()
            self.log("=" * 56)
            self.log("Installer request detected.")
            self._set_agent_message(installer_request["response"])
            return

        media_request = self._media_action_from_query(query)
        if media_request:
            self.current_signature = media_request["signature"]
            self.pending_actions = [media_request["action"]]
            self.last_solution = ""
            self.current_solutions = [{"solution": media_request["action"], "score": 1.0}]
            self.refresh_list()
            self.log("=" * 56)
            self.log("Media request detected.")
            self._set_agent_message(media_request["response"])
            return

        self.pending_actions = []
        info = self.classifier.classify(query)
        self.current_signature = info["signature"]

        health = get_health()
        self.kb.seed(self.current_signature, info["baseline_solution"])

        if self._is_startup_query(query, self.current_signature):
            self._log_startup_analysis(query)

        local = self.kb.top(self.current_signature, limit=6)
        actions, api_err = get_chatgpt_solutions_with_status(
            query,
            self.current_signature,
            health,
            [x["solution"] for x in local],
        )
        for action in actions:
            self.kb.seed(self.current_signature, action)

        self.current_solutions = self.kb.top(self.current_signature, limit=12)
        self.refresh_list()

        self.log("=" * 56)
        self.log(f"Issue: {info['issue']} ({info['category']}) | confidence={info['confidence']}")
        self.log(f"Health: CPU {health['cpu']}% | RAM {health['ram']}% | Disk {health['disk']}%")
        if api_err:
            self.log("Gemini API error: " + api_err)
            self.log("Using local KB only.")
        else:
            self.log("Gemini returned structured solution actions.")

    def selected_solution(self):
        idx = self.listbox.curselection()
        if not idx:
            return None
        return self.current_solutions[idx[0]]["solution"]

    def _run_action(self, action, as_admin=False):
        runner = run_safe_as_admin if as_admin else run_safe
        result = runner(action)
        normalized = normalize_action(action)
        self.last_solution = action

        self.session_status_var.set("Action executed")
        self.log("-" * 56)
        self.log(("Running as admin: " if as_admin else "Running: ") + normalized["label"])
        self.log(f"Executed: {result.get('executed')}")
        if result.get("command"):
            self.log(f"Command: {result['command']}")
        self.log("Result: " + result.get("message", ""))

    def run_suggested_action(self):
        if not self.pending_actions:
            messagebox.showinfo("SmartFix", "No pending chatbot actions. Use Chat Reply first.")
            return
        self._run_action(self.pending_actions[0], as_admin=False)

    def apply_fix(self):
        solution = self.selected_solution()
        if solution is None:
            messagebox.showwarning("SmartFix", "Select a solution first.")
            return
        self._run_action(solution, as_admin=False)

    def apply_fix_as_admin(self):
        solution = self.selected_solution() or (self.pending_actions[0] if self.pending_actions else None)
        if solution is None:
            messagebox.showwarning("SmartFix", "Select a solution first or use Chat Reply to get an action.")
            return
        self._run_action(solution, as_admin=True)

    def feedback(self, worked: bool):
        if not self.current_signature:
            messagebox.showwarning("SmartFix", "Analyze or chat first.")
            return

        solution = self.last_solution or self.selected_solution()
        if solution is None:
            messagebox.showwarning("SmartFix", "Select or run a solution first.")
            return

        self.kb.feedback(self.current_signature, solution, worked)
        self.current_solutions = self.kb.top(self.current_signature, limit=12)
        self.refresh_list()
        self.session_status_var.set("Feedback recorded")
        self.log(f"Feedback saved: {'WORKED' if worked else 'FAILED'} -> {normalize_action(solution)['label']}")


def main():
    root = tk.Tk()
    SmartFixApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

