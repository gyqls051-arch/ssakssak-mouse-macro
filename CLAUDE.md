# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

PySide6 desktop app — `app.py` (behaviour, window) + `ui_kit.py` (colours, fonts, icons, shared widgets; knows nothing about clicking) — a mouse-click macro with three modes (countdown delay, scheduled timestamp for timed tasks/registration, repeat-interval clicker). Korean UI. **Windows + macOS** — OS-specific code is gated on the `IS_WINDOWS` / `IS_MACOS` module constants: sleep prevention (`SetThreadExecutionState` vs a `caffeinate -dims` child process), log dir (`%LOCALAPPDATA%\SsakSsakMacro` vs `~/Library/Logs/SsakSsakMacro`), and fallback fonts (`FALLBACK_SANS` in `ui_kit.py`: Malgun Gothic vs Apple SD Gothic Neo). Gate any new OS-specific code the same way.

Branding: this is a **싹싹김치 (SsakSsak Kimchi)** family app — keep app identifiers, paths, and titles under `SsakSsakMacro` / `com.ssakkimchi.macro`. The only external recommendation element is the restrained neutral "추천 도구" OFFCUT inline banner, strictly validated by `is_safe_offcut_url` (HTTPS `offcut.dev` / `www.offcut.dev` only, no ownership claims).

macOS caveats: pynput needs Accessibility + Input Monitoring permissions (the app logs a startup warning about this); F8–F10 need Fn or the "standard function keys" setting; rebuilding the .app can reset TCC permissions, so `build_mac.sh` ad-hoc codesigns. `.sh` files must stay LF — enforced by `.gitattributes`.

## Commands

```powershell
# Run from source (requires PySide6 + pynput installed)
python app.py

# Build the app folder → dist\SsakSsakMacro\ (Windows onedir, from SsakSsakMacro.spec); installer: ISCC.exe installer.iss
.\build.bat
```

```bash
# Build .app bundle → dist/SsakSsakMacro.app (macOS)
./build_mac.sh
```

Windows (`build.bat`, `release.yml`) builds from `SsakSsakMacro.spec`, which also drops unused Qt parts (Qt Virtual Keyboard is GPL-only and must never ship; `tools/check_bundle.py` checks the built exe). macOS (`build_mac.sh`) uses the PyInstaller command line. A new asset folder must be added to the spec and to `build_mac.sh`. The old browser-prototype files live in `legacy_unused/` and are never read by the app.

