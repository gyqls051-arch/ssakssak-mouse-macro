# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Single-file PySide6 desktop app (`app.py`) — a mouse-click macro with three modes (countdown delay, scheduled timestamp for timed tasks/registration, repeat-interval clicker). Korean UI. **Windows + macOS** — OS-specific code is gated on the `IS_WINDOWS` / `IS_MACOS` module constants: sleep prevention (`SetThreadExecutionState` vs a `caffeinate -dims` child process), log dir (`%LOCALAPPDATA%\SsakSsakMacro` vs `~/Library/Logs/SsakSsakMacro`), and fallback fonts (`FALLBACK_SANS`/`MONO_FAMILY`: Malgun Gothic/Consolas vs Apple SD Gothic Neo/Menlo). Gate any new OS-specific code the same way.

Branding: this is a **싹싹김치 (SsakSsak Kimchi)** family app — keep app identifiers, paths, and titles under `SsakSsakMacro` / `com.ssakkimchi.macro`. The only external recommendation element is the restrained neutral "추천 도구" OFFCUT inline banner, strictly validated by `is_safe_offcut_url` (HTTPS `offcut.dev` / `www.offcut.dev` only, no ownership claims).

macOS caveats: pynput needs Accessibility + Input Monitoring permissions (the app logs a startup warning about this); F8–F10 need Fn or the "standard function keys" setting; rebuilding the .app can reset TCC permissions, so `build_mac.sh` ad-hoc codesigns. `.sh` files must stay LF — enforced by `.gitattributes`.

## Commands

```powershell
# Run from source (requires PySide6 + pynput installed)
python app.py

# Build standalone EXE → dist\SsakSsakMacro.exe (Windows)
.\build.bat
```

```bash
# Build .app bundle → dist/SsakSsakMacro.app (macOS)
./build_mac.sh
```

