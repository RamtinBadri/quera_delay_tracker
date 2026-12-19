import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import quera
from . import reports


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("Quera Delay Tracker")

        self.course_var = tk.StringVar()
        self.course_ids: dict[str, int] = {}
        self.assignments_course_id: int | None = None
        self.assignments_state = "loading"
        self.assignment_vars: list[tuple[int, tk.BooleanVar]] = []
        self.refresh_vars: list[tuple[int, tk.BooleanVar]] = []
        self.session = None
        self.folder_var = tk.StringVar(value=quera.OUTPUT_DIR)
        self.name_var = tk.StringVar()
        self.allowed_delay_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Ready")

        tk.Label(root, text="Course").grid(
            row=0, column=0, padx=8, pady=8, sticky="w"
        )
        self.course_box = ttk.Combobox(
            root,
            textvariable=self.course_var,
            width=38,
            state="readonly",
        )
        self.course_box.grid(
            row=0, column=1, columnspan=2, padx=8, pady=8, sticky="we"
        )
        self.course_box.bind("<<ComboboxSelected>>", self.on_course_selected)

        assignments_frame = tk.LabelFrame(root, text="Assignments")
        assignments_frame.grid(
            row=1, column=0, columnspan=3, padx=8, pady=4, sticky="we"
        )

        self.assignments_canvas = tk.Canvas(
            assignments_frame, height=110, highlightthickness=0
        )
        scrollbar = ttk.Scrollbar(
            assignments_frame,
            orient="vertical",
            command=self.assignments_canvas.yview,
        )
        self.assignments_inner = tk.Frame(self.assignments_canvas)
        self.assignments_inner.bind(
            "<Configure>",
            lambda event: self.assignments_canvas.configure(
                scrollregion=self.assignments_canvas.bbox("all")
            ),
        )
        inner_window = self.assignments_canvas.create_window(
            (0, 0), window=self.assignments_inner, anchor="nw"
        )
        self.assignments_canvas.bind(
            "<Configure>",
            lambda event: self.assignments_canvas.itemconfig(
                inner_window, width=event.width
            ),
        )
        self.assignments_canvas.configure(
            yscrollcommand=scrollbar.set
        )
        self.assignments_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        tk.Label(root, text="Save to folder").grid(
            row=2, column=0, padx=8, pady=8, sticky="w"
        )
        tk.Entry(root, textvariable=self.folder_var, width=32).grid(
            row=2, column=1, padx=8, pady=8, sticky="we"
        )
        tk.Button(root, text="Browse...", command=self.browse).grid(
            row=2, column=2, padx=8, pady=8
        )

        tk.Label(root, text="Output file name").grid(
            row=3, column=0, padx=8, pady=8, sticky="w"
        )
        tk.Entry(root, textvariable=self.name_var, width=40).grid(
            row=3, column=1, columnspan=2, padx=8, pady=8, sticky="we"
        )
        tk.Label(
            root,
            text="Optional. Writes <name>_summary.csv",
        ).grid(row=4, column=1, columnspan=2, sticky="w", padx=8)

        tk.Label(root, text="Allowed delay (hours)").grid(
            row=5, column=0, padx=8, pady=8, sticky="w"
        )
        tk.Entry(root, textvariable=self.allowed_delay_var, width=12).grid(
            row=5, column=1, padx=8, pady=8, sticky="w"
        )

        self.button = tk.Button(
            root,
            text="Make Delay Report",
            command=self.make_report,
        )
        self.button.grid(row=6, column=1, padx=8, pady=12, sticky="w")

        self.cookie_button = tk.Button(
            root,
            text="Set Cookie",
            command=self.set_cookie,
        )
        self.cookie_button.grid(row=6, column=0, padx=8, pady=12, sticky="w")

        tk.Label(root, textvariable=self.status_var).grid(
            row=7, column=0, columnspan=3, padx=8, pady=8, sticky="w"
        )

        self.start_session()

    def start_session(self) -> None:
        try:
            session = quera.get_authenticated_session()
        except RuntimeError as error:
            self.session = None
            self.course_ids = {}
            self.course_box["values"] = []
            self._clear_assignments()
            self.button.config(state="disabled")
            self.status_var.set(
                f"{error} Click 'Set Cookie' to log in."
            )
        else:
            self.session = session
            self.button.config(state="normal")
            quera.start_keep_alive(session)
            self.load_courses(session)

    def set_cookie(self) -> None:
        self.cookie_button.config(state="disabled")
        self.status_var.set(
            "Opening Quera login page in a browser window..."
        )

        script = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "setup_cookie.py",
        )

        def worker() -> None:
            try:
                completed = subprocess.run(
                    [sys.executable, script, "--print-cookie"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            except Exception as error:
                self.root.after(
                    0, self.on_cookie_done, -1, str(error), False
                )
                return

            stdout = completed.stdout or ""
            cookie = ""

            for line in stdout.splitlines():
                if line.startswith("QUERA_COOKIE="):
                    cookie = line[len("QUERA_COOKIE="):].strip()

            if completed.returncode == 0 and cookie:
                quera.set_cookie(cookie)

            output = "\n".join(
                line for line in stdout.splitlines()
                if not line.startswith("QUERA_COOKIE=")
            )
            message = (output + "\n" + (completed.stderr or "")).strip()
            self.root.after(
                0,
                self.on_cookie_done,
                completed.returncode,
                message,
                bool(cookie),
            )

        threading.Thread(target=worker, daemon=True).start()

    def on_cookie_done(
        self,
        returncode: int,
        message: str,
        has_cookie: bool,
    ) -> None:
        self.cookie_button.config(state="normal")

        if returncode == 2:
            self.status_var.set(
                "Login cancelled. Click 'Set Cookie' to log in."
            )
            return

        if returncode != 0 or not has_cookie:
            self.status_var.set("Cookie setup failed.")
            messagebox.showerror(
                "Cookie setup failed",
                message or "Login was not completed.",
            )
            return

        self.status_var.set("Logged in. Loading courses...")
        self.start_session()

    def load_courses(self, session) -> None:
        self.status_var.set("Loading courses...")

        def worker() -> None:
            try:
                courses = quera.fetch_courses(session)
            except Exception as error:
                self.root.after(0, self.on_courses, [], str(error))
            else:
                self.root.after(0, self.on_courses, courses, None)

        threading.Thread(target=worker, daemon=True).start()

    def on_courses(self, courses: list[dict], error: str | None) -> None:
        if error:
            if "authentication" in error.lower() or "login" in error.lower():
                self.status_var.set(
                    f"{error} Click 'Set Cookie' to log in again."
                )
            else:
                self.status_var.set(f"Could not load courses: {error}")
            return

        labels = []
        for course in courses:
            label = f"{course['name']} ({course['id']})"
            if course.get("is_archived"):
                label += " [archived]"
            self.course_ids[label] = course["id"]
            labels.append(label)

        self.course_box["values"] = labels

        if labels:
            self.course_box.current(0)
            self.status_var.set(f"Loaded {len(labels)} courses. Loading assignments...")
            self.load_assignments(self.course_ids[labels[0]])
        else:
            self._clear_assignments()
            self.status_var.set("No courses found.")

    def _clear_assignments(self, message: str = "") -> None:
        for child in self.assignments_inner.winfo_children():
            child.destroy()
        self.assignment_vars = []
        self.refresh_vars = []
        self.assignments_course_id = None
        self.assignments_state = "loading"
        if message:
            tk.Label(self.assignments_inner, text=message).pack(anchor="w")

    def on_course_selected(self, _event=None) -> None:
        label = self.course_var.get().strip()
        course_id = self.course_ids.get(label)
        if course_id is not None:
            self.load_assignments(course_id)

    def load_assignments(self, course_id: int) -> None:
        self._clear_assignments("Loading assignments...")
        self.assignments_course_id = course_id
        self.assignments_state = "loading"
        session = self.session

        def worker() -> None:
            try:
                detail = quera.fetch_course_detail(session, course_id)
                items = reports.course_assignments(detail)
            except Exception as error:
                self.root.after(
                    0, self.on_assignments, course_id, [], str(error)
                )
            else:
                self.root.after(
                    0, self.on_assignments, course_id, items, None
                )

        threading.Thread(target=worker, daemon=True).start()

    def on_assignments(
        self,
        course_id: int,
        items: list[dict],
        error: str | None,
    ) -> None:
        if course_id != self.assignments_course_id:
            return

        self._clear_assignments()
        self.assignments_course_id = course_id
        self.assignments_state = "error" if error else "ready"

        if error:
            tk.Label(
                self.assignments_inner,
                text=f"Could not load assignments: {error}",
            ).pack(anchor="w")
            self.status_var.set(f"Could not load assignments: {error}")
            return

        if not items:
            tk.Label(
                self.assignments_inner,
                text="No assignments with deadlines found.",
            ).pack(anchor="w")
            self.status_var.set("No assignments with deadlines found.")
            return

        for item in items:
            var = tk.BooleanVar(value=True)
            refresh_var = tk.BooleanVar(value=False)
            self.assignment_vars.append((item["id"], var))
            self.refresh_vars.append((item["id"], refresh_var))
            row = tk.Frame(self.assignments_inner)
            row.pack(fill="x", anchor="w")
            tk.Checkbutton(
                row,
                text=item["name"],
                variable=var,
                anchor="w",
            ).pack(side="left")
            tk.Checkbutton(
                row,
                text="Refresh",
                variable=refresh_var,
            ).pack(side="right")

        self.assignments_canvas.yview_moveto(0)
        self.status_var.set("Ready. Select assignments to include.")

    def browse(self) -> None:
        folder = filedialog.askdirectory(initialdir=self.folder_var.get() or None)
        if folder:
            self.folder_var.set(folder)

    def make_report(self) -> None:
        label = self.course_var.get().strip()
        course_id = self.course_ids.get(label)

        if course_id is None:
            messagebox.showerror(
                "No course selected",
                "Please pick a course from the list.",
            )
            return

        try:
            allowed_delay_hours = float(
                quera.normalize_persian_digits(self.allowed_delay_var.get().strip())
            )
        except ValueError:
            messagebox.showerror(
                "Invalid allowed delay",
                "Enter the total allowed delay in hours (for example 3 or 1.5).",
            )
            return

        if allowed_delay_hours < 0:
            messagebox.showerror(
                "Invalid allowed delay",
                "Allowed delay hours cannot be negative.",
            )
            return

        if self.assignments_course_id != course_id or self.assignments_state == "loading":
            messagebox.showerror(
                "Assignments not ready",
                "Wait for the course assignments to load, then try again.",
            )
            return

        if self.assignments_state == "error":
            messagebox.showerror(
                "Assignments not loaded",
                "Could not load the assignments for this course.",
            )
            return

        if not self.assignment_vars:
            messagebox.showerror(
                "No assignments found",
                "No assignments with deadlines found in this course.",
            )
            return

        selected_assignment_ids = [
            assignment_id
            for assignment_id, var in self.assignment_vars
            if var.get()
        ]
        if not selected_assignment_ids:
            messagebox.showerror(
                "No assignments selected",
                "Select at least one assignment to include in the report.",
            )
            return

        refresh_assignment_ids = [
            assignment_id
            for assignment_id, var in self.refresh_vars
            if var.get() and assignment_id in selected_assignment_ids
        ]

        folder = self.folder_var.get().strip() or quera.OUTPUT_DIR
        output_name = self.name_var.get().strip()

        self.button.config(state="disabled")
        self.status_var.set("Fetching course submissions...")

        def progress(message: str) -> None:
            self.root.after(0, self.status_var.set, message)

        def worker() -> None:
            try:
                result = reports.generate_course_report(
                    course_id,
                    folder,
                    output_name,
                    allowed_delay_hours,
                    assignment_ids=selected_assignment_ids,
                    refresh_ids=refresh_assignment_ids,
                    progress=progress,
                )
            except Exception as error:
                self.root.after(0, self.on_done, None, str(error))
            else:
                self.root.after(0, self.on_done, result, None)

        threading.Thread(target=worker, daemon=True).start()

    def on_done(self, result: dict | None, error: str | None) -> None:
        self.button.config(state="normal")

        if error:
            if "authentication" in error.lower() or "login" in error.lower():
                self.status_var.set(
                    f"{error} Click 'Set Cookie' to log in again."
                )
                messagebox.showerror(
                    "Session expired",
                    f"{error}\n\nClick 'Set Cookie' to log in again.",
                )
            else:
                self.status_var.set("Failed")
                messagebox.showerror("Error", error)
            return

        cached_note = (
            f" ({result['cached_assignments']} cached)"
            if result.get("cached_assignments")
            else ""
        )
        self.status_var.set(
            f"Done: {result['students']} students, "
            f"{result['late']} late, {result['on_time']} on time "
            f"across {result['assignments']} assignments{cached_note}"
        )

        notes = []
        if result.get("skipped_assignments"):
            notes.append(
                f"Assignments without deadline skipped: "
                f"{result['skipped_assignments']}"
            )
        if not result.get("role_info_found"):
            notes.append(
                "Role info not found in course roster; included all submitters."
            )
        for warning in result.get("warnings") or []:
            notes.append(warning)
        for failure in result.get("failures") or []:
            notes.append(f"Failed {failure['assignment']}: {failure['error']}")

        notes_text = ("\n\n" + "\n".join(notes)) if notes else ""

        messagebox.showinfo(
            "Report ready",
            f"Students: {result['students']} "
            f"(late: {result['late']}, on time: {result['on_time']})\n"
            f"Assignments: {result['assignments']}{cached_note}, "
            f"submissions: {result['total_submissions']}\n\n"
            f"Summary: {result['summary_path']}"
            f"{notes_text}",
        )


def _set_icon(root: tk.Tk) -> None:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "quera-delay-tracker.app"
            )
        except Exception:
            pass

    icon = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "assets",
        "icon.ico",
    )
    if os.path.exists(icon):
        try:
            root.iconbitmap(default=icon)
        except tk.TclError:
            pass


def run() -> None:
    root = tk.Tk()
    _set_icon(root)
    App(root)
    root.mainloop()


if __name__ == "__main__":
    run()
