import csv
import json
import random
import threading
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    from .theme import *
    from .config_dialog import *
    from .assistant import SimulationGuide
    from .llm import ModelError
except ImportError:
    from ui.theme import *
    from ui.config_dialog import *
    from ui.assistant import SimulationGuide
    from ui.llm import ModelError

# Shared path to the configs directory
CONFIGS_DIR = Path(__file__).resolve().parent.parent / "configs"
DEFAULT_CONFIG_PATH = CONFIGS_DIR / "default.json"
 
try:  # Support ``python -m pythonFiles.main`` and repo-root imports.
    from pythonFiles.world import World
    from pythonFiles.population import Population
    from pythonFiles.config import building_names
    from pythonFiles.disease import (
        DISEASES, disease_name, disease_pattern, disease_progress,
        introduce_disease, is_immune, refresh_diseases,
        contagiousness_from_r0, register_custom_disease,
    )
except ImportError:
    try:  # Support ``python main.py`` from the pythonFiles directory.
        from world import World
        from population import Population
        from config import building_names
        from disease import (
            DISEASES, disease_name, disease_pattern, disease_progress,
            introduce_disease, is_immune, refresh_diseases,
            contagiousness_from_r0, register_custom_disease,
        )
    except ImportError:  # Direct package-relative fallback for some older layouts.
        from ..world import World
        from ..population import Population
        from ..config import building_names
        from ..disease import (
            DISEASES, disease_name, disease_pattern, disease_progress,
            introduce_disease, is_immune, refresh_diseases,
            contagiousness_from_r0, register_custom_disease,
        )

try:
    from ..simulation_log import quiet_mode_enabled, performance_setting
except ImportError:
    try:
        from pythonFiles.simulation_log import quiet_mode_enabled, performance_setting
    except ImportError:
        from simulation_log import quiet_mode_enabled, performance_setting

TIME_INTERVALS = {
    "Day": 1,
    "Week": 7,
    "Month": 30,
    "3 Months": 90,
    "6 Months": 180,
    "1 Year": 365.25,
}
 

 
 
def agent_status(agent):
    """Pick the single most important thing about an agent right now."""
    if agent.hospitalized_at is not None:
        return "Hospitalized"
    if agent.diseases:
        return "Sick"
    if agent.hunger < 25:
        return "Hungry"
    if agent.schooling_at is not None:
        return "In school"
    if agent.job:
        return "Employed"
    return "Unemployed"


def agent_group_status(agents):
    """Show the highest-priority status among agents sharing one map cell."""
    priority = (
        "Hospitalized", "Sick", "Hungry", "In school", "Employed",
        "Unemployed",
    )
    statuses = {agent_status(agent) for agent in agents}
    return next(status for status in priority if status in statuses)


