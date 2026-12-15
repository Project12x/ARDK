"""Local character contact editor. All authoring coordinates are native pixels."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import tkinter as tk
from tkinter import messagebox, filedialog
import subprocess
from datetime import datetime

from PIL import Image, ImageTk
from character import check, read, validate

BG, WELL, PANEL, CONTROL = "#1b1c1e", "#17181a", "#202124", "#292a2d"
FG, QUIET, LINE = "#e3e2dd", "#b1b4ba", "#3c3e42"
FONT, MONO = ("Segoe UI", 11), ("Consolas", 11)


def save(path, original, data):
    """Only replace an explicitly opened character file if still current."""
    validate(data)
    payload = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()
    check(len(payload) <= 1024 * 1024, "Edited package exceeds 1 MiB")
    check(path.is_file() and not path.is_symlink() and path.stat().st_size == len(original) and path.read_bytes() == original,
          "Package changed on disk. Reopen it before saving.")
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        pending = Path(file.name)
        file.write(payload)
    try:
        check(read(pending) == data and path.stat().st_size == len(original) and path.read_bytes() == original, "Stale package")
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
    return payload


def drawing(folder, sources, pose):
    key = f"pose{pose}"
    strip = key not in sources
    name = sources.get(key, sources.get("sheet", "poses.png"))
    path = folder / name
    check(path.suffix.lower() == ".png" and path.resolve().parent == folder.resolve(),
          "Use a PNG next to the package")
    if not path.is_file():
        return None
    check(path.stat().st_size <= 8 << 20, "Preview PNG exceeds 8 MiB")
    with Image.open(path, formats=["PNG"]) as image:
        w, h = image.size
        check(h <= 256 and w <= 16384 and image.n_frames == 1, "Unsupported sheet dimensions")
        if strip:
            check(w % h == 0, "Use square cells in the preview strip")
            if pose >= w // h:
                return None
            image = image.crop((pose * h, 0, (pose + 1) * h, h))
        else:
            check(w <= 256, "Pose too wide")
        return image.convert("RGBA")


def studio_take(data, package, clip, out):
    """Compare current attachment and pose against a fresh saved-state reference."""
    from studio_animation import digest, model, write

    validate(data)
    original = read(package)
    frames = data["clips"][clip]
    saved = original["clips"][clip]
    check(1 <= len(saved) == len(frames) <= 64, "Studio needs 1..64 matched exposures")
    check(sum(f["ticks"] for f in frames) == sum(f["ticks"] for f in saved) <= 600,
          "Keep total duration fixed for comparison or save the retimed package first")
    poses = sorted({f["pose"] for f in saved + frames})
    check(len(poses) <= 64, "Studio sheet needs at most 64 unique poses")
    sheet = Image.new("RGBA", (128*len(poses), 128))
    for i, pose in enumerate(poses):
        cel = drawing(package.parent, data.get("sources", {}), pose)
        check(cel is not None and max(cel.size) <= 128, f"Missing or oversized pose {pose}")
        sheet.paste(cel, (128*i+64-cel.width//2, 64-cel.height//2))
    variants = []
    for label, rows in (("Saved", saved), ("Candidate", frames)):
        exposures = [dict(cell=poses.index(f["pose"]), ticks=f["ticks"],
                          cues={"Pose": str(f["pose"]), "Bits": str(f.get("event", 0))}) for f in rows]
        variants.append(dict(name=label, frames=exposures))
    points = []
    for old, new in zip(saved, frames):
        anchors = {"Pivot": [64, 64]}
        for key, row in (("Reference", old), ("Attach", new)):
            point = [64 + v for v in row.get("attach", [0, 0])]
            check(all(0 <= v < 128 for v in point), "Attachment outside Studio review cell")
            anchors[key] = point
        points.append(anchors)
    out.mkdir(exist_ok=False)
    sheet.save(out / "actor.png")
    model(out, data["name"], sheet)
    write(out / "motion.sprite.json", dict(
        schema="studio-sprite/1", subject=data["name"], clip=clip, source="actor.png",
        cell=[128, 128], anchor=[64, 64], scale=1, view_height=128,
        features=["Contact", "Weight"], event="State entry", event_tick=0, variants=variants))
    write(out / "motion.rig.json", dict(schema="studio-rig/1", clip="motion/2",
          sheet_sha256=digest(out / "actor.png"), frames=points, bones={},
          attachments={"Shift": dict(anchor="Attach", target="Reference", offset=[0, 0], tolerance=0)}))
    write(out / "candidate.json", data)


class Desk:
    def __init__(self, root, args, data):
        self.root, self.path, self.data = root, args.package, data
        check(self.path.stat().st_size <= 1024 * 1024, "Oversized character package")
        self.original = self.path.read_bytes()
        check(read(self.path) == data, "Reopen the changed package")
        self.clip, self.index, self.timer = args.preview, 0, None
        self.dirty = False
        root.title("ARDK   /   Character production")
        root.configure(bg=BG, padx=16, pady=16)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.option_add("*Font", FONT)
        title = f"{data['name']}    /    {args.behavior}     ·     Tiled   {args.position[0]}, {args.position[1]} px"
        tk.Label(root, text=title, font=("Segoe UI", 15), fg=FG, bg=BG).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 16))
        self.listing = tk.Listbox(root, width=17, bg=PANEL, fg=FG, borderwidth=0,
                                  selectbackground=FG, selectforeground=BG, exportselection=False)
        self.listing.grid(row=1, column=0, sticky="nsew")
        for clip in data["clips"]:
            self.listing.insert("end", clip)
        self.listing.bind("<<ListboxSelect>>", self.choose)
        self.canvas = tk.Canvas(root, width=480, height=416, bg=WELL, highlightthickness=0)
        self.canvas.grid(row=1, column=1, padx=16)
        inspector = tk.Frame(root, bg=PANEL, padx=12, pady=8)
        inspector.grid(row=1, column=2, sticky="nsew")
        self.entries = {}
        self.target = tk.StringVar(value="attach")
        for key, label in (("pose", "Pose"), ("ticks", "Ticks"), ("event", "Entry bits"),
                           ("hit", "Hit"), ("hurt", "Hurt"), ("attach", "Attach")):
            line = tk.Frame(inspector, bg=PANEL)
            line.pack(fill="x", pady=4)
            if key in ("hit", "hurt", "attach"):
                tk.Radiobutton(line, text=label, variable=self.target, value=key, bg=PANEL,
                               selectcolor=WELL, fg=FG, activebackground=CONTROL, activeforeground=FG).pack(side="left")
            else:
                tk.Label(line, text=label, bg=PANEL, fg=FG).pack(side="left")
            entry = tk.Entry(line, width=16, font=MONO, bg=CONTROL, fg=FG, insertbackground=FG)
            entry.pack(side="right")
            entry.bind("<Return>", self.apply)
            self.entries[key] = entry
            entry.bind("<FocusIn>", lambda e: self.stop())
        self.canvas.bind("<Button-1>", self.begin_drag)
        self.canvas.bind("<ButtonRelease-1>", self.finish_drag)
        self.canvas.bind("<B1-Motion>", self.place)
        tk.Label(inspector, text="Forward, down, half width, half height\nBlank disables a box. Drag to place.",
                 justify="left", fg=QUIET, bg=PANEL, font=("Segoe UI", 10)).pack(pady=10)
        self.button(inspector, "Apply exposure", self.apply, True).pack(fill="x")
        self.button(inspector, "Save package", self.commit).pack(fill="x", pady=6)
        self.button(inspector, "Reset from disk", self.reset).pack(fill="x")
        self.button(inspector, "Compare in Studio", self.compare).pack(fill="x", pady=6)
        bar = tk.Frame(root, bg=BG)
        bar.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(16, 0))
        for name, fn in (("Previous", lambda: self.step(-1)), ("Play / Pause", self.play),
                         ("Next", lambda: self.step(1))):
            self.button(bar, name, fn).pack(side="left", padx=(0, 8))
        self.timeline = tk.Scale(bar, from_=1, orient="horizontal", showvalue=False,
                                 bg=BG, fg=FG, troughcolor=CONTROL, highlightthickness=0)
        self.timeline.pack(side="left", fill="x", expand=True)
        self.timeline.bind("<ButtonRelease-1>", lambda e: self.seek())
        self.timeline.bind("<KeyRelease>", lambda e: self.seek())
        self.status = tk.Label(root, fg=QUIET, bg=BG, font=MONO, anchor="w")
        self.status.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        self.select()
        self.load()

    @staticmethod
    def button(parent, text, fn, primary=False):
        return tk.Button(parent, text=text, command=fn, fg=BG if primary else FG,
                         bg=FG if primary else CONTROL, relief="flat", padx=8, pady=4)

    @property
    def frames(self):
        return self.data["clips"][self.clip]

    def select(self):
        self.listing.selection_clear(0, "end")
        n = list(self.data["clips"]).index(self.clip)
        self.listing.selection_set(n)
        self.listing.see(n)

    def choose(self, _):
        selected = self.listing.curselection()
        if not selected:
            return
        name = self.listing.get(selected[0])
        self.stop()
        if self.apply():
            self.clip, self.index = name, 0
            self.load()
        else:
            self.select()

    def stop(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def step(self, delta):
        self.stop()
        if self.apply():
            self.index = (self.index + delta) % len(self.frames)
            self.load()

    def seek(self):
        target = int(self.timeline.get()) - 1
        self.step(target - self.index)

    def play(self):
        if self.timer is not None:
            self.stop()
        elif self.apply():
            self.schedule()

    def schedule(self):
        def advance():
            self.timer = None
            self.index = (self.index + 1) % len(self.frames)
            self.load()
            self.schedule()
        self.timer = self.root.after(round(self.frames[self.index]["ticks"] * 1000 / 60), advance)

    def load(self):
        self.stop()
        frame = self.frames[self.index]
        self.timeline.configure(to=len(self.frames))
        self.timeline.set(self.index + 1)
        for key, entry in self.entries.items():
            val = frame.get(key, "")
            entry.delete(0, "end")
            entry.insert(0, ", ".join(map(str, val)) if isinstance(val, list) else str(val))
        self.draw()

    def apply(self, _=None):
        self.stop()
        try:
            frame = {}
            for key, entry in self.entries.items():
                text = entry.get().strip()
                if text:
                    frame[key] = ([int(x) for x in text.replace(",", " ").split()]
                                  if key in ("hit", "hurt", "attach") else int(text))
            validate(dict(schema="md-character/1", name="check", clips={"frame": [frame]}))
        except ValueError as error:
            self.status.configure(text=str(error)[:92])
            return False
        if frame != self.frames[self.index]:
            self.frames[self.index] = frame
            self.dirty = self.data != json.loads(self.original.decode("utf-8-sig"))
        self.draw()
        return True

    def begin_drag(self, event):
        self.drag_zoom = self.zoom
        self.place(event)

    def finish_drag(self, event):
        self.drag_zoom = None
        self.draw()

    def place(self, event):
        self.stop()
        key = self.target.get()
        entry = self.entries[key]
        tail = entry.get().replace(",", " ").split()[2:] or ["4", "4"]
        point = [str(round((v - c) / self.zoom)) for v, c in ((event.x, 240), (event.y, 208))]
        entry.delete(0, "end")
        entry.insert(0, ", ".join(point if key == "attach" else point + tail))
        self.apply()

    def draw(self):
        c, frame = self.canvas, self.frames[self.index]
        c.delete("all")
        try:
            image = drawing(self.path.parent, self.data.get("sources", {}), frame["pose"])
        except (ValueError, OSError, Image.DecompressionBombError) as error:
            self.status.configure(text=str(error)[:90])
            self.zoom = 1
            return
        extent = max([32, *(image.size if image else ()), *(
            2 * (abs(v) + pad + 2) for k in ("hit", "hurt", "attach") if k in frame
            for v, pad in zip(frame[k][:2], frame[k][2:] or (0, 0)))])
        self.zoom = z = getattr(self, "drag_zoom", None) or max(1, min(6, 368 // extent))
        for i in range(0, 481, 8*z):
            for x in {240+i, 240-i}:
                c.create_line(x, 0, x, 416, fill=LINE)
            for y in {208+i, 208-i}:
                c.create_line(0, y, 480, y, fill=LINE)
        if image:
            self.photo = ImageTk.PhotoImage(image.resize((image.width*z, image.height*z), Image.Resampling.NEAREST))
            c.create_image(240, 208, image=self.photo)
        for key in ("hit", "hurt"):
            if key not in frame:
                continue
            x, y, w, h = frame[key]
            left, top = 240+(x-w)*z, 208+(y-h)*z
            c.create_rectangle(left, top, 240+(x+w)*z, 208+(y+h)*z,
                               outline=FG, width=2, dash=(5, 3) if key == "hurt" else ())
            c.create_text(left, top, anchor="sw", text=key.upper(), fill=FG, font=MONO)
        if "attach" in frame:
            x, y = frame["attach"]
            x, y = 240+x*z, 208+y*z
            c.create_oval(x-5, y-5, x+5, y+5, outline=FG, width=2)
            c.create_line(240, 208, x, y, fill=FG, dash=(2, 3))
        c.create_text(12, 12, anchor="nw", fill=FG, font=MONO,
                      text=f"{self.clip}  /  {self.index+1} of {len(self.frames)}     {z}×")
        duration = sum(f["ticks"] for f in self.frames)
        art = "Reference pose" if image else "Contact geometry only"
        self.status.configure(text=f"{art}    ·    {duration} ticks at 60 Hz    ·    " +
                              ("Unsaved changes" if self.dirty else "Saved"))

    def reset(self):
        self.stop()
        self.frames[self.index] = json.loads(self.original.decode("utf-8-sig"))["clips"][self.clip][self.index]
        self.dirty = self.data != json.loads(self.original.decode("utf-8-sig"))
        self.load()

    def compare(self):
        if not self.apply():
            return
        directory = filedialog.askdirectory(title="Choose a parent folder for this Studio take")
        if not directory:
            return
        try:
            check(self.path.stat().st_size == len(self.original) and self.path.read_bytes() == self.original, "Source changed on disk")
            folder = Path(directory) / datetime.now().strftime("take-%Y%m%d-%H%M%S-%f")
            studio_take(self.data, self.path, self.clip, folder)
            godot = "D:/Tools/Godot/4.8-stable/Godot_v4.8-stable_win64_console.exe"
            n = str(self.index + 1)
            subprocess.Popen([godot, "--path", "D:/Code/ProductionSuite/studio", "--",
                              "--folder", str(folder), "--mega-drive", "--rig", str(folder / "motion.rig.json"),
                              "--select", "motion/2", n, "--pin", "motion/1", n],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.status.configure(text="Studio take    " + folder.name)
        except (OSError, KeyError, ValueError, Image.DecompressionBombError) as error:
            self.status.configure(text=str(error)[:92])

    def commit(self):
        if not self.apply():
            return False
        try:
            if self.dirty:
                self.original = save(self.path, self.original, self.data)
        except (OSError, ValueError) as error:
            self.status.configure(text=str(error)[:92])
            return False
        self.dirty = False
        self.draw()
        return True

    def close(self):
        self.stop()
        if not self.apply() or self.dirty:
            answer = messagebox.askyesnocancel("Character production", "Save edits before closing?")
            if answer is None or (answer and not self.commit()):
                return
        self.root.destroy()


def preview(args, data):
    root = tk.Tk()
    Desk(root, args, deepcopy(data))
    root.mainloop()
