import configparser
import ctypes
import os
import queue
import struct
import threading
import time
import tkinter as tk
import winreg
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

try:
    from pydiabas import PyDIABAS
    from pydiabas.ediabas import api32, statics
    from pydiabas.ediabas.ediabas import EDIABAS
    from pydiabas.ediabas.exceptions import JobFailedError

    def _fixed_result_binary(self, name: str | bytes, set: int = 1) -> bytes:
        name = EDIABAS._process_text_argument(name)
        buf_size = max(statics.API_MAX_BINARY, statics.API_MAX_TEXT, 2048)
        result = ctypes.create_string_buffer(buf_size)
        result_len = ctypes.c_ushort()
        job_status = api32.apiResultBinary(
            self._handle,
            ctypes.byref(result),
            ctypes.byref(result_len),
            name,
            ctypes.c_int(set),
        )
        if not job_status:
            raise JobFailedError()
        return result.raw[: result_len.value]

    def _fixed_result_binary_ext(
        self, name: str | bytes, set: int = 1, max_length: int = statics.API_MAX_BINARY
    ) -> bytes:
        name = EDIABAS._process_text_argument(name)
        max_length = min(max_length, statics.API_MAX_BINARY)
        result = ctypes.create_string_buffer(max_length)
        result_len = ctypes.c_ushort()
        job_status = api32.apiResultBinaryExt(
            self._handle,
            ctypes.byref(result),
            ctypes.byref(result_len),
            ctypes.c_ushort(max_length),
            name,
            ctypes.c_int(set),
        )
        if not job_status:
            raise JobFailedError()
        return result.raw[: result_len.value]

    # Naprawa błędu ucinania bajtów 0x00 w pydiabas
    EDIABAS.resultBinary = _fixed_result_binary
    EDIABAS.resultBinaryExt = _fixed_result_binary_ext
    PYDIABAS_IMPORT_ERROR = None
except Exception as exc:
    PyDIABAS = None
    PYDIABAS_IMPORT_ERROR = str(exc)


ECU_NAME = "GS19D"
CHUNK_SIZE = 64
SKIP_RANGE = (0x008000, 0x00E000)
RETRY_DELAY_SEC = 1.0


def is_python_32bit() -> bool:
    return struct.calcsize("P") * 8 == 32


def normalize_com(name: str | None) -> str | None:
    if not name:
        return None
    s = name.strip().upper()
    if s.startswith("COM") and s[3:].isdigit():
        return f"COM{int(s[3:])}"
    return s


def read_obd_ini_port() -> tuple[str | None, str | None]:
    candidates = []
    ediabas_env = os.environ.get("EDIABAS_PATH")
    if ediabas_env:
        candidates.append(Path(ediabas_env) / "Bin" / "obd.ini")
    candidates.extend([
        Path(r"C:\EDIABAS\Bin\obd.ini"),
        Path(r"C:\Windows\obd.ini"),
    ])

    for path in candidates:
        if path.is_file():
            cfg = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
            try:
                cfg.read(path, encoding="latin-1")
                for section in cfg.sections():
                    if section.upper() == "OBD":
                        for k, v in cfg.items(section):
                            if k.lower() == "port":
                                return normalize_com(v), str(path)
            except Exception:
                pass
            return None, str(path)
    return None, None


