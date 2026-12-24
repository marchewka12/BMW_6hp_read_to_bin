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

STRINGS = {
    "pl": {
        "win_title": "GKE215 / GS19D Reader (Tylko odczyt)",
        "lang_btn": "🌐 English",
        "header_note": "Narzędzie Read-Only dla BMW ZF 6HP (GS19D)",
        "sec_cable": "1. Wykrywanie kabla i diagnostyka połączenia",
        "sec_mode": "2. Zakres pamięci do odczytu",
        "sec_file": "3. Zapis pliku i sterowanie",
        "sec_prog": "4. Postęp i dziennik",
        "btn_refresh": "Odśwież porty",
        "btn_test": "Testuj połączenie i odczyt 64B",
        "btn_browse": "Zmień plik...",
        "btn_start": "▶ Rozpocznij odczyt",
        "btn_stop": "■ Zatrzymaj",
        "mode_cal": "Tylko mapy / kalibracje (0x050000 – 0x07FFFF | 192 KB | ok. 3–4 min)",
        "mode_full": "Pełny obszar 1 MB (0x000000 – 0x0FFFFF | 1 MB | ok. 15–25 min)",
        "chk_skip": "Pomiń zablokowany sektor 0x008000–0x00DFFF i wypełnij 0xFF (zalecane dla GKE215)",
        "ecu_idle": "ZUSB / VIN: nie sprawdzono",
        "ecu_testing": "Testowanie...",
        "ecu_ok": "Połączono | ZUSB: {zusb} | VIN: {vin}",
        "ecu_err": "Brak odpowiedzi ze skrzyni",
        "prog_ready": "Gotowy do pracy",
        "prog_running": "Postęp: {pct:5.1f}% | Adres: 0x{addr:06X} | Czas: {elapsed}s | Pozostało: ~{eta}s",
        "prog_done": "{status} | Odczytano: {read_ok} B | Błędów: {failed}",
        "prog_fatal": "Błąd podczas odczytu",
        "status_stopped": "ZATRZYMANO PRZEZ UŻYTKOWNIKA",
        "status_finished": "ZAKOŃCZONO",
        "cable_checking": "Sprawdzanie kabla...",
        "obd_found": "obd.ini: {port}",
        "obd_not_found": "obd.ini: nie znaleziono",
        "lat_unknown": "nieznany",
        "warn_latency": "LatencyTimer = {lat} ms (zalecane 1 ms!)",
        "warn_port": "w obd.ini ustawiono {obd_port}, a kabel jest na {port}",
        "cable_warn_title": "Kabel K+DCAN wykryty na {port} (wymaga uwagi)",
        "cable_warn_detail": "{name} | Latency: {lat} | {obd} | Uwaga: {warnings}",
        "cable_ok_title": "Kabel K+DCAN podłączony i gotowy: {port}",
        "cable_ok_detail": "{name} | Latency: {lat} | {obd}",
        "cable_other_title": "Brak kabla FTDI (wykryto inne porty: {ports})",
        "cable_other_detail": "Jeśli używasz innego kabla niż FTDI, sprawdź {obd}",
        "cable_none_title": "Nie wykryto podłączonego kabla K+DCAN (USB)",
        "cable_none_detail": "Podłącz kabel USB do laptopa | {obd}",
        "err_py64_log": "[BŁĄD] Wykryto Pythona 64-bitowego! EDIABAS (api32.dll) wymaga Pythona 32-bitowego (x86).",
        "err_pydiabas_log": "[BŁĄD] Brak biblioteki PyDIABAS ({err}). Zainstaluj: pip install pydiabas",
        "err_py64_title": "Błędna wersja Pythona",
        "err_py64_msg": "Używasz Pythona 64-bitowego.\n\nEDIABAS (api32.dll) działa wyłącznie z Pythonem 32-bitowym (x86).",
        "err_pydiabas_title": "Brak PyDIABAS",
        "err_pydiabas_msg": "Nie można załadować biblioteki pydiabas.\nZainstaluj: pip install pydiabas\n\nSzczegóły: {err}",
        "err_no_filename_title": "Brak nazwy pliku",
        "err_no_filename_msg": "Podaj poprawną ścieżkę pliku wynikowego .bin.",
        "dialog_save_title": "Wybierz plik wynikowy .bin",
        "filetype_bin": "Pliki binarne",
        "filetype_all": "Wszystkie pliki",
        "log_test_start": "=== TEST POŁĄCZENIA I ODCZYTU 64B ===",
        "log_dump_start": "--- START: 0x{start:06X} -> 0x{end:06X} | Plik: {path} ---",
        "log_skip_zusb": "[UWAGA] Pominięto odczyt ZUSB ({err})",
        "log_stopping": "Zatrzymywanie po bieżącym bloku...",
        "log_block_err": "[BŁĄD] 0x{s:06X}..0x{e:06X} -> 0xFF ({err})",
        "log_test_ok": "[OK] ZUSB: {zusb} | VIN: {vin} | Data: {datum}",
        "log_test_64_ok": "[SUKCES] Odczytano pełne {len_cal}B pod 0x050000 oraz {len_boot}B pod 0x000000!",
        "log_test_err": "[BŁĄD TESTU] {err}",
        "log_fatal": "[BŁĄD] {err}",
        "log_summary": "=== {status} ===\nPlik: {path}\nOdczytano OK: {read_ok} B | Pominięto: {skipped} B | Błędne bloki: {failed}",
        "msg_test_ok_title": "Test OK",
        "msg_test_ok_body": "Połączenie i odczyt pełnych 64 bajtów (w tym 0x00) działa!\n\n0x050000: {len_cal} B\n0x000000: {len_boot} B\n\nMożesz rozpocząć zrzut.",
        "msg_test_err_title": "Błąd połączenia",
        "msg_test_err_body": "Nie udało się połączyć z {ecu}:\n{err}",
        "msg_done_title": "Gotowe",
        "msg_done_body": "Zrzut zakończony!\n\nPlik: {path}\nOdczytano OK: {read_ok} bajtów\nBłędne bloki: {failed}",
        "msg_err_title": "Błąd",
    },
    "en": {
        "win_title": "GKE215 / GS19D Reader (Read-Only)",
        "lang_btn": "🌐 Polski",
        "header_note": "Read-Only Flash Dumper for BMW ZF 6HP (GS19D)",
        "sec_cable": "1. Cable Detection & Connection Test",
        "sec_mode": "2. Memory Read Range",
        "sec_file": "3. Output File & Controls",
        "sec_prog": "4. Progress & Log",
        "btn_refresh": "Refresh ports",
        "btn_test": "Test connection & 64B read",
        "btn_browse": "Browse...",
        "btn_start": "▶ Start dump",
        "btn_stop": "■ Stop",
        "mode_cal": "Calibration / Maps only (0x050000 – 0x07FFFF | 192 KB | ~3–4 min)",
        "mode_full": "Full 1 MB dump (0x000000 – 0x0FFFFF | 1 MB | ~15–25 min)",
        "chk_skip": "Skip locked sector 0x008000–0x00DFFF & pad with 0xFF (recommended for GKE215)",
        "ecu_idle": "ZUSB / VIN: not checked",
        "ecu_testing": "Testing...",
        "ecu_ok": "Connected | ZUSB: {zusb} | VIN: {vin}",
        "ecu_err": "No response from TCU",
        "prog_ready": "Ready",
        "prog_running": "Progress: {pct:5.1f}% | Address: 0x{addr:06X} | Elapsed: {elapsed}s | ETA: ~{eta}s",
        "prog_done": "{status} | Read OK: {read_ok} B | Errors: {failed}",
        "prog_fatal": "Error during dump",
        "status_stopped": "STOPPED BY USER",
        "status_finished": "FINISHED",
        "cable_checking": "Checking cable...",
        "obd_found": "obd.ini: {port}",
        "obd_not_found": "obd.ini: not found",
        "lat_unknown": "unknown",
        "warn_latency": "LatencyTimer = {lat} ms (1 ms recommended!)",
        "warn_port": "obd.ini is set to {obd_port}, cable is on {port}",
        "cable_warn_title": "K+DCAN cable detected on {port} (check settings)",
        "cable_warn_detail": "{name} | Latency: {lat} | {obd} | Warning: {warnings}",
        "cable_ok_title": "K+DCAN cable connected & ready: {port}",
        "cable_ok_detail": "{name} | Latency: {lat} | {obd}",
        "cable_other_title": "No FTDI cable (other ports found: {ports})",
        "cable_other_detail": "If using a non-FTDI adapter, verify {obd}",
        "cable_none_title": "No K+DCAN (USB) cable detected",
        "cable_none_detail": "Plug USB cable into laptop | {obd}",
        "err_py64_log": "[ERROR] 64-bit Python detected! EDIABAS (api32.dll) requires 32-bit (x86) Python.",
        "err_pydiabas_log": "[ERROR] PyDIABAS library missing ({err}). Install via: pip install pydiabas",
        "err_py64_title": "Wrong Python Architecture",
        "err_py64_msg": "You are running 64-bit Python.\n\nEDIABAS (api32.dll) works with 32-bit (x86) Python only.",
        "err_pydiabas_title": "Missing PyDIABAS",
        "err_pydiabas_msg": "Cannot load pydiabas.\nInstall via: pip install pydiabas\n\nDetails: {err}",
        "err_no_filename_title": "Invalid filename",
        "err_no_filename_msg": "Please enter a valid .bin output file path.",
        "dialog_save_title": "Select output .bin file",
        "filetype_bin": "Binary files",
        "filetype_all": "All files",
        "log_test_start": "=== CONNECTION & 64B READ TEST ===",
        "log_dump_start": "--- START: 0x{start:06X} -> 0x{end:06X} | File: {path} ---",
        "log_skip_zusb": "[WARN] Skipped ZUSB read ({err})",
        "log_stopping": "Stopping after current chunk...",
        "log_block_err": "[ERROR] 0x{s:06X}..0x{e:06X} -> 0xFF ({err})",
        "log_test_ok": "[OK] ZUSB: {zusb} | VIN: {vin} | Date: {datum}",
        "log_test_64_ok": "[SUCCESS] Read full {len_cal}B at 0x050000 and {len_boot}B at 0x000000!",
        "log_test_err": "[TEST ERROR] {err}",
        "log_fatal": "[ERROR] {err}",
        "log_summary": "=== {status} ===\nFile: {path}\nRead OK: {read_ok} B | Skipped: {skipped} B | Failed blocks: {failed}",
        "msg_test_ok_title": "Test OK",
        "msg_test_ok_body": "Connection and full 64-byte read (including 0x00 bytes) succeeded!\n\n0x050000: {len_cal} B\n0x000000: {len_boot} B\n\nYou can start dumping now.",
        "msg_test_err_title": "Connection Error",
        "msg_test_err_body": "Failed to communicate with {ecu}:\n{err}",
        "msg_done_title": "Done",
        "msg_done_body": "Dump complete!\n\nFile: {path}\nRead OK: {read_ok} bytes\nFailed blocks: {failed}",
        "msg_err_title": "Error",
    },
}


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
        raise RuntimeError(f"Invalid DATEN type: {type(raw)}")
    if len(raw) != size:
        raise RuntimeError(f"Got {len(raw)} bytes instead of {size}")
    return bytes(raw)


