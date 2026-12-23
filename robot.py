"""Maral - a small desktop AI helper.

Install on Windows:   python robot.py --install
Run without install:  python robot.py
"""
import base64
import io
import json
import os
import queue
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import uuid
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import quote

APP = "RobotAssistant"
DATA = Path(os.getenv("APPDATA") or Path.home() / ".config") / APP
CONFIG, CHATS = DATA / "config.json", DATA / "chats.json"

# provider: (address, key name, models to try in order)
PROVIDERS = {
    "Groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", ["openai/gpt-oss-120b"]),
    "Gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY",
               ["gemini-3.8-flash", "gemini-3.5-flash-lite"]),
}

TASKS = {
    "General": "You are a helpful personal assistant.",
    "Coding": "You are an expert programmer. Give working code, then a short explanation.",
    "Project": "You are a project mentor. Break work into small steps and point out risks.",
    "Email": "Draft a clear, polite email with a subject line. Use [brackets] for unknown details.",
    "Message": "Write a short, natural message. Reply with only the message text.",
}
PLAIN = " Your name is Maral. The chat window shows plain text, so avoid tables, bold and headings."

NAME = "Maral"
BG, FIELD, TEXT, DIM, ACCENT = "#ffffff", "#f5f3ff", "#1f2937", "#6b7280", "#7c3aed"
# task button colours: (normal, selected)
COLOURS = {"General": ("#f3e8ff", "#d8b4fe"), "Coding": ("#dbeafe", "#93c5fd"),
           "Project": ("#dcfce7", "#86efac"), "Email": ("#ffedd5", "#fdba74"),
           "Message": ("#fce7f3", "#f9a8d4")}


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_json(path, data):
    DATA.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- AI
def stream_reply(config, messages):
    """Yield the answer piece by piece, moving to the next model if one fails."""
    from openai import OpenAI
    errors = []
    for name, (url, key_name, models) in PROVIDERS.items():
        if not config.get(key_name):
            continue
        for model in models:
            started = False
            try:
                client = OpenAI(base_url=url, api_key=config[key_name],
                                max_retries=1, timeout=60)
                for chunk in client.chat.completions.create(
                        model=model, messages=messages, stream=True):
                    piece = chunk.choices[0].delta.content if chunk.choices else None
                    if piece:
                        started = True
                        yield piece
                if started:
                    return
                errors.append(f"{name}: empty reply")
            except Exception as e:
                if started:
                    raise
                errors.append(f"{name} ({model}): {e}")
    raise RuntimeError("\n".join(errors) or "Add an API key in Settings.")