def scan_connected_cables() -> dict:
    active_ports: dict[str, str] = {}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
            i = 0
            while True:
                try:
                    dev_name, com_port, _ = winreg.EnumValue(key, i)
                    norm = normalize_com(str(com_port))
                    if norm:
                        active_ports[norm] = str(dev_name)
                    i += 1
                except OSError:
                    break
    except OSError:
        pass

    ftdi_details: dict[str, dict] = {}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Enum\FTDIBUS") as ftdi_key:
            i = 0
            while True:
                try:
                    dev_id = winreg.EnumKey(ftdi_key, i)
                    i += 1
                except OSError:
                    break
                try:
                    with winreg.OpenKey(ftdi_key, dev_id) as dev_key:
                        j = 0
                        while True:
                            try:
                                inst_id = winreg.EnumKey(dev_key, j)
                                j += 1
                            except OSError:
                                break
                            try:
                                with winreg.OpenKey(dev_key, inst_id) as inst_key:
                                    friendly = None
                                    try:
                                        friendly, _ = winreg.QueryValueEx(inst_key, "FriendlyName")
                                    except OSError:
                                        pass
                                    with winreg.OpenKey(inst_key, "Device Parameters") as param_key:
                                        port_name, _ = winreg.QueryValueEx(param_key, "PortName")
                                        port_upper = normalize_com(str(port_name))
                                        if not port_upper:
                                            continue
                                        latency = None
                                        try:
                                            latency, _ = winreg.QueryValueEx(param_key, "LatencyTimer")
                                        except OSError:
                                            pass
                                        ftdi_details[port_upper] = {
                                            "friendly_name": friendly or f"FTDI ({port_upper})",
                                            "latency": latency,
                                        }
                            except OSError:
                                continue
                except OSError:
                    continue
    except OSError:
        pass

    cables = []
    other_ports = []
    for port, dev_name in sorted(active_ports.items()):
        is_ftdi = ("VCP" in dev_name.upper()) or (port in ftdi_details)
        info = {
            "port": port,
            "device": dev_name,
            "is_ftdi": is_ftdi,
            "friendly_name": ftdi_details.get(port, {}).get("friendly_name", dev_name),
            "latency": ftdi_details.get(port, {}).get("latency"),
        }
        if is_ftdi:
            cables.append(info)
        else:
            other_ports.append(info)

    obd_port, obd_path = read_obd_ini_port()
    return {
        "ftdi_cables": cables,
        "other_ports": other_ports,
        "obd_port": obd_port,
        "obd_path": obd_path,
    }


def read_mem_chunk(ediabas: PyDIABAS, addr: int, size: int) -> bytes:
    params = f"LAR;0x{addr:06X};{size}"
    res = ediabas.job(ecu=ECU_NAME, job="speicher_lesen", parameters=params)
    job_status = res.get("JOB_STATUS")
    if job_status != "OKAY":
        raise RuntimeError(f"JOB_STATUS={job_status!r}")
    raw = res.get("DATEN")
    if not isinstance(raw, (bytes, bytearray)):
        raise RuntimeError(f"Brak lub zły typ DATEN: {type(raw)}")
    if len(raw) != size:
        raise RuntimeError(f"Otrzymano {len(raw)} bajtów zamiast {size}")
    return bytes(raw)