class GKE215DumperApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.lang = "pl"
        self.root.geometry("770x650")
        self.root.minsize(690, 560)

        self.msg_queue: queue.Queue = queue.Queue()
        self.worker_thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.is_busy = False
        self.custom_file_chosen = False

        self.ecu_state: tuple = ("ecu_idle",)
        self.prog_state: tuple = ("prog_ready",)

        self.mode_var = tk.StringVar(value="cal")
        self.skip_var = tk.BooleanVar(value=True)
        self.output_var = tk.StringVar(value="")
        self.cable_status_var = tk.StringVar(value="")
        self.cable_detail_var = tk.StringVar(value="")
        self.ecu_info_var = tk.StringVar(value="")
        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_text_var = tk.StringVar(value="")

        self._build_ui()
        self._apply_language()
        self._on_mode_change()
        self._check_environment()
        self.refresh_cable_status()
        self._schedule_cable_poll()
        self.root.after(100, self._process_queue)

    def tr(self, key: str, **kwargs) -> str:
        text = STRINGS[self.lang][key]
        return text.format(**kwargs) if kwargs else text

    def _build_ui(self) -> None:
        pad = {"padx": 10, "pady": 6}

        # --- Górny pasek z przyciskiem języka ---
        header_bar = ttk.Frame(self.root)
        header_bar.pack(fill="x", padx=10, pady=(8, 0))

        self.header_label = ttk.Label(header_bar, font=("Segoe UI", 9), foreground="#555555")
        self.header_label.pack(side="left")

        self.lang_btn = ttk.Button(header_bar, command=self.toggle_language)
        self.lang_btn.pack(side="right")

        # --- Sekcja 1: Wykrywanie kabla ---
        self.cable_frame = ttk.LabelFrame(self.root)
        self.cable_frame.pack(fill="x", **pad)

        top_row = ttk.Frame(self.cable_frame)
        top_row.pack(fill="x", padx=8, pady=(6, 2))

        self.status_dot = tk.Label(top_row, text="●", font=("Segoe UI", 14), fg="gray")
        self.status_dot.pack(side="left", padx=(0, 6))

        ttk.Label(top_row, textvariable=self.cable_status_var, font=("Segoe UI", 10, "bold")).pack(
            side="left", fill="x", expand=True
        )
        self.refresh_btn = ttk.Button(top_row, command=self.refresh_cable_status)
        self.refresh_btn.pack(side="right")

        ttk.Label(self.cable_frame, textvariable=self.cable_detail_var, foreground="#444444").pack(
            anchor="w", padx=28, pady=(0, 4)
        )

        ecu_row = ttk.Frame(self.cable_frame)
        ecu_row.pack(fill="x", padx=8, pady=(2, 8))

        self.test_btn = ttk.Button(ecu_row, command=self.start_test_job)
        self.test_btn.pack(side="left")

        ttk.Label(ecu_row, textvariable=self.ecu_info_var, font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=12
        )

        # --- Sekcja 2: Zakres odczytu ---
        self.mode_frame = ttk.LabelFrame(self.root)
        self.mode_frame.pack(fill="x", **pad)

        self.rb_cal = ttk.Radiobutton(
            self.mode_frame,
            variable=self.mode_var,
            value="cal",
            command=self._on_mode_change,
        )
        self.rb_cal.pack(anchor="w", padx=10, pady=(6, 2))

        self.rb_full = ttk.Radiobutton(
            self.mode_frame,
            variable=self.mode_var,
            value="full",
            command=self._on_mode_change,
        )
        self.rb_full.pack(anchor="w", padx=10, pady=2)

        self.skip_chk = ttk.Checkbutton(self.mode_frame, variable=self.skip_var)
        self.skip_chk.pack(anchor="w", padx=26, pady=(2, 8))

        # --- Sekcja 3: Plik wynikowy i sterowanie ---
        self.file_frame = ttk.LabelFrame(self.root)
        self.file_frame.pack(fill="x", **pad)

        file_row = ttk.Frame(self.file_frame)
        file_row.pack(fill="x", padx=8, pady=(8, 4))

        ttk.Entry(file_row, textvariable=self.output_var).pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.browse_btn = ttk.Button(file_row, command=self.choose_output_file)
        self.browse_btn.pack(side="right")

        btn_row = ttk.Frame(self.file_frame)
        btn_row.pack(fill="x", padx=8, pady=(4, 8))

        self.start_btn = ttk.Button(btn_row, command=self.start_dump)
        self.start_btn.pack(side="left", padx=(0, 8))

        self.stop_btn = ttk.Button(btn_row, command=self.stop_dump, state="disabled")
        self.stop_btn.pack(side="left")

        # --- Sekcja 4: Postęp i log ---
        self.prog_frame = ttk.LabelFrame(self.root)
        self.prog_frame.pack(fill="both", expand=True, **pad)

        self.progressbar = ttk.Progressbar(self.prog_frame, variable=self.progress_var, maximum=100.0)
        self.progressbar.pack(fill="x", padx=8, pady=(8, 2))

        ttk.Label(self.prog_frame, textvariable=self.progress_text_var).pack(anchor="w", padx=8, pady=(0, 6))

        self.log_box = scrolledtext.ScrolledText(self.prog_frame, height=13, state="disabled", font=("Consolas", 9))
        self.log_box.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    def toggle_language(self) -> None:
        self.lang = "en" if self.lang == "pl" else "pl"
        self._apply_language()
        self.refresh_cable_status()

    def _apply_language(self) -> None:
        self.root.title(self.tr("win_title"))
        self.header_label.configure(text=self.tr("header_note"))
        self.lang_btn.configure(text=self.tr("lang_btn"))

        self.cable_frame.configure(text=self.tr("sec_cable"))
        self.mode_frame.configure(text=self.tr("sec_mode"))
        self.file_frame.configure(text=self.tr("sec_file"))
        self.prog_frame.configure(text=self.tr("sec_prog"))

        self.refresh_btn.configure(text=self.tr("btn_refresh"))
        self.test_btn.configure(text=self.tr("btn_test"))
        self.browse_btn.configure(text=self.tr("btn_browse"))
        self.start_btn.configure(text=self.tr("btn_start"))
        self.stop_btn.configure(text=self.tr("btn_stop"))

        self.rb_cal.configure(text=self.tr("mode_cal"))
        self.rb_full.configure(text=self.tr("mode_full"))
        self.skip_chk.configure(text=self.tr("chk_skip"))

        self._render_ecu_state()
        self._render_prog_state()

    def _render_ecu_state(self) -> None:
        kind = self.ecu_state[0]
        if kind == "ecu_ok":
            _, zusb, vin = self.ecu_state
            self.ecu_info_var.set(self.tr("ecu_ok", zusb=zusb, vin=vin))
        else:
            self.ecu_info_var.set(self.tr(kind))

    def _render_prog_state(self) -> None:
        kind = self.prog_state[0]
        if kind == "prog_running":
            _, pct, addr, elapsed, eta = self.prog_state
            self.progress_text_var.set(
                self.tr("prog_running", pct=pct, addr=addr, elapsed=int(elapsed), eta=int(eta))
            )
        elif kind == "prog_done":
            _, stopped, read_ok, failed_cnt = self.prog_state
            status = self.tr("status_stopped") if stopped else self.tr("status_finished")
            self.progress_text_var.set(self.tr("prog_done", status=status, read_ok=read_ok, failed=failed_cnt))
        else:
            self.progress_text_var.set(self.tr(kind))

    def _log(self, text: str) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _check_environment(self) -> None:
        if not is_python_32bit():
            self._log(self.tr("err_py64_log"))
        if PyDIABAS is None:
            self._log(self.tr("err_pydiabas_log", err=PYDIABAS_IMPORT_ERROR))

    def _validate_ediabas_ready(self) -> bool:
        if not is_python_32bit():
            messagebox.showerror(self.tr("err_py64_title"), self.tr("err_py64_msg"))
            return False
        if PyDIABAS is None:
            messagebox.showerror(
                self.tr("err_pydiabas_title"),
                self.tr("err_pydiabas_msg", err=PYDIABAS_IMPORT_ERROR),
            )
            return False
        return True

    def _on_mode_change(self) -> None:
        is_full = self.mode_var.get() == "full"
        self.skip_chk.configure(state="normal" if is_full else "disabled")
        if not self.custom_file_chosen:
            name = "GKE215_dump_1MB.bin" if is_full else "GKE215_cal_0x50000_0x7FFFF.bin"
            self.output_var.set(str(Path(name).resolve()))

    def choose_output_file(self) -> None:
        chosen = filedialog.asksaveasfilename(
            title=self.tr("dialog_save_title"),
            defaultextension=".bin",
            filetypes=[(self.tr("filetype_bin"), "*.bin"), (self.tr("filetype_all"), "*.*")],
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
        obd_text = self.tr("obd_found", port=obd_port) if obd_port else self.tr("obd_not_found")

        if ftdi:
            cable = ftdi[0]
            port = cable["port"]
            latency = cable["latency"]
            lat_text = f"{latency} ms" if latency is not None else self.tr("lat_unknown")

            warnings = []
            if latency is not None and latency != 1:
                warnings.append(self.tr("warn_latency", lat=latency))
            if obd_port and obd_port != port:
                warnings.append(self.tr("warn_port", obd_port=obd_port, port=port))

            if warnings:
                self.status_dot.configure(fg="#d97706")
                self.cable_status_var.set(self.tr("cable_warn_title", port=port))
                self.cable_detail_var.set(
                    self.tr(
                        "cable_warn_detail",
                        name=cable["friendly_name"],
                        lat=lat_text,
                        obd=obd_text,
                        warnings="; ".join(warnings),
                    )
                )
            else:
                self.status_dot.configure(fg="#16a34a")
                self.cable_status_var.set(self.tr("cable_ok_title", port=port))
                self.cable_detail_var.set(
                    self.tr("cable_ok_detail", name=cable["friendly_name"], lat=lat_text, obd=obd_text)
                )
        elif others:
            ports_str = ", ".join(p["port"] for p in others)
            self.status_dot.configure(fg="#d97706")
            self.cable_status_var.set(self.tr("cable_other_title", ports=ports_str))
            self.cable_detail_var.set(self.tr("cable_other_detail", obd=obd_text))
        else:
            self.status_dot.configure(fg="#dc2626")
            self.cable_status_var.set(self.tr("cable_none_title"))
            self.cable_detail_var.set(self.tr("cable_none_detail", obd=obd_text))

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
        self.ecu_state = ("ecu_testing",)
        self._render_ecu_state()
        self._log(self.tr("log_test_start"))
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
            messagebox.showwarning(self.tr("err_no_filename_title"), self.tr("err_no_filename_msg"))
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
        self._log(self.tr("log_dump_start", start=start_addr, end=end_addr - 1, path=out_path))

        self.worker_thread = threading.Thread(
            target=self._run_dump_worker,
            args=(start_addr, end_addr, skip_ranges, out_path),
            daemon=True,
        )
        self.worker_thread.start()

    def stop_dump(self) -> None:
        if self.is_busy:
            self.stop_event.set()
            self._log(self.tr("log_stopping"))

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
                    self.msg_queue.put(("log_tr", ("log_skip_zusb", {"err": str(exc)})))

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
                                        "log_tr",
                                        ("log_block_err", {"s": addr, "e": addr + size - 1, "err": str(err)}),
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
                elif kind == "log_tr":
                    tkey, targs = payload
                    self._log(self.tr(tkey, **targs))
                elif kind == "test_aif_ok":
                    zusb, vin, datum = payload
                    self.ecu_state = ("ecu_ok", zusb, vin)
                    self._render_ecu_state()
                    self._log(self.tr("log_test_ok", zusb=zusb, vin=vin, datum=datum))
                elif kind == "test_ok":
                    self._set_busy(False)
                    len_cal, len_boot = payload
                    self._log(self.tr("log_test_64_ok", len_cal=len_cal, len_boot=len_boot))
                    messagebox.showinfo(
                        self.tr("msg_test_ok_title"),
                        self.tr("msg_test_ok_body", len_cal=len_cal, len_boot=len_boot),
                    )
                elif kind == "test_err":
                    self.ecu_state = ("ecu_err",)
                    self._render_ecu_state()
                    self._log(self.tr("log_test_err", err=payload))
                    self._set_busy(False)
                    messagebox.showerror(
                        self.tr("msg_test_err_title"),
                        self.tr("msg_test_err_body", ecu=ECU_NAME, err=payload),
                    )
                elif kind == "progress":
                    pct, last_addr, elapsed, eta = payload
                    self.progress_var.set(pct)
                    self.prog_state = ("prog_running", pct, last_addr, elapsed, eta)
                    self._render_prog_state()
                elif kind == "dump_done":
                    stopped, path_str, read_ok, skipped, failed = payload
                    self._set_busy(False)
                    self.prog_state = ("prog_done", stopped, read_ok, len(failed))
                    self._render_prog_state()
                    status = self.tr("status_stopped") if stopped else self.tr("status_finished")
                    self._log(
                        self.tr(
                            "log_summary",
                            status=status,
                            path=path_str,
                            read_ok=read_ok,
                            skipped=skipped,
                            failed=len(failed),
                        )
                    )
                    if not stopped:
                        messagebox.showinfo(
                            self.tr("msg_done_title"),
                            self.tr("msg_done_body", path=path_str, read_ok=read_ok, failed=len(failed)),
                        )
                elif kind == "dump_fatal":
                    self._set_busy(False)
                    self.prog_state = ("prog_fatal",)
                    self._render_prog_state()
                    self._log(self.tr("log_fatal", err=payload))
                    messagebox.showerror(self.tr("msg_err_title"), payload)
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
