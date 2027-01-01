"""
EMT Track - Madrid bus timetables & live ETAs (desktop app)

Requires:  pip install requests
Setup:     1) Register for a free API key at
              https://datos.madrid.es/dataset/900031-0-emt-autobus-api
           2) Save this file next to a config.json containing:
              {"email": "your@email.com", "password": "your-api-password"}
Run:       python emt_track.py
"""

import json, os, queue, threading, tkinter as tk
from datetime import datetime
from tkinter import ttk, messagebox

import requests

BASE = "https://openapi.emtmadrid.es/v2"
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
REFRESH_MS = 30_000  # live arrivals auto-refresh interval


class EMTClient:
    """Minimal client for the EMT Madrid Open Data API (Block 3)."""

    def __init__(self, email, password):
        self.email, self.password = email, password
        self.token = None

    def _login(self):
        r = requests.post(
            f"{BASE}/mobilitylabs/user/login/",
            json={"email": self.email, "password": self.password},
            timeout=15,
        )
        d = r.json()
        data = d.get("data")
        if r.status_code != 200 or not data:
            raise RuntimeError(f"Login failed ({r.status_code}): {d.get('message', d)}")
        data = data[0] if isinstance(data, list) else data
        self.token = data["accessToken"]

    def get(self, path, **params):
        params.setdefault("cultureInfo", "ES")
        for _ in range(2):  # one retry after re-login on 401/403
            if not self.token:
                self._login()
            r = requests.get(BASE + path, params=params,
                             headers={"accessToken": self.token}, timeout=15)
            if r.status_code in (401, 403):
                self.token = None
                continue
            try:
                d = r.json()
            except ValueError:
                r.raise_for_status()
            if str(d.get("code")) not in ("0", "00", "81"):
                raise RuntimeError(d.get("description", "API error"))
            return d.get("data") or []
        raise RuntimeError("Request failed after re-login")

    def stop_detail(self, stop):
        data = self.get(f"/transport/busemtmad/stops/{stop}/detail/")
        if not data:
            raise RuntimeError(f"Stop {stop} not found")
        return data[0]

    def arrivals(self, stop, line=""):
        data = self.get(f"/transport/busemtmad/stops/{stop}/arrives/{line}/")
        return data[0].get("Arrive") if data else []

    def timetable(self, stop, line):
        data = self.get(f"/transport/busemtmad/stops/{stop}/times/{line}/")
        return data[0].get("timeTable") if data else []


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("EMT Track - Madrid Buses")
        self.geometry("740x540")
        if not os.path.exists(CONFIG_FILE):
            messagebox.showerror(
                "Missing credentials",
                f"Create {CONFIG_FILE} with:\n"
                '{{"email": "...", "password": "..."}}\n\n'
                "Register at datos.madrid.es (EMT Open Data API).")
            raise SystemExit(1)
        cfg = json.load(open(CONFIG_FILE))
        self.client = EMTClient(cfg["email"], cfg["password"])
        self.q = queue.Queue()
        self.stop_id = tk.StringVar()
        self.stop_name = tk.StringVar(value="Enter a stop number (e.g. 172) and press Search")
        self.auto = tk.BooleanVar(value=True)
        self.line_var = tk.StringVar()
        self._build()
        self._poll()
        self.after(REFRESH_MS, self._tick)

    # ---------- UI ----------
    def _build(self):
        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Stop #").pack(side="left")
        e = ttk.Entry(top, textvariable=self.stop_id, width=10)
        e.pack(side="left", padx=4)
        e.bind("<Return>", lambda _e: self.search())
        ttk.Button(top, text="Search", command=self.search).pack(side="left")
        ttk.Checkbutton(top, text="Auto-refresh 30s",
                        variable=self.auto).pack(side="left", padx=12)

        ttk.Label(self, textvariable=self.stop_name,
                  font=("", 11, "bold"), padding=(8, 0)).pack(anchor="w")

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=8, pady=4)

        f1 = ttk.Frame(self.nb)
        self.nb.add(f1, text=" Live arrivals ")
        cols = ("line", "dest", "eta", "dist")
        self.tree = ttk.Treeview(f1, columns=cols, show="headings", height=14)
        for c, t, w in zip(cols, ("Line", "Destination", "ETA", "Distance (m)"),
                           (70, 280, 110, 110)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True)

        f2 = ttk.Frame(self.nb)
        self.nb.add(f2, text=" Timetable ")
        bar = ttk.Frame(f2, padding=4)
        bar.pack(fill="x")
        ttk.Label(bar, text="Line:").pack(side="left")
        self.line_cb = ttk.Combobox(bar, textvariable=self.line_var,
                                    state="readonly", width=12)
        self.line_cb.pack(side="left", padx=4)
        ttk.Button(bar, text="Load timetable",
                   command=self.load_timetable).pack(side="left")
        self.tt = tk.Text(f2, wrap="none", font=("Consolas", 10))
        self.tt.pack(fill="both", expand=True)

        self.status = ttk.Label(self, text="Ready", anchor="w", padding=(8, 4))
        self.status.pack(fill="x")

    # ---------- background work ----------
    def _run(self, fn, on_ok):
        def work():
            try:
                self.q.put((on_ok, fn(), None))
            except Exception as ex:
                self.q.put((None, None, str(ex)))
        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                cb, res, err = self.q.get_nowait()
                if err:
                    self.status.config(text=f"Error: {err}")
                elif cb:
                    cb(res)
        except queue.Empty:
            pass
        self.after(200, self._poll)

    # ---------- actions ----------
    def search(self):
        sid = self.stop_id.get().strip()
        if not sid:
            return
        self.status.config(text="Loading stop…")
        self._run(lambda: self.client.stop_detail(sid), self._show_stop)

    def _show_stop(self, d):
        name = d.get("stopName") or d.get("name") or str(d)
        self.stop_name.set(f"{d.get('stopId', self.stop_id.get())} — {name}")
        lines = sorted({str(l.get("line")) for l in d.get("lines", []) if l.get("line")})
        self.line_cb["values"] = lines
        if lines:
            self.line_var.set(lines[0])
        self.tt.delete("1.0", "end")
        self._load_arrivals()

    def _load_arrivals(self):
        sid = self.stop_id.get().strip()
        if not sid:
            return
        self.status.config(text="Fetching live arrivals…")
        self._run(lambda: self.client.arrivals(sid), self._show_arrivals)

    def _show_arrivals(self, rows):
        self.tree.delete(*self.tree.get_children())
        for a in sorted(rows, key=lambda x: x.get("busTimeLeft", 999999999)):
            eta, eta_s = a.get("busTimeLeft"), "> 20 min"
            if eta is not None and eta < 999999:
                eta_s = f"{eta // 60} min {eta % 60:02d} s"
            dist = a.get("busDistance")
            self.tree.insert("", "end", values=(
                a.get("lineId", ""), a.get("destination", ""),
                eta_s, dist if dist is not None else ""))
        self.status.config(text=f"Updated {datetime.now():%H:%M:%S}")

    def load_timetable(self):
        sid, line = self.stop_id.get().strip(), self.line_var.get()
        if not (sid and line):
            return
        self.status.config(text="Fetching timetable…")
        self._run(lambda: self.client.timetable(sid, line), self._show_timetable)

    def _show_timetable(self, tables):
        self.tt.delete("1.0", "end")
        if not tables:
            self.tt.insert("end", "No scheduled times found for this stop/line.")
            return
        for t in tables:
            dest = t.get("directionName") or t.get("destination") or t.get("direction", "")
            self.tt.insert("end", f"Direction {t.get('direction', '')} — {dest}\n")
            times = []
            for st in t.get("StopTime", []):
                v = st.get("timeOfArrival") or st.get("time")
                if v:
                    times.append(str(v)[:5])
            line_txt = "  " + ", ".join(times[:12])
            if len(times) > 12:
                line_txt += ", …"
            self.tt.insert("end", line_txt + "\n\n")

    def _tick(self):
        if self.auto.get() and self.stop_id.get().strip() \
                and self.nb.index("current") == "0":
            self._load_arrivals()
        self.after(REFRESH_MS, self._tick)


if __name__ == "__main__":
    App().mainloop()