class GKE215DumperApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("GKE215 / GS19D Reader (Tylko odczyt)")
        self.root.geometry("760x630")
        self.root.minsize(680, 540)

        self.msg_queue: queue.Queue = queue.Queue()
        self.worker_thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.is_busy = False
        self.custom_file_chosen = False

        self.mode_var = tk.StringVar(value="cal")
        self.skip_var = tk.BooleanVar(value=True)
        self.output_var = tk.StringVar(value="")
        self.cable_status_var = tk.StringVar(value="Sprawdzanie kabla...")
        self.cable_detail_var = tk.StringVar(value="")
        self.ecu_info_var = tk.StringVar(value="ZUSB / VIN: nie sprawdzono")
        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_text_var = tk.StringVar(value="Gotowy do pracy")

        self._build_ui()
        self._on_mode_change()
        self._check_environment()
        self.refresh_cable_status()
        self._schedule_cable_poll()
        self.root.after(100, self._process_queue)

    def _build_ui(self) -> None:
        pad = {"padx": 10, "pady": 6}

        cable_frame = ttk.LabelFrame(self.root, text="1. Wykrywanie kabla i diagnostyka połączenia")
        cable_frame.pack(fill="x", **pad)

        top_row = ttk.Frame(cable_frame)
        top_row.pack(fill="x", padx=8, pady=(6, 2))

        self.status_dot = tk.Label(top_row, text="●", font=("Segoe UI", 14), fg="gray")
        self.status_dot.pack(side="left", padx=(0, 6))

        ttk.Label(top_row, textvariable=self.cable_status_var, font=("Segoe UI", 10, "bold")).pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(top_row, text="Odśwież porty", command=self.refresh_cable_status).pack(side="right")

        ttk.Label(cable_frame, textvariable=self.cable_detail_var, foreground="#444444").pack(
            anchor="w", padx=28, pady=(0, 4)
        )

        ecu_row = ttk.Frame(cable_frame)
        ecu_row.pack(fill="x", padx=8, pady=(2, 8))

        self.test_btn = ttk.Button(
            ecu_row,
            text="Testuj połączenie i odczyt 64B",
            command=self.start_test_job,
        )
        self.test_btn.pack(side="left")

        ttk.Label(ecu_row, textvariable=self.ecu_info_var, font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=12
        )

        mode_frame = ttk.LabelFrame(self.root, text="2. Zakres pamięci do odczytu")
        mode_frame.pack(fill="x", **pad)

        ttk.Radiobutton(
            mode_frame,
            text="Tylko mapy / kalibracje (0x050000 – 0x07FFFF | 192 KB | ok. 3–4 min)",
            variable=self.mode_var,
            value="cal",
            command=self._on_mode_change,
        ).pack(anchor="w", padx=10, pady=(6, 2))

        ttk.Radiobutton(
            mode_frame,
            text="Pełny obszar 1 MB (0x000000 – 0x0FFFFF | 1 MB | ok. 15–25 min)",
            variable=self.mode_var,
            value="full",
            command=self._on_mode_change,
        ).pack(anchor="w", padx=10, pady=2)

        self.skip_chk = ttk.Checkbutton(
            mode_frame,
            text="Pomiń zablokowany sektor 0x008000–0x00DFFF i wypełnij 0xFF (zalecane dla GKE215)",
            variable=self.skip_var,
        )
        self.skip_chk.pack(anchor="w", padx=26, pady=(2, 8))

        file_frame = ttk.LabelFrame(self.root, text="3. Zapis pliku i sterowanie")
        file_frame.pack(fill="x", **pad)

        file_row = ttk.Frame(file_frame)
        file_row.pack(fill="x", padx=8, pady=(8, 4))

        ttk.Entry(file_row, textvariable=self.output_var).pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.browse_btn = ttk.Button(file_row, text="Zmień plik...", command=self.choose_output_file)
        self.browse_btn.pack(side="right")

        btn_row = ttk.Frame(file_frame)
        btn_row.pack(fill="x", padx=8, pady=(4, 8))

        self.start_btn = ttk.Button(btn_row, text="▶ Rozpocznij odczyt", command=self.start_dump)
        self.start_btn.pack(side="left", padx=(0, 8))

        self.stop_btn = ttk.Button(btn_row, text="■ Zatrzymaj", command=self.stop_dump, state="disabled")
        self.stop_btn.pack(side="left")

        prog_frame = ttk.LabelFrame(self.root, text="4. Postęp i dziennik")
        prog_frame.pack(fill="both", expand=True, **pad)

        self.progressbar = ttk.Progressbar(prog_frame, variable=self.progress_var, maximum=100.0)
        self.progressbar.pack(fill="x", padx=8, pady=(8, 2))

        ttk.Label(prog_frame, textvariable=self.progress_text_var).pack(anchor="w", padx=8, pady=(0, 6))

        self.log_box = scrolledtext.ScrolledText(prog_frame, height=13, state="disabled", font=("Consolas", 9))
        self.log_box.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    def _log(self, text: str) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _check_environment(self) -> None:
        if not is_python_32bit():
            self._log("[BŁĄD] Wykryto Pythona 64-bitowego! EDIABAS (api32.dll) wymaga Pythona 32-bitowego (x86).")
        if PyDIABAS is None:
            self._log(f"[BŁĄD] Brak biblioteki PyDIABAS ({PYDIABAS_IMPORT_ERROR}). Zainstaluj: pip install pydiabas")

    def _validate_ediabas_ready(self) -> bool:
        if not is_python_32bit():
            messagebox.showerror(
                "Błędna wersja Pythona",
                "Używasz Pythona 64-bitowego.\n\nEDIABAS (api32.dll) działa wyłącznie z Pythonem 32-bitowym (x86).",
            )
            return False
        if PyDIABAS is None:
            messagebox.showerror(
                "Brak PyDIABAS",
                f"Nie można załadować biblioteki pydiabas.\n\nSzczegóły: {PYDIABAS_IMPORT_ERROR}",
            )
            return False
        return True

    def _on_mode_change(self) -> None:
        is_full = self.mode_var.get() == "full"
        self.skip_chk.configure(state="normal" if is_full else "disabled")
        if not self.custom_file_chosen:
            name = "GKE215_dump_1MB.bin" if is_full else "GKE215_kalibracja_0x50000_0x7FFFF.bin"
            self.output_var.set(str(Path(name).resolve()))

    def choose_output_file(self) -> None:
        chosen = filedialog.asksaveasfilename(
            title="Wybierz plik wynikowy .bin",
            defaultextension=".bin",
            filetypes=[("Pliki binarne", "*.bin"), ("Wszystkie pliki", "*.*")],
            initialfile=Path(self.output_var.get()).name,
        )
        if chosen:
            self.custom_file_chosen = True
            self.output_var.set(chosen)

    def refresh_cable_status(self) -> None:
        info = scan_connected_cables()
        ftdi = info["ftdi_cables"]
        others = info["other_ports"]
        obd_port = info["obd_port"]
        obd_text = f"obd.ini: {obd_port}" if obd_port else "obd.ini: nie znaleziono"

        if ftdi:
            cable = ftdi[0]
            port = cable["port"]
            latency = cable["latency"]
            lat_text = f"{latency} ms" if latency is not None else "nieznany"

            warnings = []
            if latency is not None and latency != 1:
                warnings.append(f"LatencyTimer = {latency} ms (zalecane 1 ms!)")
            if obd_port and obd_port != port:
                warnings.append(f"w obd.ini ustawiono {obd_port}, a kabel jest na {port}")

            if warnings:
                self.status_dot.configure(fg="#d97706")
                self.cable_status_var.set(f"Kabel K+DCAN wykryty na {port} (wymaga uwagi)")
                self.cable_detail_var.set(
                    f"{cable['friendly_name']} | Latency: {lat_text} | {obd_text} | Uwaga: {'; '.join(warnings)}"
                )
            else:
                self.status_dot.configure(fg="#16a34a")
                self.cable_status_var.set(f"Kabel K+DCAN podłączony i gotowy: {port}")
                self.cable_detail_var.set(f"{cable['friendly_name']} | Latency: {lat_text} | {obd_text}")
        elif others:
            ports_str = ", ".join(p["port"] for p in others)
            self.status_dot.configure(fg="#d97706")
            self.cable_status_var.set(f"Brak kabla FTDI (wykryto inne porty: {ports_str})")
            self.cable_detail_var.set(f"Jeśli używasz innego kabla niż FTDI, sprawdź {obd_text}")
        else:
            self.status_dot.configure(fg="#dc2626")
            self.cable_status_var.set("Nie wykryto podłączonego kabla K+DCAN (USB)")
            self.cable_detail_var.set(f"Podłącz kabel USB do laptopa | {obd_text}")

    def _schedule_cable_poll(self) -> None:
        if not self.is_busy:
            self.refresh_cable_status()
        self.root.after(1500, self._schedule_cable_poll)

    def _set_busy(self, busy: bool) -> None:
        self.is_busy = busy
        self.start_btn.configure(state="disabled" if busy else "normal")
        self.test_btn.configure(state="disabled" if busy else "normal")
        self.browse_btn.configure(state="disabled" if busy else "normal")
        self.stop_btn.configure(state="normal" if busy else "disabled")

    def start_test_job(self) -> None:
        if self.is_busy or not self._validate_ediabas_ready():
            return
        self._set_busy(True)
        self.ecu_info_var.set("Testowanie...")
        self._log("=== TEST POŁĄCZENIA I ODCZYTU 64B ===")
        self.worker_thread = threading.Thread(target=self._run_test_worker, daemon=True)
        self.worker_thread.start()

    def _run_test_worker(self) -> None:
        try:
            with PyDIABAS() as ed:
                aif = ed.job(ecu=ECU_NAME, job="aif_lesen")
                zusb = aif.get("AIF_ZB_NR")
                vin = aif.get("AIF_FG_NR")
                datum = aif.get("AIF_DATUM")
                self.msg_queue.put(("test_aif_ok", (zusb, vin, datum)))

                b_cal = read_mem_chunk(ed, 0x050000, CHUNK_SIZE)
                self.msg_queue.put(("log", f"[OK] 0x050000 (64B): {b_cal[:16].hex(' ')} ..."))

                b_boot = read_mem_chunk(ed, 0x000000, CHUNK_SIZE)
                self.msg_queue.put(("log", f"[OK] 0x000000 (64B): {b_boot[:16].hex(' ')} ..."))

                self.msg_queue.put(("test_ok", (len(b_cal), len(b_boot))))
        except Exception as exc:
            self.msg_queue.put(("test_err", str(exc)))

    def start_dump(self) -> None:
        if self.is_busy or not self._validate_ediabas_ready():
            return

        out_path = Path(self.output_var.get().strip())
        if not out_path.name:
            messagebox.showwarning("Brak nazwy pliku", "Podaj poprawną ścieżkę pliku wynikowego .bin.")
            return

        if self.mode_var.get() == "cal":
            start_addr, end_addr = 0x050000, 0x080000
            skip_ranges = []
        else:
            start_addr, end_addr = 0x000000, 0x100000
            skip_ranges = [SKIP_RANGE] if self.skip_var.get() else []

        self.stop_event.clear()
        self.progress_var.set(0.0)
        self._set_busy(True)
        self._log(f"--- START: 0x{start_addr:06X} -> 0x{end_addr - 1:06X} | Plik: {out_path} ---")

        self.worker_thread = threading.Thread(
            target=self._run_dump_worker,
            args=(start_addr, end_addr, skip_ranges, out_path),
            daemon=True,
        )
        self.worker_thread.start()

    def stop_dump(self) -> None:
        if self.is_busy:
            self.stop_event.set()
            self._log("Zatrzymywanie po bieżącym bloku...")

    def _run_dump_worker(
        self,
        start_addr: int,
        end_addr: int,
        skip_ranges: list[tuple[int, int]],
        out_path: Path,
    ) -> None:
        total_bytes = end_addr - start_addr
        read_ok = 0
        skipped = 0
        failed = []
        t_start = time.time()

        try:
            with PyDIABAS() as ed:
                try:
                    aif = ed.job(ecu=ECU_NAME, job="aif_lesen")
                    self.msg_queue.put(("test_aif_ok", (aif.get("AIF_ZB_NR"), aif.get("AIF_FG_NR"), aif.get("AIF_DATUM"))))
                except Exception as exc:
                    self.msg_queue.put(("log", f"[UWAGA] Pominięto odczyt ZUSB ({exc})"))

                out_path.parent.mkdir(parents=True, exist_ok=True)
                with out_path.open("wb") as f:
                    for addr in range(start_addr, end_addr, CHUNK_SIZE):
                        if self.stop_event.is_set():
                            break

                        size = min(CHUNK_SIZE, end_addr - addr)
                        if any(s <= addr < e for s, e in skip_ranges):
                            f.write(b"\xFF" * size)
                            skipped += size
                            continue

                        chunk_data = None
                        for attempt in range(2):
                            try:
                                chunk_data = read_mem_chunk(ed, addr, size)
                                break
                            except Exception as err:
                                if attempt == 0 and not self.stop_event.is_set():
                                    time.sleep(RETRY_DELAY_SEC)
                                    try:
                                        ed.reset()
                                    except Exception:
                                        pass
                                else:
                                    failed.append((addr, addr + size - 1, str(err)))
                                    self.msg_queue.put((
                                        "log",
                                        f"[BŁĄD] 0x{addr:06X}..0x{addr + size - 1:06X} -> 0xFF ({err})",
                                    ))
                                    time.sleep(RETRY_DELAY_SEC)
                                    try:
                                        ed.reset()
                                    except Exception:
                                        pass

                        if chunk_data is not None:
                            f.write(chunk_data)
                            read_ok += size
                        else:
                            f.write(b"\xFF" * size)

                        done = (addr + size) - start_addr
                        if done % 2048 == 0 or (addr + size) == end_addr:
                            f.flush()
                            pct = (done / total_bytes) * 100.0
                            elapsed = time.time() - t_start
                            eta = (elapsed / done) * (total_bytes - done) if done > 0 else 0.0
                            self.msg_queue.put(("progress", (pct, addr + size - 1, elapsed, eta)))

            self.msg_queue.put((
                "dump_done",
                (self.stop_event.is_set(), str(out_path), read_ok, skipped, failed),
            ))
        except Exception as exc:
            self.msg_queue.put(("dump_fatal", str(exc)))

    def _process_queue(self) -> None:
        try:
            while True:
                kind, payload = self.msg_queue.get_nowait()
                if kind == "log":
                    self._log(payload)
                elif kind == "test_aif_ok":
                    zusb, vin, datum = payload
                    self.ecu_info_var.set(f"Połączono | ZUSB: {zusb} | VIN: {vin}")
                    self._log(f"[OK] ZUSB: {zusb} | VIN: {vin} | Data: {datum}")
                elif kind == "test_ok":
                    self._set_busy(False)
                    len_cal, len_boot = payload
                    self._log(f"[SUKCES] Odczytano pełne {len_cal}B pod 0x050000 oraz {len_boot}B pod 0x000000!")
                    messagebox.showinfo(
                        "Test OK",
                        f"Połączenie i odczyt pełnych 64 bajtów (w tym 0x00) działa!\n\n"
                        f"0x050000: {len_cal} B\n0x000000: {len_boot} B\n\nMożesz rozpocząć zrzut.",
                    )
                elif kind == "test_err":
                    self.ecu_info_var.set("Brak odpowiedzi ze skrzyni")
                    self._log(f"[BŁĄD TESTU] {payload}")
                    self._set_busy(False)
                    messagebox.showerror("Błąd połączenia", f"Nie udało się połączyć z {ECU_NAME}:\n{payload}")
                elif kind == "progress":
                    pct, last_addr, elapsed, eta = payload
                    self.progress_var.set(pct)
                    self.progress_text_var.set(
                        f"Postęp: {pct:5.1f}% | Adres: 0x{last_addr:06X} | "
                        f"Czas: {int(elapsed)}s | Pozostało: ~{int(eta)}s"
                    )
                elif kind == "dump_done":
                    stopped, path_str, read_ok, skipped, failed = payload
                    self._set_busy(False)
                    status = "ZATRZYMANO PRZEZ UŻYTKOWNIKA" if stopped else "ZAKOŃCZONO"
                    self.progress_text_var.set(f"{status} | Odczytano: {read_ok} B | Błędów: {len(failed)}")
                    self._log(
                        f"=== {status} ===\n"
                        f"Plik: {path_str}\n"
                        f"Odczytano OK: {read_ok} B | Pominięto: {skipped} B | Błędne bloki: {len(failed)}"
                    )
                    if not stopped:
                        messagebox.showinfo(
                            "Gotowe",
                            f"Zrzut zakończony!\n\nPlik: {path_str}\nOdczytano OK: {read_ok} bajtów\nBłędne bloki: {len(failed)}",
                        )
                elif kind == "dump_fatal":
                    self._set_busy(False)
                    self.progress_text_var.set("Błąd podczas odczytu")
                    self._log(f"[BŁĄD] {payload}")
                    messagebox.showerror("Błąd", payload)
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self._process_queue)


def main() -> None:
    root = tk.Tk()
    GKE215DumperApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()