Tests live in `tests/` (`pytest`, headless via `QT_QPA_PLATFORM=offscreen`):

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:QT_QPA_PLATFORM = "offscreen"
pytest -o cache_dir=$env:TEMP/pytest_macro
```

Runtime dependencies (`requirements.txt`) are `PySide6` and `pynput` (pinned build/test deps in `requirements-build.txt`).

## Architecture

Behaviour lives in `app.py`, appearance in `ui_kit.py`. Key structural pieces:

- **`MacroWindow(QMainWindow)`** — the only window. Builds UI inline in `_build_ui()` (no separate .ui files / no Designer). Frameless on Windows with its own title bar (`HeaderBar`, `EdgeGrips`), native title bar on macOS. `hero` (big state text, remaining time/count, progress, and — while running — the ways to stop in `panic_bar`) and the hotkey warning are pinned above the scroll area; `action_footer` (start/stop) and `promo_footer` (OFFCUT banner) are pinned below it, so they stay visible regardless of scroll position. `panic_stop_btn` is the same object as `stop_btn`. `_refresh_hero()` turns status text into the big title and is display only; `_apply_responsive()` picks one or two columns and shrinks the picture first on low windows. `_fit_window_to_area()` shrinks the minimum size, size and position so the whole window fits the work area on small/high-DPI screens.
- **Click safety gate** — every mode clicks only through `_perform_click()`, which runs `_click_block_reason()` (stop/shutdown/killswitch, lateness, cursor readable, corner, target on a live monitor, cursor at the fixed point, not over our own window) immediately before pressing. **Never call `self.mouse.click/press` anywhere else.** The last check (late, stop, shutdown) and the press itself run together inside `_press_lock`; cursor moves go through `_move_cursor()` under the same lock. **Never do anything that can block inside `_press_lock`** (screen/window lookups, button release, waits). Pressed buttons are tracked in `_held_buttons`; they are released in `finally` outside `_press_lock`, retried in every worker's `finally`, on the next start and in `closeEvent`, and a new start is refused while any remain. Own-window detection uses `WindowFromPoint` on Windows and the window frame rect elsewhere (so on macOS a macro window hidden behind another app still blocks clicks in its area).
- **Stopping** — all stop paths go through `_request_stop()` (bump `_stop_seq`, set `macro_stop`, then pass through `_press_lock`), so no new press or cursor move begins after it returns. `closeEvent` sets `_shutting_down` first; after that every start, move and press is refused, and the whole shutdown is bounded by `SHUTDOWN_DEADLINE_S` even if a worker is stuck.
- **`SignalBridge(QObject)`** — the thread-safety contract. Worker threads and pynput threads NEVER touch Qt widgets directly; they emit signals on `self.bridge` (`log_signal`, `status_signal`, `countdown_tick`, `click_done_signal`, `hotkey_start_signal`, `hotkey_stop_signal`, etc.) connected to slots on the main GUI thread in `_connect_signals()`. **Any new worker-thread code must follow this pattern** — calling widget methods from a worker thread will crash.
- **Worker threads** — `_worker_countdown`, `_worker_scheduled`, `_worker_interval` each run on a `threading.Thread(daemon=True)`. They share a single `threading.Event` (`self.macro_stop`) for cancellation and receive a monotonic `run_id` so finished/sleep-release signals never race against exiting threads or stale runs. Only one worker runs at a time — `_on_start` stops and joins the previous thread (refusing a new start if join times out).
- **Global hotkeys & failsafes** — `pynput.keyboard.Listener` runs on its own daemon thread (`_start_hotkey_listener`) with `_handle_hotkey_press` and `_handle_hotkey_release`. **Never use `QTimer.singleShot` from the pynput thread** (it has no Qt event loop). F8 emits `coord_locked_signal`; F9 suppresses OS key auto-repeat until `on_release` (reset on window deactivation/restart) and emits `hotkey_start_signal(stop_seq)` (`Qt.QueuedConnection`); F10 immediately increments `_stop_seq`, sets `self.macro_stop.set()`, and emits `hotkey_stop_signal` (`Qt.QueuedConnection`) so stale queued starts cannot clear `macro_stop`. Workers use `macro_stop.wait(...)` for immediate cancellation and guard bridge emits against shutdown `RuntimeError`. Listener health checks `is_alive()`, Windows `SystemHook` handle (`_hook`), and macOS `IS_TRUSTED` after startup readiness, showing/clearing the sticky warning banner and updating panic bar guidance dynamically (note: silent OS hook eviction without thread exit, such as Windows `LowLevelHooksTimeout`, cannot be fully detected). Corner failsafe (`is_cursor_in_failsafe_corner`) uses `get_monitor_geometries()` (module-level Win32 `EnumDisplayMonitors`/`GetMonitorInfoW` ctypes definitions on Windows to avoid ctypes cache growth and match `pynput`/`GetCursorPos` across mixed DPI & negative monitors; `QScreen.geometry()` Quartz points on macOS). Fixed-coordinate interval mode also checks `is_cursor_moved_away` (`CURSOR_MOVE_FAILSAFE_PX = 25`) before moving the cursor back; at ultra-short 10ms intervals a brisk swipe (>25px between clicks) is required because very slow movement can still be snapped back on the next click.
- **Corner failsafe while a schedule waits** — in scheduled mode the corner stop is off until `SCHEDULE_CORNER_WINDOW_S` before the target and stays on from then through the click; both callers (`_worker_scheduled` and `_update_cursor_pos`) ask `_schedule_corner_armed()`. F10 and the stop button work the whole time. A schedule that ends without clicking must never end silently: the worker emits `schedule_missed_signal` from `finally` unless a stop was requested, the corner stop and the killswitch alert from their own slots, and `_alert_window()` (`QApplication.alert`, GUI thread only) flashes the taskbar without stealing focus.
- **Sleep prevention** — `prevent_sleep()` is called when a macro starts and `_release_sleep()` is called in every worker's `finally` block AND in `_on_stop` AND in `closeEvent`. The `_sleep_prevented` flag guards against double-release. If you add a new worker, replicate this pattern or scheduled macros may silently die when the OS sleeps.
- **Scheduled-time precision** — `_worker_scheduled` follows the wall clock with coarse waits until ~50ms before the target, pre-positions the cursor, then runs a tight busy-loop bounded by the steady clock. If the target was missed by more than `CLICK_LATE_TOLERANCE_S` (clock change, resume from sleep) it does not click and reports why. Countdown and interval use `_steady_now()`, never `time.time()`. Don't replace the busy-loop with `time.sleep` if you care about the sub-50ms precision the ticketing use case needs.
- **File logging** — `setup_logging()` writes a rotating `macro_log.txt` into the per-user app-data dir returned by `_log_dir()` (`%LOCALAPPDATA%\SsakSsakMacro` on Windows, `~/Library/Logs/SsakSsakMacro` on macOS), falling back next to `sys.argv[0]`. The on-screen log box is separate (`_append_log`).

## Conventions

- UI strings are Korean; log levels use bracketed English-ish tags (`[LOCK]`, `[HOTKEY]`, `[ERROR]`, `[완료]`). Keep both when adding messages.
- Status badge colors are driven by **ordered** substring matching on the status text inside `_update_status` (`"IDLE"` → idle, `"중단"` → stopped, `"완료"` → done, `"클릭"` → clicking, `"대기"` → armed). Order matters — the idle string `"대기 중 (IDLE)"` also contains `"대기"`, so `"IDLE"` is checked first. If you change status strings, update that matcher. The same state drives `_refresh_hero()`.
- UI look: every colour lives in the `LIGHT` / `DARK` themes of `ui_kit.py` (white and warm grey base, teal only for the main button, selection, progress and focus). The theme follows the OS setting. Never write hex colours in `app.py`. No emoji, no gradients or shadows. Text is Pretendard from `fonts/PretendardVariable.ttf` via `load_app_fonts`; list a single family in QSS (fallback lists make Qt scan every font on the PC and use much more memory).
- `_update_cursor_pos` also runs the corner failsafe (for a waiting schedule only near the click), so never return early from it to save drawing. `_click_imminent()` only skips label updates right around a scheduled click.
- In `version_info.txt`, `FileDescription`, `InternalName` and `ProductName` are the Korean display name `싹싹매크로`. The optional Authenticode signing (`release.yml` `-Product`) compares `ProductName` exactly, so change both together.

## In-app update

Installed edition only, and only once `update_product.PUBLIC_KEY` is filled (left empty until the owner makes the key; then the banner just opens the release page). `publisher_update.py` and `update_controller.py` are the SAME files in 싹싹창분할/싹싹곡분석 — change them everywhere or nowhere; per-app values live only in `update_product.py`. `cryptography` must stay lazily imported (only when checking). The macro never starts or installs an update while `_is_macro_running()`; `app.py` wires it in `_update_busy_reason`, `_on_update_flow_state`, `_save_for_update`. `installer_common.iss` waits for the single-instance lock (`MyAppMutex` = `Local\` + `single_instance.INSTANCE_KEY`), preserves unknown files in the install folder (`keep-list.txt` is build-check only), writes `install-complete.txt`, then relaunches. Windows build is onedir (`SsakSsakMacro.spec`); run `tools/make_keep_list.py` after PyInstaller. Owner-only signing: `tools/publisher_sign.py` (docs/AUTOMATIC-UPDATES.md).
- Worker threads must marshal **all** widget access through `self.bridge` signals — including `countdown_ring` (use `reset_ring_signal`, never call `.reset()` from a worker).