Both build scripts invoke PyInstaller with `--onefile --windowed` and bundle `fonts/` via `--add-data` (separator is `;` on Windows, `:` on macOS). `SsakSsakMacro.spec` exists but the build scripts regenerate the spec on every run (they don't invoke the existing .spec). The old browser-prototype files live in `legacy_unused/` and are never read by the app.

Tests live in `tests/` (`pytest`, headless via `QT_QPA_PLATFORM=offscreen`):

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:QT_QPA_PLATFORM = "offscreen"
pytest -o cache_dir=$env:TEMP/pytest_macro
```

Runtime dependencies (`requirements.txt`) are `PySide6` and `pynput` (pinned build/test deps in `requirements-build.txt`).

## Architecture

Everything lives in `app.py`. Key structural pieces:

- **`MacroWindow(QMainWindow)`** — the only window. Builds UI inline in `_build_ui()` (no separate .ui files / no Designer). Inline QSS light theme (SsakSsak design system) in `_setup_style()`. The panic stop bar and hotkey failure warning banner are pinned above the scroll area so they stay visible regardless of scroll position.
- **`SignalBridge(QObject)`** — the thread-safety contract. Worker threads and pynput threads NEVER touch Qt widgets directly; they emit signals on `self.bridge` (`log_signal`, `status_signal`, `countdown_tick`, `click_done_signal`, `hotkey_start_signal`, `hotkey_stop_signal`, etc.) connected to slots on the main GUI thread in `_connect_signals()`. **Any new worker-thread code must follow this pattern** — calling widget methods from a worker thread will crash.
- **Worker threads** — `_worker_countdown`, `_worker_scheduled`, `_worker_interval` each run on a `threading.Thread(daemon=True)`. They share a single `threading.Event` (`self.macro_stop`) for cancellation and receive a monotonic `run_id` so finished/sleep-release signals never race against exiting threads or stale runs. Only one worker runs at a time — `_on_start` stops and joins the previous thread (refusing a new start if join times out).
- **Global hotkeys & failsafes** — `pynput.keyboard.Listener` runs on its own daemon thread (`_start_hotkey_listener`) with `_handle_hotkey_press` and `_handle_hotkey_release`. **Never use `QTimer.singleShot` from the pynput thread** (it has no Qt event loop). F8 emits `coord_locked_signal`; F9 suppresses OS key auto-repeat until `on_release` (reset on window deactivation/restart) and emits `hotkey_start_signal(stop_seq)` (`Qt.QueuedConnection`); F10 immediately increments `_stop_seq`, sets `self.macro_stop.set()`, and emits `hotkey_stop_signal` (`Qt.QueuedConnection`) so stale queued starts cannot clear `macro_stop`. Workers use `macro_stop.wait(...)` for immediate cancellation and guard bridge emits against shutdown `RuntimeError`. Listener health checks `is_alive()`, Windows `SystemHook` handle (`_hook`), and macOS `IS_TRUSTED` after startup readiness, showing/clearing the sticky warning banner and updating panic bar guidance dynamically (note: silent OS hook eviction without thread exit, such as Windows `LowLevelHooksTimeout`, cannot be fully detected). Corner failsafe (`is_cursor_in_failsafe_corner`) uses `get_monitor_geometries()` (module-level Win32 `EnumDisplayMonitors`/`GetMonitorInfoW` ctypes definitions on Windows to avoid ctypes cache growth and match `pynput`/`GetCursorPos` across mixed DPI & negative monitors; `QScreen.geometry()` Quartz points on macOS). Fixed-coordinate interval mode also checks `is_cursor_moved_away` (`CURSOR_MOVE_FAILSAFE_PX = 25`) before moving the cursor back; at ultra-short 10ms intervals a brisk swipe (>25px between clicks) is required because very slow movement can still be snapped back on the next click.
- **Sleep prevention** — `prevent_sleep()` is called when a macro starts and `_release_sleep()` is called in every worker's `finally` block AND in `_on_stop` AND in `closeEvent`. The `_sleep_prevented` flag guards against double-release. If you add a new worker, replicate this pattern or scheduled macros may silently die when the OS sleeps.
- **Scheduled-time precision** — `_worker_scheduled` uses coarse `time.sleep` until ~50ms before the target, then a tight busy-loop. Don't replace the busy-loop with `time.sleep` if you care about the sub-50ms precision the ticketing use case needs.
- **File logging** — `setup_logging()` writes a rotating `macro_log.txt` into the per-user app-data dir returned by `_log_dir()` (`%LOCALAPPDATA%\SsakSsakMacro` on Windows, `~/Library/Logs/SsakSsakMacro` on macOS), falling back next to `sys.argv[0]`. The on-screen log box is separate (`_append_log`).

## Conventions

- UI strings are Korean; log levels use bracketed English-ish tags (`[LOCK]`, `[HOTKEY]`, `[ERROR]`, `[완료]`). Keep both when adding messages.
- Status badge colors are driven by **ordered** substring matching on the status text inside `_update_status` (`"IDLE"` → idle, `"중단"` → stopped, `"완료"` → done, `"클릭"` → clicking, `"대기"` → armed). Order matters — the idle string `"대기 중 (IDLE)"` also contains `"대기"`, so `"IDLE"` is checked first. If you change status strings, update that matcher. Badge colors map to SsakSsak tokens, not the old neon palette.
- UI follows the **SsakSsak design system** (see `fonts/` + the token constants at the top of `app.py`): light card-on-grey, flat (no shadows/gradients), Pretendard, kimchi orange `#E85D2C`. No emoji. Pretendard TTFs are loaded via `QFontDatabase` (`load_app_fonts`) and bundled into the EXE by `build.bat`'s `--add-data "fonts;fonts"`.
- Worker threads must marshal **all** widget access through `self.bridge` signals — including `countdown_ring` (use `reset_ring_signal`, never call `.reset()` from a worker).
