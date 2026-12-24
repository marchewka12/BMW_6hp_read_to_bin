# BMW GKE215 / GS19D Flash Reader

**[English](#english)** | **[Polski](#polski)**

---
<p align="center">
  <img src="6hp_img.png" alt="BMW GKE215 / GS19D Flash Reader GUI" width="650">
</p>
## English

A simple, **read-only** Windows GUI tool for dumping flash memory from **BMW ZF 6HP 2nd-generation (TU)** automatic transmission control units (**GS19D / GKE215**) over OBD using a **K+DCAN** cable and **EDIABAS**.

> **Disclaimer:** This tool performs read-only diagnostic memory reads (`speicher_lesen`). It cannot flash, erase, or modify TCU software. Use at your own risk—always keep vehicle battery voltage stable during reads.

### Key Features
* **Strictly Read-Only:** Uses only `aif_lesen` (identification) and `speicher_lesen` (memory read) jobs—no write, erase, or coding commands.
* **Live K+DCAN Cable Detection:** Automatically polls Windows registry (`SERIALCOMM` & `FTDIBUS`) to detect connected FTDI USB cables, checks `LatencyTimer` (warns if not set to `1 ms`), and compares the active COM port against `obd.ini`.
* **Quick Connection Test:** Reads `VIN`, `ZUSB` (`ZB-Nr`), flash date, and verifies 64-byte reads before starting a full dump.
* **Two Dump Modes:**
  * **Calibration / Maps only (`0x050000 – 0x07FFFF`):** 192 KB (~3–4 min), ideal for quick inspection of shift/TCC/pressure maps.
  * **Full 1 MB Dump (`0x000000 – 0x0FFFFF`):** 1,048,576 bytes (~15–25 min), preserves 1:1 memory offsets for TunerPro/WinOLS XDFs.
* **Protected Sector Handling:** Optionally skips `0x008000 – 0x00DFFF` (padding with `0xFF`), preventing TCU resets/shift-lock clicks (`IFH-0009`) encountered on some `GKE215` firmware versions. Automatically retries and pads any unreadable blocks with `0xFF` so the dump completes cleanly.
* **Built-in `pydiabas` Binary Fix:** Runtime-patches `EDIABAS.resultBinary` / `resultBinaryExt` to return `result.raw[:result_len.value]` instead of `result.value`, fixing a `pydiabas` bug that truncates binary `DATEN` buffers at the first `0x00` byte.

### Compatibility
* **Works with:** BMW vehicles using **ZF 6HP 2nd Gen (TU)** ECUs handled by **`GS19D.prg`** (`GKE215` / `GKE214` — `6HP19TU`, `6HP21`, `6HP26TU`, `6HP28`, `6HP32TU`).  
  *(Note: The 192 KB calibration shortcut `0x050000–0x07FFFF` targets `GKE215`; on `6HP26TU/28/32TU` use the full 1 MB mode. Units already flashed with xHP typically block OBD memory reading.)*
* **Not supported out-of-the-box:**
  * ZF 6HP 1st Gen (`GKE191/195/211` – uses `GS19.prg` / `GS19B.prg` / `GS19C.prg`, K-Line)
  * GM 6-speed (`GA6L45R` / `GS1912.prg`) and older ZF 5HP (`GS20` / `GS860x`)
  * ZF 8HP (F/G series) and DCT/DKG

### Requirements
* **OS:** Windows (with **BMW Standard Tools / EDIABAS** installed and configured for `STD:OBD`).
* **Python:** **32-bit (x86) Python 3.10+** *(mandatory—EDIABAS `api32.dll` is 32-bit and will fail with `WinError 193` on 64-bit Python)*.
* **Dependency:** `pydiabas`
* **Cable:** K+DCAN USB cable (FTDI `FT232RL` chipset recommended, pins 7 & 8 **disconnected** for D-CAN, `LatencyTimer` set to **`1 ms`** in Device Manager).

### Installation & Usage
1. Install `pydiabas` using your **32-bit** Python:
   ```cmd
   pip install pydiabas
   ```
2. Run the GUI:
   ```cmd
   python gke215_gui.py
   ```
3. Plug in the K+DCAN cable—the status dot should turn green and confirm matching `obd.ini` port and `1 ms` latency.
4. Connect to the car's OBD port, turn **ignition ON** (engine OFF, gear selector in **`P`**), and turn off headlights, HVAC blower, and radio (or connect a battery charger for 1 MB reads).
5. Click **`Testuj połączenie i odczyt 64B`** (`Test connection & 64B read`) to verify communication, then choose a dump mode and click **`▶ Rozpocznij odczyt`** (`Start dump`).

---

## Polski

Proste narzędzie okienkowe (GUI) działające **wyłącznie w trybie odczytu (read-only)**, służące do zgrywania zawartości pamięci Flash ze sterowników skrzyń biegów **BMW ZF 6HP 2. generacji (TU)** (**`GS19D` / `GKE215`**) przez złącze OBD, kabel **K+DCAN** oraz pakiet **EDIABAS**.

> **Uwaga:** Program służy wyłącznie do bezpiecznego odczytu pamięci (`speicher_lesen`). Nie potrafi wgrywać, kasować ani modyfikować oprogramowania skrzyni biegów. Używasz na własną odpowiedzialność — podczas dłuższego odczytu zawsze zadbaj o stabilne napięcie akumulatora.

### Główne funkcje
* **100% Read-Only:** Wykorzystuje wyłącznie funkcje odczytowe `aif_lesen` oraz `speicher_lesen` — brak jakichkolwiek komend zapisu, kasowania czy kodowania.
* **Wykrywanie kabla na żywo:** Automatycznie sprawdza rejestr Windows (`SERIALCOMM` i `FTDIBUS`), wykrywa podpięte kable FTDI K+DCAN, weryfikuje ustawienie **`LatencyTimer`** (ostrzega, jeśli jest inne niż `1 ms`) oraz porównuje aktywny port COM z plikiem **`obd.ini`**.
* **Szybki test połączenia:** Odczytuje `VIN`, numer **`ZUSB`** (`ZB-Nr`), datę programowania oraz testuje pobranie 64 bajtów przed właściwym zrzutem.
* **Dwa tryby zrzutu:**
  * **Tylko kalibracje / mapy (`0x050000 – 0x07FFFF`):** 192 KB (~3–4 min) — szybki odczyt obszaru map dla `GKE215`.
  * **Pełny zrzut 1 MB (`0x000000 – 0x0FFFFF`):** 1 048 576 bajtów (~15–25 min) — zachowuje pełne adresowanie 1:1 pod definicje XDF (TunerPro / WinOLS).
* **Obsługa chronionych sektorów:** Opcja pominięcia zakresu `0x008000 – 0x00DFFF` (wypełnienie `0xFF`), co zapobiega resetom sterownika i klikaniu blokady lewarka (`IFH-0009`) w części wersji softu `GKE215`. W razie błędu na innym adresie skrypt ponawia próbę, wypełnia blok `0xFF` i kontynuuje odczyt.
* **Wbudowana poprawka błędu `pydiabas`:** W locie naprawia funkcje `EDIABAS.resultBinary` i `resultBinaryExt`, zwracając `result.raw[:result_len.value]` zamiast `result.value` — eliminuje to błąd biblioteki `pydiabas` polegający na ucinaniu binarnej odpowiedzi `DATEN` na pierwszym bajcie `0x00`.

### Kompatybilność
* **Działa z:** BMW ze skrzyniami **ZF 6HP 2. generacji (TU)** obsługiwanymi przez plik **`GS19D.prg`** (`GKE215` / `GKE214` — `6HP19TU`, `6HP21`, `6HP26TU`, `6HP28`, `6HP32TU`).  
  *(Uwaga: szybki zakres `0x050000–0x07FFFF` jest dobrany pod `GKE215`; przy `6HP26TU/28/32TU` zaleca się pełny tryb 1 MB. Skrzynie z wgranym wcześniej oprogramowaniem xHP zazwyczaj blokują odczyt pamięci przez OBD.)*
* **Nie obsługuje bez przeróbek:**
  * ZF 6HP 1. generacji (`GKE191/195/211` – pliki `GS19.prg` / `GS19B.prg` / `GS19C.prg`, K-Line)
  * Skrzyń GM (`GA6L45R` / `GS1912.prg`) oraz starszych ZF 5HP (`GS20` / `GS860x`)
  * ZF 8HP (seria F/G) oraz skrzyń DKG / DCT

### Wymagania
* **System:** Windows z zainstalowanym pakietem **BMW Standard Tools / EDIABAS** (skonfigurowanym pod `STD:OBD`).
* **Python:** **32-bitowy (x86) Python 3.10+** *(obowiązkowo — biblioteka `api32.dll` jest 32-bitowa i nie zadziała pod Pythonem 64-bitowym)*.
* **Biblioteka:** `pydiabas`
* **Kabel:** Interfejs K+DCAN USB (zalecany chip FTDI `FT232RL`, rozłączone piny 7 i 8 dla D-CAN, czas opóźnienia `LatencyTimer` ustawiony na **`1 ms`** w Menedżerze urządzeń).

### Instalacja i uruchomienie
1. Zainstaluj `pydiabas` w **32-bitowym** Pythonie:
   ```cmd
   pip install pydiabas
   ```
2. Uruchom program:
   ```cmd
   python gke215_gui.py
   ```
3. Podłącz kabel K+DCAN — kropka statusu zmieni kolor na zielony i potwierdzi zgodność portu z `obd.ini` oraz `LatencyTimer = 1 ms`.
4. Podepnij kabel do auta, włącz **pełny zapłon** (silnik zgaszony, dźwignia na **`P`**), wyłącz światła, nawiew i radio (a przy zrzucie 1 MB najlepiej podłącz prostownik).
5. Kliknij **`Testuj połączenie i odczyt 64B`**, a po pozytywnym teście wybierz zakres i uruchom **`▶ Rozpocznij odczyt`**.