def make_frames(height):
    """Make every pose of the robot from the one picture."""
    from PIL import Image, ImageDraw, ImageOps
    art = Image.open(io.BytesIO(base64.b64decode(ROBOT_ICON))).convert("RGBA")
    big = art.resize((art.width * 8, art.height * 8), Image.LANCZOS)
    size = (round(art.width * height / art.height * 1.3), round(height * 1.08))

    def eyes(look):
        img = big.copy()
        d = ImageDraw.Draw(img)

        def oval(cx, cy, rx, ry, colour):
            d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=colour)

        for cx, cy, rx, ry in ((446, 563, 112, 116), (789, 522, 74, 108)):
            if look == "blink":
                oval(cx, cy, rx, ry, (38, 42, 58, 255))
                d.arc((cx - rx * .7, cy - ry * .6, cx + rx * .7, cy + ry * .3), 20, 160,
                      fill=(190, 218, 230, 255), width=16)
                continue
            px = cx + rx * {"left": -.27, "centre": 0, "right": .27}[look]
            oval(cx, cy, rx - 6, ry - 6, (190, 218, 230, 255))
            oval(px, cy, rx * .66, ry * .66, (36, 40, 62, 255))
            oval(px - rx * .2, cy - ry * .28, rx * .21, ry * .19, "white")
            oval(px + rx * .22, cy + ry * .23, rx * .09, ry * .08, "white")
        return img.resize((round(art.width * height / art.height), height), Image.LANCZOS)

    def photo(img, angle=0):
        frame = Image.new("RGBA", size)
        frame.paste(img, ((size[0] - img.width) // 2, size[1] - img.height))
        frame = frame.rotate(angle, Image.BICUBIC, center=(size[0] / 2, size[1]))
        # hard edges, so no dark fringe shows on the see-through window
        frame.putalpha(frame.getchannel("A").point(lambda a: 255 if a > 127 else 0))
        data = io.BytesIO()
        frame.save(data, "PNG")
        return tk.PhotoImage(data=base64.b64encode(data.getvalue()))

    poses = {look: eyes(look) for look in ("centre", "left", "right", "blink")}
    frames = {}
    for facing in (1, -1):  # 1 = as drawn, -1 = turned the other way
        def turned(img):
            return img if facing == 1 else ImageOps.mirror(img)

        for look in poses:
            # a mirrored picture swaps left and right
            source = {"left": "right", "right": "left"}.get(look, look) if facing < 0 else look
            frames[facing, look] = photo(turned(poses[source]))
        front = turned(poses["centre"])
        for name, angle in (("step1", 7), ("step2", -7)):
            frames[facing, name] = photo(front, angle)
        frames[facing, "turn"] = photo(front.resize((int(front.width * .7), height), Image.LANCZOS))
    return frames, size


def button(parent, text, command, bg="#ede9fe", fg=TEXT):
    return tk.Button(parent, text=text, command=command, bg=bg, fg=fg, relief="flat",
                     activebackground=bg, activeforeground=fg, bd=0, highlightthickness=0,
                     padx=12, pady=5, cursor="hand2", font=("Segoe UI", 10))


# ---------------------------------------------------------------- App
class Robot:
    def __init__(self, root):
        self.root = root
        self.config = read_json(CONFIG)
        self.chats = read_json(CHATS)
        self.events = queue.Queue()
        self.busy = False
        self.files = []
        self.new_chat_data()
        self.build_robot()
        self.build_chat()
        self.render()
        self.poll()
        self.walk()

    # --- floating robot
    def build_robot(self):
        r = self.root
        key = "#010203"  # this colour becomes see-through on Windows
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        if sys.platform == "win32":
            r.attributes("-transparentcolor", key)
        s = max(1.0, r.winfo_fpixels("1i") / 96)
        self.frames, self.size = make_frames(185 if s >= 1.3 else 130)
        width, height = self.size
        self.facing, self.look, self.tick, self.turning, self.blinking = 1, "centre", 0, 0, 0
        r.geometry(f"{width}x{height}+{r.winfo_screenwidth() - width - 40}"
                   f"+{r.winfo_screenheight() - height - 90}")
        c = tk.Canvas(r, width=width, height=height, bg=key, highlightthickness=0,
                      cursor="hand2")
        c.pack()
        self.canvas = c
        self.sprite = c.create_image(0, 0, image=self.frames[1, "centre"], anchor="nw")
        self.walking = tk.BooleanVar(value=self.config.get("walk", True))
        self.target, self.rest, self.held = None, 100, False
        c.bind("<Button-1>", self.press)
        c.bind("<B1-Motion>", self.drag)
        c.bind("<ButtonRelease-1>", self.release)
        menu = tk.Menu(r, tearoff=0)
        menu.add_command(label="Open chat", command=self.show)
        menu.add_checkbutton(label="Walk around", variable=self.walking,
                             command=self.save_walk)
        menu.add_command(label="Quit", command=r.destroy)
        c.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))

    def save_walk(self):
        self.config["walk"] = self.walking.get()
        write_json(CONFIG, self.config)

    def face(self, direction):
        if direction != self.facing:
            self.facing, self.turning = direction, 5

    def walk(self):
        """One animation step: stroll, turn, look around and blink."""
        r = self.root
        self.tick += 1
        x, y = r.winfo_x(), r.winfo_y()
        width, height = self.size
        pointed = (0 <= r.winfo_pointerx() - x < width
                   and 0 <= r.winfo_pointery() - y < height)
        moving = False
        if self.walking.get() and not (self.held or pointed or self.win.state() == "normal"):
            if self.rest:
                self.rest -= 1
            elif self.target is None:
                self.target = (random.randint(0, max(0, r.winfo_screenwidth() - width)),
                               random.randint(0, max(0, r.winfo_screenheight() - height - 60)))
            else:
                dx, dy = self.target[0] - x, self.target[1] - y
                distance = max(abs(dx), abs(dy))
                if distance <= 2:
                    self.target, self.rest, self.look = None, random.randint(80, 250), "centre"
                else:
                    moving = True
                    if abs(dx) > 20:
                        self.face(1 if dx > 0 else -1)
                    if not self.turning:
                        r.geometry(f"+{x + round(2 * dx / distance)}+{y + round(2 * dy / distance)}")

        if not moving and not self.turning and self.tick % 35 == 0:
            choice = random.choice(["left", "right", "centre", "centre", "turn"])
            if choice == "turn":
                self.face(-self.facing)
            else:
                self.look = choice
        if self.tick % 90 == 0:
            self.blinking = 4

        if self.turning:
            self.turning -= 1
            pose = "turn"
        elif self.blinking:
            self.blinking -= 1
            pose = "blink"
        elif pointed or self.held:
            pose = "centre"  # looks at you
        elif moving:
            pose = ("step1", "centre", "step2", "centre")[self.tick // 6 % 4]
        else:
            pose = self.look
        self.canvas.itemconfig(self.sprite, image=self.frames[self.facing, pose])
        r.after(40, self.walk)

    def press(self, e):
        self.held = True
        self.start = (e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y())
        self.moved = False

    def drag(self, e):
        dx, dy = e.x_root - self.start[0], e.y_root - self.start[1]
        if abs(dx) + abs(dy) > 4:
            self.moved = True
            self.root.geometry(f"+{self.start[2] + dx}+{self.start[3] + dy}")

    def release(self, _):
        self.held, self.target, self.rest = False, None, 150
        if not self.moved:
            self.win.withdraw() if self.win.state() == "normal" else self.show()

    def show(self):
        self.win.deiconify()
        self.win.lift()
        self.entry.focus_set()

    # --- chat window
    def build_chat(self):
        w = self.win = tk.Toplevel(self.root)
        w.title(NAME)
        self.icon = tk.PhotoImage(data=ROBOT_ICON)
        w.iconphoto(True, self.icon)
        w.configure(bg=BG)
        s = max(1.0, w.winfo_fpixels("1i") / 96)
        w.geometry(f"{int(560 * s)}x{int(640 * s)}")
        w.minsize(int(460 * s), int(420 * s))
        w.protocol("WM_DELETE_WINDOW", w.withdraw)  # closing returns to the robot

        style = ttk.Style(w)
        style.theme_use("clam")
        style.configure("TCombobox", fieldbackground=BG, background=FIELD,
                        bordercolor="#ddd6fe", lightcolor=BG, darkcolor=BG, padding=5)
        style.map("TCombobox", fieldbackground=[("readonly", BG)],
                  selectbackground=[("readonly", BG)], selectforeground=[("readonly", TEXT)])
        style.configure("Vertical.TScrollbar", background="#ddd6fe", troughcolor=BG,
                        bordercolor=BG, lightcolor="#ddd6fe", darkcolor="#ddd6fe",
                        arrowcolor=ACCENT)

        top = tk.Frame(w, bg=ACCENT, padx=12, pady=10)
        top.pack(fill="x")
        tk.Label(top, text=NAME, bg=ACCENT, fg="white",
                 font=("Segoe UI", 16, "bold")).pack(side="left")
        button(top, "Settings", self.settings, "white", ACCENT).pack(side="right")
        button(top, "Delete", self.delete_chat, "white", "#dc2626").pack(side="right", padx=6)
        button(top, "New chat", self.new_chat, "#fde047").pack(side="right")
        stripe = tk.Frame(w, height=4)
        stripe.pack(fill="x")
        for colour in ("#ec4899", "#f97316", "#facc15", "#22c55e", "#06b6d4"):
            tk.Frame(stripe, bg=colour, height=4).pack(side="left", fill="x", expand=True)

        row = tk.Frame(w, bg=BG, padx=10, pady=8)
        row.pack(fill="x")
        self.task = tk.StringVar(value="General")
        for name in TASKS:
            tk.Radiobutton(row, text=name, value=name, variable=self.task, indicatoron=False,
                           bg=COLOURS[name][0], fg=TEXT, selectcolor=COLOURS[name][1],
                           activebackground=COLOURS[name][1], activeforeground=TEXT,
                           relief="flat", offrelief="flat", overrelief="flat", bd=0,
                           highlightthickness=0, padx=10, pady=4,
                           font=("Segoe UI", 10)).pack(side="left", padx=(0, 5))
        self.history = ttk.Combobox(w, state="readonly")
        self.history.pack(fill="x", padx=10)
        self.history.bind("<<ComboboxSelected>>", self.open_chat)

        # Bottom area is packed first so it stays visible in a small window.
        bottom = tk.Frame(w, bg=BG, padx=10, pady=10)
        bottom.pack(side="bottom", fill="x")
        tools = tk.Frame(bottom, bg=BG)
        tools.pack(fill="x", pady=(0, 6))
        button(tools, "Attach file", self.attach, "#dbeafe").pack(side="left")
        button(tools, "Copy reply", self.copy, "#ffedd5").pack(side="left", padx=6)
        button(tools, "WhatsApp", self.whatsapp, "#15803d", "white").pack(side="left")
        self.status = tk.Label(tools, bg=BG, fg=DIM, font=("Segoe UI", 9))
        self.status.pack(side="right")
        self.send_button = button(bottom, "Send", self.send, ACCENT, "white")
        self.send_button.pack(side="right", fill="y", padx=(8, 0))
        self.entry = tk.Text(bottom, height=3, wrap="word", bg=FIELD, fg=TEXT, relief="flat",
                             insertbackground=TEXT, padx=10, pady=8, font=("Segoe UI", 11),
                             highlightthickness=1, highlightbackground="#c4b5fd",
                             highlightcolor=ACCENT)
        self.entry.pack(fill="x", expand=True)
        self.entry.bind("<Return>", self.enter)

        middle = tk.Frame(w, bg=BG)
        middle.pack(fill="both", expand=True, padx=10, pady=(8, 0))
        bar = ttk.Scrollbar(middle)
        bar.pack(side="right", fill="y")
        self.view = tk.Text(middle, wrap="word", bg=BG, fg=TEXT, relief="flat", height=5,
                            padx=8, pady=8, font=("Segoe UI", 11), yscrollcommand=bar.set,
                            highlightthickness=0, state="disabled")
        self.view.pack(fill="both", expand=True)
        bar.config(command=self.view.yview)
        for tag, colour in (("you", "#2563eb"), ("bot", "#db2777")):
            self.view.tag_config(tag, foreground=colour, font=("Segoe UI", 10, "bold"),
                                 spacing1=14, spacing3=4)
        for tag, colour, left, right in (("mine", "#dbeafe", 60, 8), ("reply", "#f5f3ff", 8, 30)):
            self.view.tag_config(tag, background=colour, lmargin1=left, lmargin2=left,
                                 rmargin=right, lmargincolor=BG, rmargincolor=BG,
                                 spacing1=3, spacing3=3)
        self.view.tag_config("you", lmargin1=60)
        self.view.tag_config("bot", lmargin1=8)
        self.view.tag_config("error", foreground="#b91c1c")
        self.view.tag_raise("sel")
        w.withdraw()

    def write(self, text, tag=None):
        self.view.config(state="normal")
        self.view.insert("end", text, tag)
        self.view.config(state="disabled")
        self.view.see("end")

    def render(self):
        self.view.config(state="normal")
        self.view.delete("1.0", "end")
        self.view.config(state="disabled")
        if not self.chat["messages"]:
            self.write("Hi! I am Maral. How can I help you today?\n", "reply")
        for m in self.chat["messages"]:
            mine = m["role"] == "user"
            self.write(("You" if mine else NAME) + "\n", "you" if mine else "bot")
            self.write(m.get("shown", m["content"]) + "\n", "mine" if mine else "reply")
        self.ids = list(reversed(self.chats))
        self.history["values"] = [self.chats[i]["title"] for i in self.ids]
        self.history.set(self.chat["title"] or "Recent chats")

    # --- chats
    def new_chat_data(self):
        self.chat_id, self.chat = uuid.uuid4().hex, {"title": "", "messages": []}

    def new_chat(self):
        if not self.busy:
            self.new_chat_data()
            self.files = []
            self.status.config(text="")
            self.render()

    def open_chat(self, _):
        if not self.busy:
            self.chat_id = self.ids[self.history.current()]
            self.chat = self.chats[self.chat_id]
        self.render()

    def delete_chat(self):
        if not self.busy and messagebox.askyesno("Delete", "Delete this chat?", parent=self.win):
            self.chats.pop(self.chat_id, None)
            write_json(CHATS, self.chats)
            self.new_chat()

    # --- actions
    def attach(self):
        for path in filedialog.askopenfilenames(parent=self.win):
            text = Path(path).read_text(encoding="utf-8", errors="ignore")[:12000]
            self.files.append((Path(path).name, text))
        if self.files:
            self.status.config(text=f"{len(self.files)} file(s) attached")

    def last_reply(self):
        replies = [m["content"] for m in self.chat["messages"] if m["role"] == "assistant"]
        return replies[-1] if replies else ""

    def copy(self):
        if self.last_reply():
            self.win.clipboard_clear()
            self.win.clipboard_append(self.last_reply())
            self.status.config(text="Copied")

    def whatsapp(self):
        if self.last_reply():
            webbrowser.open("https://wa.me/?text=" + quote(self.last_reply()[:2000]))

    def settings(self):
        d = tk.Toplevel(self.win, bg=BG, padx=16, pady=16)
        d.title("API keys")
        d.transient(self.win)
        entries = {}
        for name, (_, key_name, _m) in PROVIDERS.items():
            tk.Label(d, text=f"{name} API key", bg=BG, fg=TEXT).pack(anchor="w")
            e = tk.Entry(d, width=52, show="*", bg=FIELD, fg=TEXT)
            e.insert(0, self.config.get(key_name, ""))
            e.pack(pady=(2, 10))
            entries[key_name] = e

        def save():
            self.config.update({k: e.get().strip() for k, e in entries.items()})
            write_json(CONFIG, self.config)
            d.destroy()

        button(d, "Save", save, ACCENT, "white").pack()

    def enter(self, e):
        if not e.state & 1:  # Shift+Enter makes a new line
            self.send()
            return "break"

    def send(self):
        text = self.entry.get("1.0", "end").strip()
        if self.busy or not (text or self.files):
            return
        if not any(self.config.get(k) for _, k, _m in PROVIDERS.values()):
            self.settings()
            return
        text = text or "Please look at the attached file."
        full = text + "".join(f"\n\n--- File: {n} ---\n{b}" for n, b in self.files)
        shown = text + "".join(f"\n[file: {n}]" for n, _ in self.files)
        history = [{"role": m["role"], "content": m["content"]}
                   for m in self.chat["messages"][-10:]]
        request = [{"role": "system", "content": TASKS[self.task.get()] + PLAIN}, *history,
                   {"role": "user", "content": full}]
        self.pending = {"role": "user", "content": full, "shown": shown}
        self.answer, self.busy = "", True
        self.entry.delete("1.0", "end")
        self.write("You\n", "you")
        self.write(shown + "\n", "mine")
        self.write(NAME + "\n", "bot")
        self.status.config(text="Thinking...")
        self.send_button.config(state="disabled")
        threading.Thread(target=self.work, args=(request,), daemon=True).start()

    def work(self, request):  # runs in the background; never touches the window
        try:
            for piece in stream_reply(self.config, request):
                self.events.put(("piece", piece))
            self.events.put(("done", None))
        except Exception as e:
            self.events.put(("error", str(e)))

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "piece":
                self.answer += value
                self.write(value, "reply")
                continue
            self.busy = False
            self.send_button.config(state="normal")
            if kind == "done":
                self.status.config(text="")
                self.chat["messages"] += [self.pending,
                                          {"role": "assistant", "content": self.answer}]
                self.chat["title"] = self.chat["title"] or self.pending["shown"][:40]
                self.chats[self.chat_id] = self.chat
                write_json(CHATS, self.chats)
                self.files = []
                self.render()
            else:
                self.status.config(text="Failed")
                self.write(f"\nCould not get a reply.\n{value}\n", "error")
                self.entry.insert("1.0", self.pending["shown"].split("\n[file:")[0])
        self.root.after(50, self.poll)


# ---------------------------------------------------------------- Robot picture (PNG)
ROBOT_ICON = (
    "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"
    "F1GLQLBEO3S1AAAAAElFTkSuQmCC"
)


# ---------------------------------------------------------------- Installer
def make_icon(path):
    from PIL import Image
    robot = Image.open(io.BytesIO(base64.b64decode(ROBOT_ICON))).convert("RGBA")
    robot.thumbnail((256, 256))
    square = Image.new("RGBA", (256, 256))
    square.paste(robot, ((256 - robot.width) // 2, (256 - robot.height) // 2))
    square.save(path, sizes=[(256, 256), (64, 64), (48, 48), (32, 32), (16, 16)])


def install():
    """Build a single .exe, then add Desktop and Start menu shortcuts."""
    if sys.platform != "win32":
        sys.exit("The installer is for Windows.")
    print("Step 1 of 3: installing packages...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-U",
                           "openai", "pyinstaller", "pillow"])
    target = Path(os.environ["LOCALAPPDATA"]) / APP
    target.mkdir(parents=True, exist_ok=True)
    print("Step 2 of 3: building the app (this takes a few minutes)...")
    with tempfile.TemporaryDirectory() as tmp:
        icon = Path(tmp) / "robot.ico"
        make_icon(icon)
        subprocess.check_call(
            [sys.executable, "-m", "PyInstaller", "--onefile", "--windowed", "--noconfirm",
             "--name", NAME, "--icon", str(icon), "--collect-submodules", "openai",
             "--distpath", tmp + "/dist", "--workpath", tmp + "/build", "--specpath", tmp,
             str(Path(__file__).resolve())], cwd=tmp)
        exe = target / f"{NAME}.exe"
        shutil.copy2(Path(tmp) / "dist" / f"{NAME}.exe", exe)
    print("Step 3 of 3: creating shortcuts...")
    script = (
        "$w = New-Object -ComObject WScript.Shell; "
        "foreach ($f in 'Desktop','Programs') { "
        "$l = $w.CreateShortcut((Join-Path ([Environment]::GetFolderPath($f)) "
        "'Maral.lnk')); $l.TargetPath = $env:ROBOT_EXE; $l.Save(); "
        "Remove-Item -ErrorAction SilentlyContinue "
        "(Join-Path ([Environment]::GetFolderPath($f)) 'Robot Assistant.lnk') }; exit 0")
    subprocess.check_call(["powershell", "-NoProfile", "-Command", script],
                          env={**os.environ, "ROBOT_EXE": str(exe)})
    try:
        (target / f"{APP}.exe").unlink(missing_ok=True)  # the old app
    except OSError:
        pass
    print("\nDone! Double-click 'Maral' on your Desktop.")
    print("Then open the chat, click Settings and enter your own API key.")


def main():
    if "--install" in sys.argv:
        return install()
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    Robot(root)
    root.mainloop()


if __name__ == "__main__":
    main()