class SimulationWindow:
    def __init__(self, root):
        self.root = root
        root.title("Social Simulation")
        root.geometry("1280x800")
        root.minsize(980, 620)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close_window)
 
        # Simulation state
        self.world = None
        self.population = None
        self.running = False
        self.after_id = None
        self.batch_remaining = 0
        self.batch_start = 1
        self.final_reported = False
        self.buildings = []        # cached [(row, col, type)] so drawing is fast
        self.history = {"health": [], "wealth": []}
        self.current_config = None 
 
        # View state
        self.view = "map"          # "map" or "wealth"
        self.selected_id = None
        self.fit = True            # auto-fit the map to the window
        self.cell = 8.0            # pixels per grid cell
        self.off_x = self.off_y = 0.0
        self._drag = None
        self._moved = False
        self._tree_guard = False
        self.duration_amount = tk.StringVar(value="")
        self.duration_unit = tk.StringVar(value="1 Year")
        self.step_unit = tk.StringVar(value="1 Year")
 
        self._setup_style()
        self._build_toolbar()
        self._build_body()
        self._build_status_bar()
        self.canvas.bind("<Configure>", lambda _e: self.draw())
        root.after(50, self.open_config_and_reset)
 
    # ------------------------------------------------------------ 2. layout
    def _setup_style(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=TEXT, font=(FONT, 10))
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("TButton", background=CARD, foreground=TEXT,
                        borderwidth=0, padding=(12, 6), focusthickness=0)
        style.map("TButton", background=[("active", BORDER)])
        style.configure("Accent.TButton", background=ACCENT,
                        foreground="#06101f", font=(FONT, 10, "bold"))
        style.map("Accent.TButton", background=[("active", "#7dd3fc")])
        style.configure("TEntry", fieldbackground=CARD, foreground=TEXT,
                        insertcolor=TEXT, borderwidth=1, padding=(6, 4),
                        relief="solid")
        style.configure("Time.TEntry", fieldbackground=CARD, foreground=TEXT,
                        insertcolor=TEXT, borderwidth=1, padding=(6, 4),
                        relief="solid")
        style.configure(
            "Time.TCombobox", fieldbackground=PANEL, background=CARD,
            foreground=TEXT, arrowcolor=TEXT, borderwidth=1, padding=(8, 4),
            relief="solid",
        )
        style.map(
            "Time.TCombobox",
            fieldbackground=[("readonly", PANEL), ("disabled", PANEL)],
            foreground=[("readonly", TEXT), ("disabled", MUTED)],
        )
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.root.option_add("*TCombobox*Listbox.selectForeground", BG)
        self.root.option_add("*TCombobox*Listbox.font", (FONT, 10))
        style.configure(
            "Disease.TCombobox", fieldbackground=PANEL, background=CARD,
            foreground=TEXT, arrowcolor=TEXT, padding=6,
        )
        style.map(
            "Disease.TCombobox",
            fieldbackground=[("readonly", PANEL), ("disabled", PANEL)],
            foreground=[("readonly", TEXT), ("disabled", MUTED)],
        )
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=PANEL, foreground=MUTED,
                        padding=(14, 7), borderwidth=0)
        style.map("TNotebook.Tab", background=[("selected", CARD)],
                  foreground=[("selected", ACCENT)])
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                        foreground=TEXT, borderwidth=0, rowheight=24)
        style.configure("Treeview.Heading", background=CARD, foreground=MUTED,
                        borderwidth=0)
        style.map("Treeview", background=[("selected", "#1e4a6b")])
        style.configure("Panel.TFrame", background=PANEL)
 
    def _build_toolbar(self):
        bar = ttk.Frame(self.root, padding=10)
        bar.pack(fill="x")
        self.start_button = ttk.Button(bar, text="▶  Start", width=10,
                                       style="Accent.TButton",
                                       command=self.toggle_running)
        self.start_button.pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Step", command=self.step_once).pack(side="left")
        ttk.Button(bar, text="Introduce disease",
                   command=self.open_disease_dialog).pack(side="left", padx=6)
        ttk.Button(bar, text="Create disease",
                   command=self.open_custom_disease_dialog).pack(side="left", padx=6)
 
        ttk.Label(bar, text="Batch", style="Muted.TLabel").pack(side="left", padx=(14, 4))
        self.batch_size = tk.StringVar(value="10")
        ttk.Entry(bar, textvariable=self.batch_size, width=5).pack(side="left")
        ttk.Button(bar, text="Run batch", command=self.run_batch).pack(side="left", padx=6)
 
        ttk.Label(bar, text="Speed", style="Muted.TLabel").pack(side="left", padx=(14, 4))
        self.speed = tk.DoubleVar(value=4)  # turns per second
        ttk.Scale(bar, from_=1, to=30, variable=self.speed, length=120).pack(side="left")
 
        ttk.Button(bar, text="End", command=self.end_simulation).pack(side="right")
        ttk.Button(bar, text="Export", command=self.export_agents).pack(side="right", padx=6)
        
        self.config_button = ttk.Button(bar, text="Config", command=self.open_config_and_reset)
        # config_button is not packed initially
        
        self.reset_button = ttk.Button(bar, text="Reset", command=self.reset)
        self.reset_button.pack(side="right", padx=(0, 6))
        ttk.Button(bar, text="Guide", command=self.show_guide).pack(side="right", padx=(0, 6))

        time_bar = ttk.Frame(self.root, padding=(10, 0, 10, 8))
        time_bar.pack(fill="x")
        ttk.Label(time_bar, text="Simulation duration (blank = as long as possible)",
                  style="Muted.TLabel").pack(
            side="left", padx=(0, 6))
        ttk.Entry(time_bar, textvariable=self.duration_amount, width=6,
                  style="Time.TEntry").pack(side="left")
        ttk.Combobox(time_bar, textvariable=self.duration_unit,
                     values=tuple(TIME_INTERVALS), state="readonly", width=11,
                     style="Time.TCombobox").pack(
                         side="left", padx=(4, 18))
        ttk.Label(time_bar, text="Step interval", style="Muted.TLabel").pack(
            side="left", padx=(0, 6))
        ttk.Combobox(time_bar, textvariable=self.step_unit,
                     values=tuple(TIME_INTERVALS), state="readonly", width=11,
                     style="Time.TCombobox").pack(
                         side="left")
 
    def _build_body(self):
        body = tk.PanedWindow(self.root, orient="horizontal", bg=BG, bd=0, sashwidth=6)
        body.pack(fill="both", expand=True, padx=10, pady=(0, 4))
 
        # Left: map + legend
        left = ttk.Frame(body)
        body.add(left, stretch="always", minsize=500)
        top = ttk.Frame(left)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text="Scroll = zoom · drag = pan · click = inspect",
                  style="Muted.TLabel").pack(side="left")
        self.view_button = ttk.Button(top, text="Wealth chart", command=self.toggle_view)
        self.view_button.pack(side="right")
        ttk.Button(top, text="Fit map", command=self.fit_map).pack(side="right", padx=6)
 
        self.canvas = tk.Canvas(left, bg=BG, highlightthickness=1,
                                highlightbackground=BORDER, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<MouseWheel>", lambda e: self._zoom(e, 1.15 if e.delta > 0 else 1 / 1.15))
        self.canvas.bind("<Button-4>", lambda e: self._zoom(e, 1.15))   # Linux
        self.canvas.bind("<Button-5>", lambda e: self._zoom(e, 1 / 1.15))
        self.canvas.bind("<Motion>", self._on_hover)
 
        for items, symbol in (
                (((building_names[t], c) for t, (c, _l) in BUILDINGS.items()), "■ "),
                (STATUS_COLORS.items(), "● ")):
            row = ttk.Frame(left)
            row.pack(fill="x", pady=(4, 0))
            for name, color in items:
                tk.Label(row, text=symbol + name, bg=BG, fg=color,
                         font=(FONT, 9)).pack(side="left", padx=(0, 10))
 
        # Right: tabs
        right = ttk.Frame(body)
        body.add(right, minsize=360, width=420)
        self.notebook = ttk.Notebook(right)
        self.notebook.pack(fill="both", expand=True)
        overview = ttk.Frame(self.notebook, padding=10)
        agents = ttk.Frame(self.notebook, padding=10)
        log = ttk.Frame(self.notebook, padding=10)
        guide = ttk.Frame(self.notebook, padding=10)
        for tab, name in ((overview, "Overview"), (agents, "Agents"),
                          (log, "Event log"), (guide, "Guide")):
            tab.configure(style="TFrame")
            self.notebook.add(tab, text=name)
        self._build_overview(overview)
        self._build_agents(agents)
        self._build_log(log)
        self._build_guide(guide)
        self.guide = SimulationGuide(self)
 
    def _build_overview(self, tab):
        grid = tk.Frame(tab, bg=BG)
        grid.pack(fill="x")
        self.stat_values = {}
        cards = (("pop", "Population"), ("health", "Avg health"),
                 ("sick", "Sick"), ("employed", "Employed"),
                 ("wealth", "Avg wealth"), ("jobs", "Open jobs"))
        for i, (key, title) in enumerate(cards):
            card = tk.Frame(grid, bg=CARD, padx=10, pady=6)
            card.grid(row=i // 2, column=i % 2, sticky="ew", padx=3, pady=3)
            tk.Label(card, text=title.upper(), bg=CARD, fg=MUTED,
                     font=(FONT, 8, "bold")).pack(anchor="w")
            label = tk.Label(card, text="–", bg=CARD, fg=TEXT, font=(FONT, 16, "bold"))
            label.pack(anchor="w")
            self.stat_values[key] = label
            grid.columnconfigure(i % 2, weight=1, uniform="c")
 
        self.sparks = {}
        for key, title, color in (("health", "Average health", "#f87171"),
                                  ("wealth", "Average wealth", "#4ade80")):
            tk.Label(tab, text=title, bg=BG, fg=MUTED, font=(FONT, 9)).pack(anchor="w", pady=(10, 0))
            spark = tk.Canvas(tab, bg=CARD, height=70, highlightthickness=0)
            spark.pack(fill="x")
            spark.bind("<Configure>", lambda _e: self.draw_sparklines())
            self.sparks[key] = (spark, color)
        tk.Label(tab, text="Regions", bg=BG, fg=MUTED, font=(FONT, 9)).pack(anchor="w", pady=(10, 0))
        self.region_tree = ttk.Treeview(
            tab, columns=("name", "pop", "wealth", "jobs", "rent", "tax", "tension"),
            show="headings", height=4, selectmode="none")
        for col, title, width in (("name", "Region", 80), ("pop", "Pop", 35),
                                  ("wealth", "Avg $", 60), ("jobs", "Jobs", 40),
                                  ("rent", "Rent x", 50), ("tax", "Tax", 40),
                                  ("tension", "Tension", 55)):
            self.region_tree.heading(col, text=title)
            self.region_tree.column(col, width=width, anchor="center", stretch=False)
        self.region_tree.pack(fill="x")
 
    def _build_agents(self, tab):
        self.tree = ttk.Treeview(tab, columns=("id", "age", "hp", "wealth", "status"),
                                 show="headings", height=11, selectmode="browse")
        for col, title, width in (("id", "ID", 40), ("age", "Age", 45), ("hp", "HP", 45),
                                  ("wealth", "Wealth", 80), ("status", "Status", 100)):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor="center", stretch=(col == "status"))
        self.tree.pack(fill="x")
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        for status, color in STATUS_COLORS.items():
            self.tree.tag_configure(status, foreground=color)
 
        self.agent_title = tk.Label(tab, text="Select an agent", bg=BG, fg=ACCENT,
                                    font=(FONT, 13, "bold"), anchor="w")
        self.agent_title.pack(fill="x", pady=(10, 4))
        self.agent_detail = tk.Text(tab, height=12, wrap="word", bg=CARD, fg=TEXT,
                                    relief="flat", font=(FONT, 10), padx=8, pady=6,
                                    state="disabled")
        self.agent_detail.pack(fill="both", expand=True)
        self.agent_detail.tag_configure("key", foreground=MUTED)
 
    def _build_log(self, tab):
        self.log = tk.Text(tab, wrap="word", bg=PANEL, fg=TEXT, relief="flat",
                           font=("Consolas", 9), padx=8, pady=6, state="disabled")
        scroll = ttk.Scrollbar(tab, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)
        for category, color in LOG_COLORS.items():
            self.log.tag_configure(category, foreground=color)

    def _build_guide(self, tab):
        header = ttk.Frame(tab)
        header.pack(fill="x", pady=(0, 6))
        ttk.Label(header, text="Simulation guide", font=(FONT, 12, "bold")).pack(side="left")
        self.narrate_button = ttk.Button(header, text="Narrate: off", command=self.toggle_narration)
        self.narrate_button.pack(side="right")

        transcript = ttk.Frame(tab)
        transcript.pack(fill="both", expand=True)
        self.chat_log = tk.Text(
            transcript, wrap="word", bg=PANEL, fg=TEXT, relief="flat",
            font=(FONT, 10), padx=8, pady=6, state="disabled",
        )
        chat_scroll = ttk.Scrollbar(transcript, command=self.chat_log.yview)
        self.chat_log.configure(yscrollcommand=chat_scroll.set)
        chat_scroll.pack(side="right", fill="y")
        self.chat_log.pack(side="left", fill="both", expand=True)
        self.chat_log.tag_configure("user", foreground=ACCENT, spacing1=8, spacing3=2)
        self.chat_log.tag_configure("guide", foreground=TEXT, spacing1=2, spacing3=6)
        self.chat_log.tag_configure("meta", foreground=MUTED, spacing1=6, spacing3=4)
        self.chat_log.tag_configure("who", font=(FONT, 8, "bold"))

        prompts = ttk.Frame(tab)
        prompts.pack(fill="x", pady=(8, 4))
        for label, question in (
            ("Status", "what's happening"),
            ("Health", "why is health changing"),
            ("Wealth", "how is wealth"),
            ("Regions", "compare regions"),
            ("Settings", "show settings"),
        ):
            ttk.Button(
                prompts, text=label, command=lambda q=question: self.ask_guide(q),
            ).pack(side="left", padx=(0, 4))

        row = ttk.Frame(tab)
        row.pack(fill="x", pady=(4, 0))
        self.chat_entry = ttk.Entry(row)
        self.chat_entry.pack(side="left", fill="x", expand=True)
        self.chat_entry.bind("<Return>", lambda _event: self.ask_guide())
        ttk.Button(row, text="Send", style="Accent.TButton", command=self.ask_guide).pack(
            side="left", padx=(6, 0))
        self.guide_tab = tab

    def show_guide(self):
        self.notebook.select(self.guide_tab)
        self.chat_entry.focus_set()

    def toggle_narration(self):
        self.guide.narrating = not self.guide.narrating
        self._sync_narrate_button()
        state = "on" if self.guide.narrating else "off"
        self._append_chat(
            "Guide",
            "Narration is {}. I'll comment when the run shifts.".format(state)
            if self.guide.narrating else "Narration is off.",
            "guide",
        )

    def _sync_narrate_button(self):
        if hasattr(self, "narrate_button"):
            self.narrate_button.configure(
                text="Narrate: on" if self.guide.narrating else "Narrate: off")

    def ask_guide(self, text=None):
        if text is None:
            text = self.chat_entry.get().strip()
            self.chat_entry.delete(0, "end")
        text = (text or "").strip()
        if not text:
            return
        self.show_guide()
        self._append_chat("You", text, "user")
        self.guide.note_user(text)
        command = self.guide.try_command(text)
        if command is not None:
            self._append_chat("Guide", command, "guide")
            self._sync_narrate_button()
            return
        self._append_chat("Guide", "Asking the model…", "meta")
        self.chat_entry.configure(state="disabled")

        def work():
            spoken, actions, error = None, [], None
            try:
                spoken, actions = self.guide.prepare_model(text)
            except Exception as caught:
                error = caught
            self.root.after(0, lambda: self._finish_model_reply(text, spoken, actions, error))

        threading.Thread(target=work, daemon=True).start()

    def _finish_model_reply(self, text, spoken, actions, error):
        self.chat_entry.configure(state="normal")
        self.chat_entry.focus_set()
        if error is None:
            reply = self.guide.finish_model_reply(text, spoken, actions)
        else:
            fallback = self.guide.respond(text)
            if isinstance(error, ModelError):
                reply = "{}\n\n{}".format(error, fallback)
            else:
                reply = "The free model failed ({}).\n\n{}".format(error, fallback)
            self.guide._remember(text, reply)
        self._replace_model_placeholder(reply)
        self._sync_narrate_button()

    def _replace_model_placeholder(self, reply):
        self.chat_log.configure(state="normal")
        start = self.chat_log.search("Asking the model…", "1.0")
        if start:
            self.chat_log.delete(start, "{} lineend".format(start))
            self.chat_log.insert(start, reply.strip(), "guide")
            self.chat_log.see("end")
            self.chat_log.configure(state="disabled")
            return
        self.chat_log.configure(state="disabled")
        self._append_chat("Guide", reply, "guide")

    def _append_chat(self, speaker, message, tag):
        if not hasattr(self, "chat_log"):
            return
        self.chat_log.configure(state="normal")
        self.chat_log.insert("end", speaker + "\n", ("who", tag))
        self.chat_log.insert("end", message.strip() + "\n", tag)
        self.chat_log.see("end")
        self.chat_log.configure(state="disabled")

    def restart_from_guide(self):
        """Rebuild the world from the config the guide has been editing."""
        self.reset(active_config=self.current_config)

    def _build_status_bar(self):
        bar = tk.Frame(self.root, bg=PANEL, padx=10, pady=4)
        bar.pack(fill="x", side="bottom")
        self.hover_label = tk.Label(bar, text="Hover over the map for details.",
                                    bg=PANEL, fg=MUTED, font=(FONT, 9))
        self.hover_label.pack(side="left")
        self.turn_label = tk.Label(bar, text="", bg=PANEL, fg=ACCENT, font=(FONT, 9, "bold"))
        self.turn_label.pack(side="right")
 
    # ------------------------------------------------- 3. simulation control
    def open_custom_disease_dialog(self):
        if self.running:
            messagebox.showinfo(
                "Create disease", "Pause the simulation before creating a disease."
            )
            return
        if self.world is None or self.population is None:
            messagebox.showinfo("Create disease", "Start a simulation first.")
            return
        if self._finished():
            messagebox.showinfo(
                "Create disease", "The simulation has ended. Reset it before creating a disease."
            )
            return

        refresh_diseases()
        dialog = tk.Toplevel(self.root)
        dialog.title("Create disease")
        dialog.transient(self.root)
        dialog.configure(bg=BG)
        dialog.resizable(False, False)

        frame = ttk.Frame(dialog, padding=16)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)
        ttk.Label(frame, text="Disease name").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=5)
        name_entry = ttk.Entry(frame, width=32)
        name_entry.grid(row=0, column=1, sticky="ew", pady=5)
        ttk.Label(frame, text="Immune pattern (1–50 binary digits)").grid(
            row=1, column=0, sticky="w", padx=(0, 10), pady=5
        )
        pattern_entry = ttk.Entry(frame, width=32)
        pattern_entry.grid(row=1, column=1, sticky="ew", pady=5)
        ttk.Label(frame, text="Transmission setting").grid(
            row=2, column=0, sticky="w", padx=(0, 10), pady=5
        )
        mode = tk.StringVar(value="probability")
        mode_frame = ttk.Frame(frame)
        mode_frame.grid(row=2, column=1, sticky="w", pady=5)
        ttk.Radiobutton(mode_frame, text="Per-contact probability", variable=mode,
                        value="probability").pack(side="left")
        ttk.Radiobutton(mode_frame, text="R0", variable=mode, value="r0").pack(side="left", padx=8)
        contag = tk.DoubleVar(value=0.5)
        r0 = tk.StringVar(value="2.0")
        damage = tk.StringVar(value="2")
        probability_label = ttk.Label(frame, text="Probability (0–1)")
        probability_label.grid(row=3, column=0, sticky="w", padx=(0, 10), pady=5)
        contag_scale = tk.Scale(frame, from_=0, to=1, resolution=0.01,
                                variable=contag, orient="horizontal", bg=BG,
                                fg=TEXT, highlightthickness=0)
        contag_scale.grid(row=3, column=1, sticky="ew", pady=5)
        r0_label = ttk.Label(frame, text="R0 (>= 1)")
        r0_entry = ttk.Entry(frame, textvariable=r0)

        def set_transmission_mode(*_):
            if mode.get() == "r0":
                contag_scale.grid_remove()
                probability_label.grid_remove()
                r0_label.grid(row=3, column=0, sticky="w", padx=(0, 10), pady=5)
                r0_entry.grid(row=3, column=1, sticky="ew", pady=5)
            else:
                r0_label.grid_remove()
                r0_entry.grid_remove()
                probability_label.grid(row=3, column=0, sticky="w", padx=(0, 10), pady=5)
                contag_scale.grid(row=3, column=1, sticky="ew", pady=5)

        for radio in mode_frame.winfo_children():
            radio.configure(command=set_transmission_mode)

        ttk.Label(frame, text="Health damage per year").grid(
            row=4, column=0, sticky="w", padx=(0, 10), pady=5
        )
        damage_entry = ttk.Entry(frame, textvariable=damage)
        damage_entry.grid(row=4, column=1, sticky="ew", pady=5)

        def save():
            name = name_entry.get().strip()
            pattern = pattern_entry.get().strip()
            if not name:
                messagebox.showerror("Invalid disease", "Enter a disease name.", parent=dialog)
                return
            if not 1 <= len(pattern) <= 50 or any(bit not in "01" for bit in pattern):
                messagebox.showerror(
                    "Invalid disease", "The pattern must contain 1–50 binary digits.", parent=dialog
                )
                return
            try:
                damage_value = float(damage.get())
                if damage_value < 0:
                    raise ValueError("Health damage must be zero or greater")
                if mode.get() == "r0":
                    r0_value = float(r0.get())
                    disease_id = register_custom_disease(
                        name, pattern, r0_estimate=r0_value,
                        health_damage_per_year=damage_value,
                    )
                else:
                    contag_value = contag.get()
                    disease_id = register_custom_disease(
                        name, pattern, contagiousness=contag_value,
                        health_damage_per_year=damage_value,
                    )
            except (ValueError, OSError) as error:
                messagebox.showerror("Invalid disease", str(error), parent=dialog)
                return
            self.world.vaccine_progress[disease_id] = 0.0
            self.world.available_vaccines.discard(disease_id)
            self._log(
                "Custom disease '{}' created while the simulation was paused.".format(name),
                "health",
            )
            dialog.destroy()

        buttons = ttk.Frame(frame)
        buttons.grid(row=5, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right")
        ttk.Button(buttons, text="Create", command=save).pack(side="right", padx=(0, 6))
        set_transmission_mode()
        dialog.grab_set()
        dialog.focus_set()
        self.root.wait_window(dialog)

    def open_disease_dialog(self):
        if self.world is None or self.population is None:
            messagebox.showinfo("Introduce disease", "Start a simulation first.")
            return
        if not self.population.agents:
            messagebox.showinfo("Introduce disease", "There are no living agents to infect.")
            return
        if self._finished():
            messagebox.showinfo(
                "Introduce disease",
                "The simulation has ended. Reset it before introducing a disease.",
            )
            return

        was_running = self.running
        if was_running:
            self.stop()

        refresh_diseases()
        disease_ids_by_name = {
            disease.name: disease_id for disease_id, disease in DISEASES.items()
        }
        dialog = tk.Toplevel(self.root)
        dialog.title("Introduce disease")
        dialog.transient(self.root)
        dialog.configure(bg=BG)
        dialog.resizable(False, False)
        dialog.option_add("*TCombobox*Listbox.background", PANEL)
        dialog.option_add("*TCombobox*Listbox.foreground", TEXT)
        dialog.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        dialog.option_add("*TCombobox*Listbox.selectForeground", BG)
        dialog.option_add("*TCombobox*Listbox.font", (FONT, 10))

        frame = ttk.Frame(dialog, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Choose a disease and an agent to expose.",
                  style="Muted.TLabel").grid(row=0, column=0, columnspan=2,
                                             sticky="w", pady=(0, 10))
        ttk.Label(frame, text="Disease").grid(row=1, column=0, sticky="w", padx=(0, 10))
        disease_var = tk.StringVar(value=next(iter(disease_ids_by_name)))
        disease_box = ttk.Combobox(
            frame, textvariable=disease_var,
            values=tuple(disease_ids_by_name), state="readonly", width=28,
            height=len(disease_ids_by_name), style="Disease.TCombobox",
        )
        disease_box.grid(row=1, column=1, sticky="ew", pady=4)

        ttk.Label(frame, text="Agent").grid(row=2, column=0, sticky="w", padx=(0, 10))
        agent_var = tk.StringVar()
        agent_box = ttk.Combobox(
            frame, textvariable=agent_var, state="readonly", width=28,
            height=10, style="Disease.TCombobox",
        )
        agent_box.grid(row=2, column=1, sticky="ew", pady=4)
        hint = ttk.Label(frame, text="", style="Muted.TLabel")
        hint.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 10))

        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=2, sticky="e", pady=(6, 0))
        agent_ids_by_label = {}
        submit_button = ttk.Button(buttons, text="Expose agent")

        def eligible_agents(disease_id):
            return [
                agent for agent in sorted(self.population.agents, key=lambda item: item.id)
                if disease_id not in agent.diseases
                and disease_id not in agent.pending_diseases
                and not is_immune(agent.immune_system, disease_id)
            ]

        def update_agent_choices(_event=None):
            disease_id = disease_ids_by_name[disease_var.get()]
            eligible = eligible_agents(disease_id)
            agent_ids_by_label.clear()
            choices = []
            if eligible:
                choices.append("Random susceptible agent")
                agent_ids_by_label["Random susceptible agent"] = None
                for agent in eligible:
                    label = "Agent {} (age {})".format(agent.id, agent.age)
                    choices.append(label)
                    agent_ids_by_label[label] = agent.id
                agent_var.set(choices[0])
                hint.configure(text="The agent becomes ill on the next turn.")
                submit_button.configure(state="normal")
            else:
                choices.append("No susceptible agents")
                agent_var.set(choices[0])
                hint.configure(text="Every living agent is immune or already has this disease.")
                submit_button.configure(state="disabled")
            agent_box.configure(values=choices)

        def submit():
            disease_id = disease_ids_by_name[disease_var.get()]
            eligible = eligible_agents(disease_id)
            selected_id = agent_ids_by_label.get(agent_var.get())
            if selected_id is None:
                if not eligible:
                    update_agent_choices()
                    return
                agent = random.choice(eligible)
            else:
                agent = next(
                    (candidate for candidate in eligible if candidate.id == selected_id),
                    None,
                )
                if agent is None:
                    update_agent_choices()
                    return
            if not introduce_disease(agent, disease_id, self.world):
                update_agent_choices()
                return

            self.selected_id = agent.id
            self.refresh_agent_table()
            self.tree.see(str(agent.id))
            self.refresh_agent_detail()
            self.draw()
            self._log(
                "Turn {}: Agent {} was exposed to {} by the user; illness begins next turn.".format(
                    self.world.turnNo + 1, agent.id, disease_name(disease_id)
                ),
                "health",
            )
            dialog.destroy()

        disease_box.bind("<<ComboboxSelected>>", update_agent_choices)
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right")
        submit_button.configure(command=submit)
        submit_button.pack(side="right", padx=(0, 6))
        frame.columnconfigure(1, weight=1)
        update_agent_choices()
        dialog.grab_set()
        dialog.focus_set()
        self.root.wait_window(dialog)

        if was_running and not self._finished():
            self.running = True
            self.start_button.configure(text="⏸  Pause")
            self._schedule_step()

    @staticmethod
    def _apply_scale_performance_defaults(config):
        """Fill in large-population Performance defaults without overriding user values."""
        if not isinstance(config, dict):
            return config
        agent_cfg = config.get("Agent & Population", {})
        count = 0
        if isinstance(agent_cfg, dict):
            count = agent_cfg.get("agent_count", 0) or 0
        performance = config.setdefault("Performance", {})
        if not isinstance(performance, dict):
            return config
        performance.setdefault("quiet_mode", True)
        performance.setdefault("max_event_history", 5000)
        performance.setdefault("max_neighbors_per_agent", 32)
        performance.setdefault("agent_memory_cap", 250)
        if count >= 500:
            performance.setdefault("ui_refresh_every_n_turns", 2)
            performance.setdefault("draw_every_n_turns", 2)
            performance.setdefault("agent_table_every_n_turns", 10)
        else:
            performance.setdefault("ui_refresh_every_n_turns", 1)
            performance.setdefault("draw_every_n_turns", 1)
            performance.setdefault("agent_table_every_n_turns", 5)
        return config

    def reset(self, active_config=None):
        self.stop()
        if self.world is not None and not self.final_reported:
            self._report_finished("Simulation ended by reset.")
        self.batch_remaining = 0
        self.final_reported = False
        self.view = "map"
        self.view_button.configure(text="Wealth chart")
        self.selected_id = None
        self.fit = True

        # Load from disk if explicit config object wasn't supplied
        if active_config is None:
            if self.current_config is not None:
                active_config = self.current_config
            else:
                try:
                    with open(DEFAULT_CONFIG_PATH, "r", encoding="utf-8") as f:
                        active_config = json.load(f)
                except Exception:
                    active_config = None

        # Ensure custom diseases are registered before World initialization
        if active_config and "Custom Diseases" in active_config:
            for d_id, d_info in active_config["Custom Diseases"].items():
                register_custom_disease(
                    d_info.get("name", d_id),
                    d_info.get("pattern", ""),
                    contagiousness=(
                        None if d_info.get("r0_estimate") is not None
                        else d_info.get("contagiousness", 0.5)
                    ),
                    r0_estimate=d_info.get("r0_estimate"),
                    health_damage_per_year=d_info.get(
                        "health_damage_per_year",
                        d_info.get("health_damage_per_turn", 1.0),
                    ),
                )

        # Pass the config dictionary to World if supported by your constructor
        active_config = self._apply_scale_performance_defaults(active_config)
        agent_cfg = (active_config or {}).get("Agent & Population", {}) if isinstance(active_config, dict) else {}
        agent_count = agent_cfg.get("agent_count", "?") if isinstance(agent_cfg, dict) else "?"
        world_cfg = (active_config or {}).get("World Settings", {}) if isinstance(active_config, dict) else {}
        rows = world_cfg.get("rows", "?") if isinstance(world_cfg, dict) else "?"
        cols = world_cfg.get("cols", "?") if isinstance(world_cfg, dict) else "?"
        self._show_canvas_message(
            "Building world…",
            "{} agents on a {}×{} map. Large presets can take ~20s.".format(
                agent_count, rows, cols
            ),
        )

        self.world = World(config=active_config)
        # Reset visibility of config button if it was shown
        if hasattr(self, 'config_button'):
            self.config_button.pack_forget()
            # Ensure toolbar stays clean
            self.root.update_idletasks()

        self._show_canvas_message(
            "Spawning agents…",
            "Placing {} agents and assigning starting jobs/homes.".format(agent_count),
        )
        self.population = Population(world_obj=self.world)
        self._apply_time_controls(show_error=False)
        self.buildings = [
            (r, c, self.world.grid[r][c])
            for r in range(self.world.rows)
            for c in range(self.world.cols)
            if self.world.grid[r][c]
        ]
        self.history = {"health": [], "wealth": []}

        self._clear_log()
        self._log("New simulation created. Use Start, Step, or Run batch.")
        self._record_history()
        self.refresh_panels()
        self.draw()
        if hasattr(self, "guide"):
            note = self.guide.on_reset()
            if note:
                self._append_chat("Guide", note, "guide")
                self._sync_narrate_button()
 
    def end_simulation(self):
        self.stop()
        self.batch_remaining = 0
        self._report_finished("Simulation ended manually.")
 
    def close_window(self):
        self.stop()
        if self.world is not None and not self.final_reported:
            self._report_finished("Simulation ended when the window was closed.")
        self.root.destroy()
 
    def _finished(self):
        return (self.final_reported or not self.population.agents
                or self._duration_complete())

    def _duration_complete(self):
        return (self.world is not None and self.world.duration_days is not None
                and self.world.elapsed_days >= self.world.duration_days)

    def _apply_time_controls(self, show_error=True):
        try:
            duration_text = self.duration_amount.get().strip()
            if duration_text:
                amount = float(duration_text)
                if amount <= 0:
                    raise ValueError
                duration_days = amount * TIME_INTERVALS[self.duration_unit.get()]
            else:
                duration_days = None
            step_days = TIME_INTERVALS[self.step_unit.get()]
        except (ValueError, KeyError):
            if show_error:
                messagebox.showerror(
                    "Invalid simulation time",
                    "Enter a positive duration or leave it blank, then choose valid time units.",
                )
            return False
        self.world.duration_days = duration_days
        self.world.time_step_days = step_days
        return True
 
    def toggle_running(self):
        if self.running:
            self.stop()
        elif self._apply_time_controls() and not self._finished():
            self.running = True
            self.start_button.configure(text="⏸  Pause")
            self._schedule_step()
 
    def stop(self):
        self.running = False
        if hasattr(self, "start_button"):
            self.start_button.configure(text="▶  Start")
        if self.after_id is not None:
            self.root.after_cancel(self.after_id)
            self.after_id = None
 
    def _schedule_step(self):
        if self.running:
            self.after_id = self.root.after(
                max(20, int(1000 / max(1, self.speed.get()))), self._advance)
 
    def run_batch(self):
        try:
            count = int(self.batch_size.get())
            if count < 1:
                raise ValueError
        except ValueError:
            self._log("Batch size must be a whole number greater than zero.")
            return
        if not self._apply_time_controls():
            return
        self.stop()
        self.batch_remaining = count
        self.batch_start = self.world.turnNo + 1
        self.running = True
        self.start_button.configure(text="⏸  Pause")
        self._schedule_step()
 
    def step_once(self):
        self.stop()
        if self._apply_time_controls() and not self._finished():
            self._advance()
 
    def _advance(self):
        """Run one turn, then update the log, panels and map."""
        self.after_id = None
        if self._finished():
            self.stop()
            self._report_finished()
            return
        if not quiet_mode_enabled(self.world):
            print("Turn {}:".format(self.world.turnNo + 1))
        before = self._event_generations()
        configured_step_days = self.world.time_step_days
        if self.world.duration_days is not None:
            self.world.time_step_days = min(
                configured_step_days,
                self.world.duration_days - self.world.elapsed_days,
            )
        self.population.step_agents(self.world)
        self.world.time_step_days = configured_step_days
        if not quiet_mode_enabled(self.world):
            print()
        self._log_new_events(before)
        self._record_history()
        turn = self.world.turnNo
        ui_every = max(1, int(performance_setting(self.world, "ui_refresh_every_n_turns", 1) or 1))
        draw_every = max(1, int(performance_setting(self.world, "draw_every_n_turns", 1) or 1))
        table_every = max(1, int(performance_setting(
            self.world, "agent_table_every_n_turns", 5) or 5))
        refresh_ui = (turn % ui_every == 0) or self._finished() or not self.running
        refresh_draw = (turn % draw_every == 0) or self._finished() or not self.running
        refresh_table = (turn % table_every == 0) or self._finished() or not self.running
        if refresh_ui:
            self.refresh_panels(refresh_agent_table=refresh_table)
        elif refresh_table:
            self.refresh_agent_table()
            self.refresh_agent_detail()
        if refresh_draw:
            self.draw()
        if hasattr(self, "guide"):
            note = self.guide.on_turn()
            if note:
                self._append_chat("Guide", note, "meta")
 
        if self.batch_remaining:
            self.batch_remaining -= 1
            if self.batch_remaining == 0 or self._finished():
                self._log("Batch complete: turns {}–{}; {} jobs remain open.".format(
                    self.batch_start, self.world.turnNo, self.world.open_jobs))
                self.population.print_batch_report(
                    self.world, self.batch_start, self.world.turnNo)
                self.batch_remaining = 0
                self.stop()
                if self._finished():
                    reason = (
                        "Selected simulation time span complete."
                        if self._duration_complete()
                        else None
                    )
                    self._report_finished(reason)
                return
        if self._finished():
            self.stop()
            reason = (
                "Selected simulation time span complete."
                if self._duration_complete()
                else None
            )
            self._report_finished(reason)
        elif self.running:
            self._schedule_step()
 
    def _report_finished(self, reason=None):
        """Print the full stat card to the console and show the wealth chart."""
        if self.final_reported:
            return
        self.final_reported = True
        message = reason or "All agents have died; simulation done."
        print(message)
        self._log(message, "life")
        self.population.print_stat_card(self.world)
        gini = self.population.wealth_gini_coefficient()
        self._log("Turns: {}. Jobs filled: {}. Wealth Gini: {}.".format(
            self.world.turnNo, len(self.world.hiring_events),
            "n/a" if gini is None else "{:.3f}".format(gini)), "money")
        self.view = "wealth"
        self.view_button.configure(text="Show map")
        
        # Make the config button available now that the simulation has ended
        if hasattr(self, 'config_button'):
            # Insert before the Reset button (which is already at the right)
            self.config_button.pack(side="right", padx=(0, 6), before=self.reset_button)

        self.refresh_panels()
        self.draw()
 
    def export_agents(self):
        """Save every attribute of every living agent to a CSV file."""
        path = filedialog.asksaveasfilename(
            title="Export agent attributes", defaultextension=".csv",
            filetypes=[("CSV spreadsheet", "*.csv"), ("All files", "*.*")],
            initialfile="agents.csv")
        if not path:
            return
        agents = self.population.agents
        fieldnames = list(dict.fromkeys(key for a in agents for key in vars(a)))
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as out:
                writer = csv.DictWriter(out, fieldnames=fieldnames)
                writer.writeheader()
                for agent in agents:
                    writer.writerow({
                        key: json.dumps(sorted(v) if isinstance(v, set) else v,
                                        ensure_ascii=False)
                        if isinstance(v, (dict, list, tuple, set)) else v
                        for key, v in vars(agent).items()})
        except OSError as error:
            messagebox.showerror("Export failed", "Could not save the file:\n{}".format(error))
            return
        self._log("Exported {} agents to {}".format(len(agents), path))
        messagebox.showinfo("Export complete", "Saved {} agent records.".format(len(agents)))
 
    # -------------------------------------------------------------- 4. log
    def _clear_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
 
    def _log(self, message, category="info"):
        self.log.configure(state="normal")
        self.log.insert("end", message + "\n", category)
        lines = int(self.log.index("end-1c").split(".")[0])
        if lines > MAX_LOG_LINES:  # keep the widget fast on long runs
            self.log.delete("1.0", "{}.0".format(lines - MAX_LOG_LINES))
        self.log.see("end")
        self.log.configure(state="disabled")
 
    EVENT_LISTS = (
        "building_entries", "hiring_events", "job_quit_events", "death_events",
        "school_events", "grocery_events", "disease_events", "relationship_events",
        "birth_events", "money_transfer_events", "house_events", "hospital_events","migration_events",
    )
 
    def _event_generations(self):
        generation = getattr(self.world, "event_generation", {})
        return {name: generation.get(name, len(getattr(self.world, name, [])))
                for name in self.EVENT_LISTS}
 
    def _log_new_events(self, before):
        """Turn the events added during the last turn into coloured log lines."""
        def new(name):
            return self.world.events_since(name, before.get(name, 0))

        if quiet_mode_enabled(self.world):
            labels = (
                ("building_entries", "building entries"),
                ("hiring_events", "hires"),
                ("job_quit_events", "jobs reopened"),
                ("death_events", "deaths"),
                ("school_events", "school events"),
                ("grocery_events", "grocery purchases"),
                ("disease_events", "disease events"),
                ("relationship_events", "relationship events"),
                ("birth_events", "births"),
                ("money_transfer_events", "money transfers"),
                ("house_events", "house events"),
                ("hospital_events", "hospital visits"),
                ("migration_events", "migrations"),
            )
            summary = [
                "{} {}".format(len(new(name)), label)
                for name, label in labels if new(name)
            ]
            if summary:
                self._log("Turn {}: {}.".format(
                    self.world.turnNo, ", ".join(summary)
                ))
            return
 
        for e in new("hiring_events"):
            self._log("Turn {}: Agent {} got the {} (score {}, needed {}).".format(
                e["turn"], e["agent_id"], e["job"], e["score"], e["minimum_score"]), "jobs")
        for e in new("job_quit_events"):
            self._log("Turn {}: Agent {} {}; the {} reopened.".format(
                e["turn"], e["agent_id"], e["reason"], e["job"]), "jobs")
        for e in new("disease_events"):
            if e.get("source") == "natural":
                how = "naturally"
            elif e.get("source") == "user":
                how = "by the user"
            else:
                how = "from Agent {}".format(e["source_id"])
            self._log("Turn {}: Agent {} caught {} {}.".format(
                e["turn"], e["agent_id"], disease_name(e["disease"]), how), "health")
        for e in new("hospital_events"):
            self._log("Turn {}: Agent {} admitted to hospital with {}.".format(
                e["admitted_turn"], e["agent_id"],
                ", ".join(disease_name(d) for d in e["diseases"])), "health")
        for e in new("school_events"):
            text = ("enrolled in school" if e["event"] == "enrolled"
                    else "graduated (intelligence {})".format(e["intelligence"]))
            self._log("Turn {}: Agent {} {}.".format(e["turn"], e["agent_id"], text), "info")
        for e in new("grocery_events"):
            self._log("Turn {}: Agent {} bought food for ${:,}.".format(
                e["turn"], e["agent_id"], e["cost"]), "money")
        for e in new("money_transfer_events"):
            self._log("Turn {}: {} gave ${:,} to {} ({}).".format(
                e["turn"], e["from_name"], e["amount"], e["to_name"], e["reason"]), "money")
        for e in new("house_events"):
            if e["event"] == "evicted":
                text = "was evicted from the {}".format(building_names[e["house_type"]])
            else:
                text = "{} the {} for ${:,}".format(
                    "bought" if e["event"] == "bought" else "paid rent for",
                    building_names[e["house_type"]], e["amount"])
            self._log("Turn {}: Agent {} {}.".format(e["turn"], e["agent_id"], text), "money")
        for e in new("relationship_events"):
            if e.get("reason"):
                self._log("Turn {}: {} and {}; {}.".format(
                    e["turn"], e["first_name"], e["second_name"], e["reason"]), "social")
            elif e["stage_changed"]:  # only log when a relationship actually changes
                self._log("Turn {}: {} and {} are now {}.".format(
                    e["turn"], e["first_name"], e["second_name"], e["stage"]), "social")
        for e in new("birth_events"):
            self._log("Turn {}: Agent {} was born to {} and {}; religion: {}.".format(
                e["turn"], e["agent_id"], *e["parent_names"], e["religion"]), "life")
        for e in new("migration_events"):
            how = "fled as a refugee" if e["refugee"] else "migrated"
            self._log("Turn {}: Agent {} {} from {} to {} (cost ${:,}).".format(
                e["turn"], e["agent_id"], how, e["from"], e["to"], e["cost"]), "life")
        for e in new("death_events"):
            self._log("Turn {}: Agent {} died from {} at age {}.".format(
                e["turn"], e["agent_id"], e["cause"], e["age"]), "life")
 
    # ------------------------------------------------- 5. stats & side panels
    def _stats(self):
        agents = self.population.agents
        n = len(agents)
        return {
            "n": n,
            "health": sum(a.health for a in agents) / n if n else 0,
            "wealth": sum(a.wealth for a in agents) / n if n else 0,
            "sick": sum(1 for a in agents if a.diseases),
            "employed": sum(1 for a in agents if a.job),
        }
 
    def _record_history(self):
        stats = self._stats()
        self.history["health"].append(stats["health"])
        self.history["wealth"].append(stats["wealth"])
 
    def refresh_panels(self, refresh_agent_table=True):
        s = self._stats()
        values = {
            "pop": "{} / {}".format(s["n"], len(self.population.all_agents)),
            "health": "{:.0f}".format(s["health"]),
            "sick": str(s["sick"]),
            "employed": "{} / {}".format(s["employed"], s["n"]),
            "wealth": "${:,.0f}".format(s["wealth"]),
            "jobs": "{} / {}".format(self.world.open_jobs, sum(self.world.job_capacities.values())),
        }
        for key, text in values.items():
            self.stat_values[key].configure(text=text)
        self.turn_label.configure(text="Turn {}  ·  {} agents alive{}".format(
            self.world.turnNo, s["n"], "  ·  FINISHED" if self.final_reported else ""))
        self.draw_sparklines()
        self.refresh_region_table()
        if refresh_agent_table:
            self.refresh_agent_table()
        self.refresh_agent_detail()
 
    def draw_sparklines(self):
        history_cap = 200
        for key, (spark, color) in self.sparks.items():
            data = self.history.get(key, [])
            if len(data) > history_cap:
                data = data[-history_cap:]
                self.history[key] = data
            spark.delete("all")
            w, h = max(spark.winfo_width(), 50), max(spark.winfo_height(), 20)
            if len(data) < 2:
                spark.create_text(w / 2, h / 2, text="waiting for data…",
                                  fill=MUTED, font=(FONT, 8))
                continue
            low, span, pad = min(data), (max(data) - min(data)) or 1.0, 8
            points = []
            for i, value in enumerate(data):
                points += [pad + (w - 2 * pad) * i / (len(data) - 1),
                           h - pad - (h - 2 * pad) * (value - low) / span]
            spark.create_line(*points, fill=color, width=2)
            spark.create_text(w - 6, 8, anchor="ne", fill=TEXT, font=(FONT, 8, "bold"),
                              text="{:,.0f}".format(data[-1]))

    def refresh_region_table(self):
        self.region_tree.delete(*self.region_tree.get_children())
        for region in self.world.regions:
            members = [a for a in self.population.agents if a.region == region["id"]]
            n = len(members)
            avg_wealth = sum(a.wealth for a in members) / n if n else 0
            open_jobs = sum(
                self.world.job_capacities[loc] - len(holders)
                for loc, holders in self.world.building_jobs.items()
                if self.world.region_of(*loc) == region["id"])
            self.region_tree.insert("", "end", values=(
                region["name"], n, "${:,.0f}".format(avg_wealth), open_jobs,
                "{:.2f}".format(region.get("housing_price_factor", 1.0)),
                "{:.0f}%".format(region.get("tax_rate", 0.0) * 100),
                "{:.2f}".format(region.get("tension", 0.0))))
 
    def refresh_agent_table(self):
        self._tree_guard = True  # stop our own updates triggering a selection event
        try:
            existing = set(self.tree.get_children())
            for agent in self.population.all_agents:
                iid = str(agent.id)
                alive = agent in self.population.agents
                status = agent_status(agent) if alive else "Deceased"
                row = (agent.id, agent.age, agent.health,
                       "${:,}".format(agent.wealth), status)
                tags = (status,) if alive else ()
                if iid in existing:
                    self.tree.item(iid, values=row, tags=tags)
                else:
                    self.tree.insert("", "end", iid=iid, values=row, tags=tags)
            if self.selected_id is not None and str(self.selected_id) in self.tree.get_children():
                self.tree.selection_set(str(self.selected_id))
        finally:
            self._tree_guard = False
 
    def _on_tree_select(self, _event):
        selection = self.tree.selection()
        if self._tree_guard or not selection:
            return
        self.selected_id = int(selection[0])
        self.refresh_agent_detail()
        self.draw()
 
    def _find_agent(self, agent_id):
        return next((a for a in self.population.all_agents if a.id == agent_id), None)
 
    def _family_tree_summary(self, agent):
        by_id = {other.id: other for other in self.population.all_agents}
        parents = [by_id[parent_id] for parent_id in sorted(agent.parent_ids) if parent_id in by_id]
        children = [by_id[child_id] for child_id in sorted(agent.children_ids) if child_id in by_id]
        siblings = []
        if agent.parent_ids:
            for other in self.population.all_agents:
                if other.id != agent.id and other.parent_ids and (other.parent_ids & agent.parent_ids):
                    siblings.append(other)
        partner = by_id.get(agent.dating_partner_id) if agent.dating_partner_id is not None else None

        def fmt_people(people):
            return ", ".join(str(p.id) if p is None else "Agent {}".format(p.id) for p in people) or "none"

        parts = [
            "Parents: {}".format(fmt_people(parents)),
            "Partner: {}".format("Agent {}".format(partner.id) if partner else "none"),
            "Children: {}".format(fmt_people(children)),
            "Siblings: {}".format(fmt_people(siblings)),
        ]
        return "\n".join(parts)

    def refresh_agent_detail(self):
        detail = self.agent_detail
        detail.configure(state="normal")
        detail.delete("1.0", "end")
        agent = self._find_agent(self.selected_id) if self.selected_id else None
        if agent is None:
            self.agent_title.configure(text="Select an agent")
            detail.insert("end", "Click an agent on the map or a row in the table.")
            detail.configure(state="disabled")
            return
        status = agent_status(agent) if agent in self.population.agents else "Deceased"
        self.agent_title.configure(text="{}  ·  {}".format(agent.name, status),
                                   fg=STATUS_COLORS.get(status, MUTED))
        death_event = next(
            (event for event in reversed(getattr(self.world, "death_events", []))
             if event.get("agent_id") == agent.id),
            None,
        )
        fields = (
            ("Age", "{} (dies naturally at {})".format(agent.age, agent.death_age)),
            ("Gender", agent.gender.title()),
            ("Ethnicity", agent.ethnicity),
            ("Cause of death", death_event["cause"] if death_event else "not deceased"),
            ("Health", "{}/100".format(agent.health)),
            ("Mental health", "{}/100".format(agent.mental_health)),
            ("Food", "{}/{}".format(agent.hunger, agent.hunger_max)),
            ("Wealth", "${:,}".format(agent.wealth)),
            ("Job", agent.job or "unemployed"),
            ("Home", "({}, {})".format(*agent.house) if agent.house else "homeless"),
            ("Position", "({}, {})".format(agent.pos_x, agent.pos_y)),
            ("Region", self.world.regions[agent.region]["name"]),
            ("Birth place", agent.birth_place),
            ("Has migrated", "yes" if agent.has_migrated else "no"),
            ("Diseases", ", ".join(
                disease_name(disease) for disease in sorted(agent.diseases)
            ) or "none"),
            ("Exposed diseases (starts next turn)", ", ".join(
                disease_name(disease) for disease in sorted(agent.pending_diseases)
            ) or "none"),
            ("Disease progress", "; ".join(
                "{} [{}]: {} bit(s) to repair of {}".format(
                    disease_name(disease),
                    disease_pattern(disease),
                    *disease_progress(agent.immune_system, disease),
                )
                for disease in sorted(agent.diseases)
            ) or "none"),
            ("Intelligence / willpower", "{} / {}".format(agent.intelligence, agent.willpower)),
            ("Dating", "Agent {}".format(agent.dating_partner_id)
             if agent.dating_partner_id else "single"),
            ("Family tree", self._family_tree_summary(agent)),
        )
        for key, value in fields:
            detail.insert("end", key + ": ", "key")
            detail.insert("end", value + "\n")
        detail.configure(state="disabled")
 
    # ----------------------------------------------------- 6. map interaction
    def fit_map(self):
        self.fit = True
        self.view = "map"
        self.view_button.configure(text="Wealth chart")
        self.draw()
 
    def toggle_view(self):
        self.view = "wealth" if self.view == "map" else "map"
        self.view_button.configure(text="Show map" if self.view == "wealth" else "Wealth chart")
        self.draw()
 
    def _zoom(self, event, factor):
        """Zoom around the mouse pointer so the point under it stays put."""
        if self.view != "map" or self.world is None:
            return
        new_cell = max(3.0, min(90.0, self.cell * factor))
        world_x = (event.x - self.off_x) / self.cell
        world_y = (event.y - self.off_y) / self.cell
        self.cell = new_cell
        self.off_x = event.x - world_x * new_cell
        self.off_y = event.y - world_y * new_cell
        self.fit = False
        self.draw()
 
    def _on_press(self, event):
        self._drag = (event.x, event.y)
        self._moved = False
 
    def _on_drag(self, event):
        if self._drag is None or self.view != "map":
            return
        dx, dy = event.x - self._drag[0], event.y - self._drag[1]
        if abs(dx) + abs(dy) > 3:
            self._moved = True
        if self._moved:
            self.off_x += dx
            self.off_y += dy
            self._drag = (event.x, event.y)
            self.fit = False
            self.draw()
 
    def _on_release(self, event):
        if not self._moved and self.view == "map":
            self._select_at(event.x, event.y)  # a click, not a drag
        self._drag = None
 
    def _cell_at(self, x, y):
        return int((y - self.off_y) // self.cell), int((x - self.off_x) // self.cell)
 
    def _agents_at(self, row, col):
        return [a for a in self.population.agents if (a.pos_x, a.pos_y) == (row, col)]
 
    def _select_at(self, x, y):
        row, col = self._cell_at(x, y)
        found = self._agents_at(row, col)
        for d_row in (-1, 0, 1):          # be forgiving: also check neighbours
            for d_col in (-1, 0, 1):
                found = found or self._agents_at(row + d_row, col + d_col)
        self.selected_id = found[0].id if found else None
        if found:
            self.notebook.select(1)       # jump to the Agents tab
        self.refresh_agent_table()
        self.refresh_agent_detail()
        self.draw()
 
    def _on_hover(self, event):
        if self.world is None or self.view != "map":
            return
        row, col = self._cell_at(event.x, event.y)
        if not (0 <= row < self.world.rows and 0 <= col < self.world.cols):
            self.hover_label.configure(text="Hover over the map for details.")
            return
        text = "({}, {})".format(row, col)
        building = self.world.grid[row][col]
        if building:
            text += "  ·  " + building_names[building]
            if building in self.world.building_jobs:
                holders = self.world.building_jobs[(row, col)]
                text += "  ·  {}/{} jobs filled".format(
                    len(holders), self.world.job_capacities[(row, col)])
        agents = self._agents_at(row, col)
        if agents:
            text += "  ·  " + ", ".join(
                "Agent {} ({})".format(a.id, agent_status(a)) for a in agents)
        self.hover_label.configure(text=text)
 
    # ---------------------------------------------------------- 7. drawing
    def _show_canvas_message(self, title, detail=None):
        """Paint a status message so long resets never look like a blank window."""
        if not hasattr(self, "canvas") or self.canvas is None:
            return
        try:
            if not self.canvas.winfo_exists():
                return
        except tk.TclError:
            return
        canvas = self.canvas
        canvas.delete("all")
        width = max(canvas.winfo_width(), 100)
        height = max(canvas.winfo_height(), 100)
        canvas.create_rectangle(0, 0, width, height, fill=BG, outline="")
        canvas.create_text(
            width / 2, height / 2 - 12, text=title,
            fill=TEXT, font=(FONT, 16, "bold"),
        )
        if detail:
            canvas.create_text(
                width / 2, height / 2 + 16, text=detail,
                fill=MUTED, font=(FONT, 11),
            )
        # update_idletasks only — full update() re-enters event handlers and can
        # destroy widgets mid-construction (e.g. the config dialog canvas).
        try:
            self.root.update_idletasks()
        except tk.TclError:
            return

    def draw(self):
        if self.world is None:
            self._show_canvas_message(
                "No simulation loaded",
                "Open Config, pick a preset, then Start Simulation.",
            )
            return
        if self.view == "wealth":
            self._draw_wealth_chart()
        else:
            self._draw_map()
 
    def _draw_map(self):
        canvas = self.canvas
        canvas.delete("all")
        width, height = max(canvas.winfo_width(), 100), max(canvas.winfo_height(), 100)
        rows, cols = self.world.rows, self.world.cols
        if self.fit:  # largest square cells that fit, centred
            self.cell = max(2.0, min(width / cols, height / rows))
            self.off_x = (width - self.cell * cols) / 2
            self.off_y = (height - self.cell * rows) / 2
        cell, ox, oy = self.cell, self.off_x, self.off_y
 
        canvas.create_rectangle(ox, oy, ox + cell * cols, oy + cell * rows,
                                fill="#0e1729", outline=BORDER)
        # Tint each region so the areas are visible at a glance.
        for region in self.world.regions:
            canvas.create_rectangle(
                ox + region["col_start"] * cell, oy + region["row_start"] * cell,
                ox + (region["col_end"] + 1) * cell, oy + (region["row_end"] + 1) * cell,
                fill=REGION_TINTS[region["id"] % len(REGION_TINTS)], outline="")
        if cell >= 12:  # grid lines only when zoomed in enough to be useful
            for i in range(cols + 1):
                canvas.create_line(ox + i * cell, oy, ox + i * cell, oy + rows * cell, fill="#16223a")
            for i in range(rows + 1):
                canvas.create_line(ox, oy + i * cell, ox + cols * cell, oy + i * cell, fill="#16223a")
 
        pad = cell * 0.12 if cell >= 9 else 0
        for row, col, kind in self.buildings:
            x0, y0 = ox + col * cell, oy + row * cell
            if x0 > width or y0 > height or x0 + cell < 0 or y0 + cell < 0:
                continue  # off-screen
            color, label = BUILDINGS[kind]
            canvas.create_rectangle(x0 + pad, y0 + pad, x0 + cell - pad, y0 + cell - pad,
                                    fill=color, outline="")
            if cell >= 15:
                canvas.create_text(x0 + cell / 2, y0 + cell / 2, text=label, fill=BG,
                                   font=(FONT, max(7, int(cell * 0.28)), "bold"))
 
        # Region borders and names, drawn over the buildings so they stay visible.
        for region in self.world.regions:
            x0 = ox + region["col_start"] * cell
            y0 = oy + region["row_start"] * cell
            x1 = ox + (region["col_end"] + 1) * cell
            y1 = oy + (region["row_end"] + 1) * cell
            canvas.create_rectangle(x0, y0, x1, y1, outline=ACCENT, width=2)
            canvas.create_text(x0 + 8, y0 + 6, anchor="nw", text=region["name"],
                               fill="#ffffff",
                               font=(FONT, max(9, min(16, int(cell * 0.9))), "bold"))
        selected = self._find_agent(self.selected_id) if self.selected_id else None
        by_cell = {}
        for agent in self.population.agents:
            by_cell.setdefault((agent.pos_x, agent.pos_y), []).append(agent)
        radius = max(3.5, cell * 0.32)
        for (row, col), group in by_cell.items():
            cx, cy = ox + (col + 0.5) * cell, oy + (row + 0.5) * cell
            if cx < -cell or cy < -cell or cx > width + cell or cy > height + cell:
                continue
            is_selected = selected in group
            if is_selected:  # dashed ring so the chosen agent is easy to find
                canvas.create_oval(cx - radius * 2.2, cy - radius * 2.2,
                                   cx + radius * 2.2, cy + radius * 2.2,
                                   outline=ACCENT, width=2, dash=(3, 3))
            canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius,
                               fill=STATUS_COLORS[agent_group_status(group)],
                               outline="#ffffff" if is_selected else BG, width=2)
            if len(group) > 1:
                canvas.create_text(cx + radius, cy - radius, text=str(len(group)),
                                   fill=TEXT, font=(FONT, 8, "bold"))
        if not self.population.agents:
            canvas.create_text(width / 2, 30, text="All agents have died.",
                               fill="#f87171", font=(FONT, 14, "bold"))
            
            # Add a button to the map too when all died
            canvas.create_rectangle(width/2 - 70, height - 60, width/2 + 70, height - 20,
                                   fill=ACCENT, outline="", tags="config_btn")
            canvas.create_text(width/2, height - 40, text="Re-configure", fill=BG,
                              font=(FONT, 12, "bold"), tags="config_btn")
            canvas.tag_bind("config_btn", "<Button-1>", lambda e: self.open_config_and_reset())
            canvas.configure(cursor="hand2")
 
    def _draw_wealth_chart(self):
        """Lorenz curve of final wealth (the further from the diagonal, the more unequal)."""
        canvas = self.canvas
        canvas.delete("all")
        width, height = max(canvas.winfo_width(), 100), max(canvas.winfo_height(), 100)
        wealth = sorted(max(0, a.wealth) for a in self.population.all_agents)
        canvas.create_text(width / 2, 24, text="Wealth Inequality",
                           font=(FONT, 16, "bold"), fill=TEXT)
        if not wealth:
            canvas.create_text(width / 2, height / 2, text="No agent wealth data.",
                               font=(FONT, 11), fill=MUTED)
            return
        gini = self.population.wealth_gini_coefficient()
        canvas.create_text(width / 2, 48, text="Gini coefficient: {:.3f}".format(gini),
                           font=(FONT, 11), fill=MUTED)
        left, right, top, bottom = 76, width - 36, 80, height - 60
        for tick in range(6):
            share = tick / 5
            x, y = left + share * (right - left), bottom - share * (bottom - top)
            canvas.create_line(x, top, x, bottom, fill="#16223a")
            canvas.create_line(left, y, right, y, fill="#16223a")
            canvas.create_text(left - 10, y, text="{}%".format(tick * 20), anchor="e",
                               font=(FONT, 9), fill=MUTED)
            canvas.create_text(x, bottom + 16, text="{}%".format(tick * 20),
                               font=(FONT, 9), fill=MUTED)
        canvas.create_line(left, bottom, right, top, fill="#64748b", width=2, dash=(5, 4))
        total, running, points = sum(wealth), 0, [left, bottom]
        for i, value in enumerate(wealth, start=1):
            running += value
            share = running / total if total else i / len(wealth)
            points += [left + (i / len(wealth)) * (right - left),
                       bottom - share * (bottom - top)]
        canvas.create_line(*points, fill=ACCENT, width=3)
        canvas.create_text(width / 2, height - 24, text="Cumulative share of agents",
                           font=(FONT, 10), fill=MUTED)
        canvas.create_text(left, top - 8, text="Cumulative wealth", anchor="sw",
                           font=(FONT, 10), fill=MUTED)
        
        if self.final_reported:
            # Create a clickable button area on the canvas or just a hint
            canvas.create_rectangle(width/2 - 70, height/2 - 20, width/2 + 70, height/2 + 20,
                                   fill=ACCENT, outline="", tags="config_btn")
            canvas.create_text(width/2, height/2, text="Re-configure", fill=BG,
                              font=(FONT, 12, "bold"), tags="config_btn")
            canvas.tag_bind("config_btn", "<Button-1>", lambda e: self.open_config_and_reset())
            canvas.configure(cursor="hand2")

    def open_config_and_reset(self):
        """Stops the run, displays parameter dialog, and resets simulation with chosen values."""
        self.stop()
        self._show_canvas_message(
            "Opening configuration…",
            "Choose a preset, then Start Simulation.",
        )

        # Use current_config if it exists, otherwise load default.json
        if self.current_config is None:
            try:
                with open(DEFAULT_CONFIG_PATH, "r", encoding="utf-8") as f:
                    base_config = json.load(f)
            except Exception:
                base_config = {}
        else:
            base_config = self.current_config

        try:
            dialog = ConfigDialog(self.root, base_config)
        except tk.TclError as error:
            self._log("Could not open configuration dialog: {}".format(error))
            self._show_canvas_message(
                "Configuration failed to open",
                "Click Config in the toolbar to try again.",
            )
            return
        self.root.wait_window(dialog)

        if getattr(dialog, "result", None):
            self.current_config = dialog.result
            self.reset(active_config=self.current_config)
        else:
            self._show_canvas_message(
                "No simulation loaded",
                "Open Config, pick a preset, then Start Simulation.",
            )
 
 
def launch():
    root = tk.Tk()
    SimulationWindow(root)
    root.mainloop()
