"""싹싹매크로 간판 기능을 실제 바탕 화면에서 확인한다.

시험 창이 '실제로 받은' 클릭의 개수·시각·좌표·버튼만 근거로 삼는다.
사용: python check_features.py <앱 실행 명령...>     (예: SsakSsakMacro.exe / python app.py)
      CHECK_ONLY=이름,이름 으로 일부만 돌릴 수 있다.
"""
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

import desk
from desk import F8, F9, F10

COMMAND = sys.argv[1:]
FROZEN = COMMAND[0].lower().endswith("ssakssakmacro.exe")
ROOT = Path(tempfile.mkdtemp(prefix="매크로 시험 "))
results: list[tuple[bool, str, str, str]] = []
feature = ""


def check(name: str, ok, detail: object = ""):
    results.append((bool(ok), feature, name, str(detail)))
    print(f"RESULT|{'PASS' if ok else 'FAIL'}|{feature}|{name}|{detail}", flush=True)


def note(name: str, detail: object):
    print(f"NOTE|{feature}|{name}|{detail}", flush=True)


class Bench:
    """앱 하나와 시험 창 하나. 나갈 때 반드시 클릭을 멈추고 앱을 끝낸다."""

    count = 0

    def __init__(self, deadline=60, **settings):
        Bench.count += 1
        self.folder = ROOT / f"설정 {Bench.count}"
        geometry = {"x": 10, "y": 10, "width": APP_W, "height": APP_H}
        self.settings = {"schema_version": 1, "window_geometry": geometry, "corner_failsafe": True, "stop_on_move": True,
                         **settings}
        self.deadline = deadline

    def __enter__(self):
        target.clear()
        desk.move(*POINT)
        self.app = desk.App(COMMAND, self.folder, self.settings, self.deadline)
        target.focus()
        time.sleep(0.2)
        return self

    def __exit__(self, *_):
        desk.tap(F10)
        time.sleep(0.2)
        self.app.kill()
        time.sleep(0.1)
        if desk.held_buttons():
            desk.release_all()
        target.clear()

    def screen(self):
        return screen.dump(self.app.main_window()["hwnd"])

    def click_on(self, name, kind=None):
        item = desk.pick(self.screen(), name, kind)
        desk.mouse_click(*desk.center(item))
        time.sleep(0.25)
        return item

    def quiet(self, label, seconds=1.5, paired=True):
        """멈춘 뒤에는 클릭이 하나도 더 오지 않고 눌린 버튼도 없어야 한다."""
        time.sleep(0.15)
        before = len(target.presses())
        time.sleep(seconds)
        extra = len(target.presses()) - before
        # paired=False: 시험이 그사이 커서를 앱 창으로 옮겨, 뗌이 다른 창에 갈 수 있다.
        balanced = not paired or len(target.presses()) == len(target.releases())
        check(label, extra == 0 and not desk.held_buttons() and balanced,
              f"멈춘 뒤 {seconds}초 동안 클릭 {extra}회, 눌린 버튼 {desk.held_buttons()}, "
              f"누름 {len(target.presses())} / 뗌 {len(target.releases())}")


def gaps(events):
    return [(b["t"] - a["t"]) * 1000 for a, b in zip(events, events[1:])]


def steady(events):
    """첫 클릭은 화면을 바꾸는 일과 겹쳐 20~30ms 늦을 수 있어, 간격은 두 번째 클릭부터 잰다."""
    return gaps(events[1:])


def describe(values):
    ordered = sorted(values)
    return (f"평균 {statistics.fmean(values):.2f}ms, 중앙 {statistics.median(values):.2f}, 최소 {ordered[0]:.2f}, "
            f"95% {ordered[int(len(ordered) * .95) - 1]:.2f}, 최대 {ordered[-1]:.2f}")


def repeat(**kw):
    return {"active_tab": 2, "interval_val": 100, "interval_unit": 0, "interval_infinite": True,
            "locked_coords": list(POINT), "use_locked": True, **kw}


def spots(events):
    return sorted({(e["x"], e["y"]) for e in events})


# ─── 기능 ───
def countdown():
    with Bench(active_tab=0, delay_s=2) as b:
        t0 = desk.tap(F9)
        got = target.wait_presses(1, 5)
        time.sleep(1)
        p = target.presses()
        after = (p[0]["t"] - t0) if got else 0
        check("2초 뒤 왼쪽 클릭 한 번", len(p) == 1 and p[0]["b"] == "left" and 1.98 <= after <= 2.2,
              f"클릭 {len(p)}회, F9에서 {after:.3f}초 뒤, 위치 {spots(p)} (커서 {POINT})")
        text = desk.text_of(b.screen())
        check("화면에 완료 표시와 로그", "카운트다운 클릭을 완료했어요" in text and "[딸깍]" in text,
              [line for line in text.splitlines() if "완료" in line][:3])
        b.quiet("한 번만 클릭하고 끝")
    with Bench(active_tab=0, delay_s=3) as b:
        desk.tap(F9)
        time.sleep(1)
        desk.tap(F10)
        time.sleep(3)
        check("기다리는 중 F10이면 클릭 없음", not target.presses(), f"클릭 {len(target.presses())}회")


def interval_count():
    for ms, count, slack in ((100, 30, 2.0), (50, 40, 1.5), (10, 200, 3.0)):
        with Bench(**repeat(interval_val=ms, interval_infinite=False, click_count=count)) as b:
            t0 = desk.tap(F9)
            target.wait_presses(count, ms * count / 1000 * 2 + 5)
            time.sleep(max(0.5, ms * 5 / 1000))
            p = target.presses()
            g = steady(p) or [0]
            check(f"{ms}ms × {count}회 개수", len(p) == count and len(target.releases()) == count,
                  f"누름 {len(p)}, 뗌 {len(target.releases())}")
            check(f"{ms}ms 간격", abs(statistics.fmean(g) - ms) <= slack,
                  f"{describe(g)}, 첫 클릭 F9에서 {(p[0]['t'] - t0) * 1000:.0f}ms 뒤" if p else "클릭 없음")
            check(f"{ms}ms 위치", spots(p) == [POINT], f"설정 {POINT}, 실제 {spots(p)[:4]}")
    with Bench(**repeat(interval_val=1, interval_unit=1, interval_infinite=False, click_count=4)) as b:
        desk.tap(F9)
        target.wait_presses(4, 8)
        time.sleep(1.3)
        p = target.presses()
        check("1초 단위 × 4회", len(p) == 4 and abs(statistics.fmean(steady(p)) - 1000) < 15, f"{len(p)}회, 둘째부터 {describe(steady(p))}, 첫 간격 {gaps(p)[0]:.0f}")
    with Bench(**repeat(interval_val=1, interval_infinite=False, click_count=100)) as b:
        desk.tap(F9)
        target.wait_presses(100, 6)
        p = target.presses()
        check("1ms로 정해도 10ms보다 빠르지 않음", len(p) == 100 and 9.8 <= statistics.fmean(gaps(p)) <= 13, describe(gaps(p)))


def start_stop():
    with Bench(**repeat()) as b:
        for round_no in (1, 2):
            target.clear()
            desk.tap(F9)
            target.wait_presses(8, 5)
            seen = len(target.presses())
            t = desk.tap(F10)
            time.sleep(0.3)
            late = [e for e in target.presses() if e["t"] > t + 0.02]
            check(f"{round_no}번째: F9 시작 → F10 정지", seen >= 8 and not late,
                  f"F10 전 {seen}회, F10 20ms 뒤에 온 클릭 {len(late)}회")
            b.quiet(f"{round_no}번째 정지 뒤 조용함")
        text = desk.text_of(b.screen())
        check("화면이 중단됨으로 바뀜", "중단" in text, [x for x in text.splitlines() if "중단" in x][:2])
    with Bench(**repeat(interval_val=10)) as b:
        desk.tap(F9)
        target.wait_presses(50, 5)
        t = desk.tap(F10)
        time.sleep(0.3)
        late = [round((e["t"] - t) * 1000, 1) for e in target.presses() if e["t"] > t]
        check("10ms 반복 중 F10", all(x < 20 for x in late), f"F10을 누른 뒤 온 클릭(ms) {late}")
        b.quiet("10ms 반복 정지 뒤 조용함")
    with Bench(**repeat(interval_val=50, interval_infinite=False, click_count=20)) as b:
        desk.key(F9)  # 누르고 있으면 키 반복이 들어온다
        for _ in range(15):
            time.sleep(0.03)
            desk.key(F9)
        target.wait_presses(20, 4)
        desk.key(F9, up=True)
        time.sleep(1.5)
        check("F9를 누르고 있어도 한 번만 시작", len(target.presses()) == 20, f"클릭 {len(target.presses())}회 (설정 20회)")
    with Bench(**repeat(interval_val=100, interval_infinite=False, click_count=20)) as b:
        desk.tap(F9)
        target.wait_presses(10, 4)
        desk.tap(F9)
        desk.move(POINT[0] + 5, POINT[1] + 5)
        desk.tap(F8)
        time.sleep(2.5)
        p = target.presses()
        check("실행 중 F9를 또 눌러도 정한 횟수만", len(p) == 20, f"클릭 {len(p)}회 (설정 20회)")
        saved = b.app.saved()["locked_coords"]
        check("실행 중 F8은 좌표를 바꾸지 않음", saved == list(POINT) and spots(p) == [POINT],
              f"저장된 좌표 {saved}, 누른 곳 {spots(p)}")


def buttons():
    with Bench(**repeat(interval_val=10)) as b:
        clicked = b.click_on("예약 · 시작")
        t = time.perf_counter()
        first = target.wait_presses(1, 6)
        p = target.presses()
        delay = p[0]["t"] - t if first else 0
        check("시작 단추: 3초 준비 뒤 반복", first and 2.4 < delay < 3.6, f"단추 {clicked['name']!r}, {delay:.2f}초 뒤 첫 클릭")
    with Bench(**repeat(interval_val=100, use_locked=False)) as b:
        desk.tap(F9)
        target.wait_presses(5, 4)
        b.click_on("비상 정지", "Button")
        b.quiet("비상 정지 단추로 멈춤", paired=False)
        check("단추를 누르러 간 사이 앱 창은 클릭하지 않음", "중단" in desk.text_of(b.screen()), spots(target.presses()))
    with Bench(active_tab=0, delay_s=1, use_locked=True, locked_coords=list(POINT)) as b:
        b.click_on("예약 · 시작")
        got = target.wait_presses(1, 4)
        check("시작 단추로 카운트다운", got and spots(target.presses()) == [POINT], spots(target.presses()))


def click_types():
    for index, name, button, per in ((0, "왼쪽", "left", 1), (1, "오른쪽", "right", 1), (2, "더블", "left", 2)):
        with Bench(**repeat(interval_val=700, interval_infinite=False, click_count=4, click_type=index)) as b:
            desk.tap(F9)
            target.wait_presses(4 * per, 6)
            time.sleep(1)
            p = target.presses()
            kinds = [e["k"] for e in p]
            want = ["down", "dbl"] * 4 if per == 2 else ["down"] * 4
            check(f"{name} 클릭 4번", {e["b"] for e in p} == {button} and kinds == want and len(target.releases()) == len(p),
                  f"{button}: {kinds}, 뗌 {len(target.releases())}")
            if per == 2:
                inner = [g for g in gaps(p)[::2]]
                check("더블 클릭 사이", inner and max(inner) < 200, describe(inner))


def positions():
    with Bench(**repeat(use_locked=False, locked_coords=None, interval_val=100)) as b:
        desk.tap(F9)
        seen = []
        for dx in (0, 60, 120):
            at = (POINT[0] + dx, POINT[1] + dx // 2)
            desk.move(*at)
            time.sleep(0.05)
            n = len(target.presses())
            time.sleep(0.45)
            seen.append((at, spots(target.presses()[n:])))
        desk.tap(F10)
        check("현재 커서 방식은 커서를 따라감", all(got == [at] for at, got in seen), seen)
    far = (POINT[0] + 200, POINT[1] + 150)
    with Bench(active_tab=0, delay_s=1, use_locked=True, locked_coords=list(far)) as b:
        desk.tap(F9)
        target.wait_presses(1, 4)
        check("고정 좌표 방식은 커서가 달라도 정한 곳", spots(target.presses()) == [far],
              f"커서 {POINT}, 설정 {far}, 실제 {spots(target.presses())}")
    with Bench(active_tab=0, delay_s=1) as b:
        spot = (POINT[0] + 77, POINT[1] + 33)
        desk.move(*spot)
        time.sleep(0.1)
        desk.tap(F8)
        time.sleep(0.6)
        saved = b.app.saved()
        text = desk.text_of(b.screen())
        check("F8로 좌표 고정", saved["locked_coords"] == list(spot) and saved["use_locked"],
              f"커서 {spot}, 저장 {saved['locked_coords']}, 스위치 {saved['use_locked']}")
        check("F8 좌표가 화면에 보임", str(spot[0]) in text and str(spot[1]) in text,
              [x for x in text.splitlines() if str(spot[0]) in x][:2])
        desk.move(*POINT)
        desk.tap(F9)
        target.wait_presses(1, 4)
        check("F8로 고정한 곳을 클릭", spots(target.presses()) == [spot], spots(target.presses()))
        check("다른 창이 앞에 있어도 단축키가 듦", desk.user32.GetForegroundWindow() != b.app.window["hwnd"], "앞 창: 시험 창")


def corner():
    corners = [(0, 0), (SCREEN[0] - 1, 0), (0, SCREEN[1] - 1), (SCREEN[0] - 1, SCREEN[1] - 1)]
    for at in corners:
        with Bench(**repeat(use_locked=False, locked_coords=None, interval_val=50)) as b:
            desk.tap(F9)
            target.wait_presses(5, 4)
            seen = len(target.presses())
            desk.move(*at)
            time.sleep(0.4)
            desk.move(*POINT)
            n = len(target.presses())
            b.quiet(f"모서리 {at}에서 멈춤", 0.8, paired=False)
            text = desk.text_of(b.screen())
            check(f"모서리 {at} 안내", seen >= 5 and "모서리" in text and len(target.presses()) == n,
                  [x for x in text.splitlines() if "모서리 비상 정지가" in x][:1])
    with Bench(**repeat(use_locked=False, locked_coords=None, interval_val=50, corner_failsafe=False)) as b:
        desk.tap(F9)
        target.wait_presses(5, 4)
        desk.move(*corners[0])
        time.sleep(0.4)
        desk.move(*POINT)
        n = len(target.presses())
        time.sleep(0.6)
        check("모서리 정지를 끄면 계속됨", len(target.presses()) > n + 5, f"돌아온 뒤 {len(target.presses()) - n}회")


def move_stop():
    for ms in (100, 10):
        with Bench(**repeat(interval_val=ms)) as b:
            desk.tap(F9)
            target.wait_presses(8, 4)
            # 사람처럼 여러 번에 나눠 민다
            for step in range(1, 9):
                x, y = desk.cursor()
                desk.move(x + 40, y + 25)
                time.sleep(0.008)
            time.sleep(0.3)
            text = desk.text_of(b.screen())
            check(f"고정 {ms}ms 반복 중 커서를 밀면 멈춤", "커서 이동 비상 정지" in text, f"커서 {desk.cursor()}, 클릭 {len(target.presses())}회")
            check(f"{ms}ms: 빗나간 곳은 누르지 않음", spots(target.presses()) == [POINT], spots(target.presses()))
            b.quiet(f"{ms}ms 커서 이동 정지 뒤 조용함", 1)
    with Bench(**repeat(interval_val=10)) as b:
        stray, stopped, rounds = [], 0, 100
        for _ in range(rounds):
            target.clear()
            desk.tap(F9, 0.01)
            target.wait_presses(5, 3)
            for _step in range(5):
                x, y = desk.cursor()
                desk.move(x + 40, y + 25)
                time.sleep(0.008)
            time.sleep(0.2)
            stray += [s for s in spots(target.presses()) if s != POINT]
            n = len(target.presses())
            time.sleep(0.06)
            stopped += len(target.presses()) == n
            desk.tap(F10, 0.01)
            desk.move(*POINT)
            time.sleep(0.05)
        # 마지막 확인과 누름 사이의 아주 짧은 틈은 없앨 수 없어 100번에 1번까지는 봐준다.
        check(f"커서를 {rounds}번 밀어도 빗나간 곳은 누르지 않음", len(stray) <= 1, f"빗나간 클릭 {len(stray)}회 / {rounds}번, {stray[:3]}")
        check(f"{rounds}번 모두 멈춤", stopped == rounds, f"{stopped}번")
    with Bench(**repeat(stop_on_move=False)) as b:
        desk.tap(F9)
        target.wait_presses(5, 4)
        desk.move(POINT[0] + 150, POINT[1] + 90)
        n = len(target.presses())
        time.sleep(1)
        check("커서 이동 정지를 끄면 계속 정한 곳", len(target.presses()) >= n + 6 and spots(target.presses()) == [POINT],
              f"{len(target.presses()) - n}회, {spots(target.presses())}")
        desk.tap(F10)
        b.quiet("그때도 F10으로 멈춤")


def sleep_requests() -> str:
    done = subprocess.run(["powercfg", "/requests"], capture_output=True, text=True, errors="replace")
    return done.stdout


def set_schedule(b, when: datetime):
    """시각 칸에 실제 키로 연월일시분초를 적는다."""
    def shown():
        return [i for i in b.screen() if re.match(r"\d{4}-\d\d-\d\d \d\d:", str(i.get("value", "")))]

    edits = shown()
    if not edits:
        raise LookupError([(i["type"], i["name"], i.get("value")) for i in b.screen()])
    left, top, right, bottom = edits[0]["rect"]
    desk.mouse_click(left + 30, (top + bottom) // 2)
    for index, part in enumerate(when.strftime("%Y %m %d %H %M %S").split()):
        # Home 으로 맨 앞에 간 뒤 Ctrl+방향키로 그 칸을 골라(선택해) 적는다.
        desk.tap(0x24)
        desk.key(0x11)
        for arrow in [0x27] * index or [0x27, 0x25]:
            desk.tap(arrow, 0.01)
        desk.key(0x11, up=True)
        desk.type_digits(part)
    time.sleep(0.2)
    now = shown()
    return now[0]["value"] if now else ""


def schedule():
    lateness = []
    for ms in (0, 250, 777):
        with Bench(active_tab=1, schedule_ms=ms, use_locked=True, locked_coords=list(POINT)) as b:
            when = (datetime.now() + timedelta(seconds=9)).replace(microsecond=0)
            shown = set_schedule(b, when)
            check(f"시각을 키보드로 적음 (.{ms:03})", shown == when.strftime("%Y-%m-%d %H:%M:%S"), f"적음 {when}, 화면 {shown}")
            target.focus()
            desk.move(POINT[0] + 100, POINT[1] + 100)
            desk.tap(F9)
            time.sleep(1)
            if ms == 0 and FROZEN:
                power = sleep_requests()
                check("기다리는 동안 절전 막기", "SsakSsakMacro.exe" in power, " ".join(power.split())[:200])
            early = len(target.presses())
            goal = when.timestamp() + ms / 1000
            target.wait_presses(1, goal - time.time() + 3)
            time.sleep(1)
            p = target.presses()
            late = (p[0]["wall"] - goal) * 1000 if p else None
            if late is not None:
                lateness.append(late)
            check(f"예약 .{ms:03}초에 한 번", len(p) == 1 and early == 0 and abs(late) <= 50 and spots(p) == [POINT],
                  f"클릭 {len(p)}회, 예정보다 {late:+.1f}ms" if p else "클릭 없음")
            if ms == 0 and FROZEN:
                check("끝나면 절전 막기 풀림", "SsakSsakMacro.exe" not in sleep_requests())
    note("예약 오차(ms)", [round(x, 1) for x in lateness])


def schedule_stop():
    def begin(b, seconds):
        when = (datetime.now() + timedelta(seconds=seconds)).replace(microsecond=0)
        set_schedule(b, when)
        target.focus()
        desk.move(*POINT)
        desk.tap(F9)
        time.sleep(0.7)
        return when.timestamp()

    with Bench(active_tab=1, use_locked=True, locked_coords=list(POINT)) as b:
        goal = begin(b, 15)
        check("모서리 시험 전제: 5초보다 많이 남음", goal - time.time() > 6.5, f"{goal - time.time():.1f}초")
        desk.move(0, 0)
        time.sleep(0.4)
        desk.move(*POINT)
        target.wait_presses(1, goal - time.time() + 1.5)
        check("예약 대기 중 모서리에 스쳐도 예약은 지켜짐", len(target.presses()) == 1, f"클릭 {len(target.presses())}회")
    with Bench(active_tab=1, use_locked=True, locked_coords=list(POINT)) as b:
        goal = begin(b, 9)
        time.sleep(max(0, goal - time.time() - 3))
        desk.move(0, 0)
        time.sleep(0.4)
        desk.move(*POINT)
        time.sleep(max(0, goal - time.time() + 1.5))
        text = desk.text_of(b.screen())
        check("클릭 5초 전부터는 모서리로 취소", not target.presses() and "모서리" in text, f"클릭 {len(target.presses())}회")
    with Bench(active_tab=1, use_locked=True, locked_coords=list(POINT)) as b:
        goal = begin(b, 8)
        desk.tap(F10)
        time.sleep(max(0, goal - time.time() + 1.5))
        check("예약을 F10으로 취소", not target.presses(), f"클릭 {len(target.presses())}회")
    with Bench(active_tab=1) as b:
        set_schedule(b, datetime.now() - timedelta(minutes=5))
        target.focus()
        desk.tap(F9)
        time.sleep(1)
        check("지난 시각은 시작하지 않고 알림", "이미 지났어요" in desk.text_of(b.screen()) and not target.presses())
    with Bench(active_tab=1) as b:
        shown = set_schedule(b, datetime(3500, 1, 1))
        note("먼 해를 적은 뒤 칸", shown)
        target.focus()
        desk.tap(F9)
        time.sleep(1)
        text = desk.text_of(b.screen())
        started = "예약 대기 중" in text or "실행 중" in text
        said = [x for x in text.splitlines() if "예약" in x or "시각" in x][:6]
        check("아주 먼 해로 정해도 반응이 있음", started or "이미 지났어요" in text,
              f"칸 {shown!r}, 시작됨 {started}, 글 {said}")
    with Bench(active_tab=1) as b:
        item = next(i for i in b.screen() if re.match(r"\d{4}-", str(i.get("value", ""))))
        desk.mouse_click(item["rect"][0] + 30, desk.center(item)[1])
        desk.type_digits("31")
        time.sleep(0.2)
        now = next(i["value"] for i in b.screen() if re.match(r"\d{4}-", str(i.get("value", ""))))
        note("칸을 한 번 눌러 바로 숫자를 치면", f"{item['value']} → {now}")


def settings():
    with Bench(active_tab=0) as b:
        first_rect = b.app.window["rect"]
        b.click_on("반복 클릭", None)
        items = b.screen()
        note("반복 화면", [(i["type"], i["name"], i["value"] or i["range"]) for i in items if i["type"] in ("Spinner", "ComboBox", "RadioButton", "CheckBox")])
        spin = [i for i in items if i["type"] == "Spinner"][0]
        desk.mouse_click(spin["rect"][0] + 25, desk.center(spin)[1])
        desk.select_all()
        desk.type_digits("123")
        b.click_on("지정 횟수")
        spin = [i for i in b.screen() if i["type"] == "Spinner"][1]
        desk.mouse_click(spin["rect"][0] + 25, desk.center(spin)[1])
        desk.select_all()
        desk.type_digits("7")
        desk.tap(0x0D)
        combo = [i for i in b.screen() if i["type"] == "ComboBox"][-1]
        desk.mouse_click(*desk.center(combo))
        time.sleep(0.4)
        desk.tap(0x28)
        desk.tap(0x0D)
        time.sleep(0.3)
        b.click_on("커서를 움직이면 정지")
        desk.move(*POINT)
        desk.tap(F8)
        time.sleep(0.5)
        want = {"active_tab": 2, "interval_val": 123, "interval_infinite": False, "click_count": 7, "click_type": 1,
                "stop_on_move": False, "corner_failsafe": True, "locked_coords": list(POINT), "use_locked": True}
        code = b.app.close()
        saved = b.app.saved()
        check("화면에서 바꾼 설정이 파일에 저장됨", code == 0 and {k: saved.get(k) for k in want} == want,
              f"종료 코드 {code}, {({k: saved.get(k) for k in want})}")
        again = desk.App(COMMAND, b.folder, None, 40)
        b.app = again
        items = b.screen()
        values = [i["value"] or i["range"] for i in items if i["type"] in ("Spinner", "ComboBox")]
        toggles = {i["name"]: i["toggle"] for i in items if i["type"] == "CheckBox"}
        text = desk.text_of(items)
        check("다시 켜면 화면에 그대로 나옴", "123" in " ".join(values) and "7" in " ".join(values) and str(POINT[0]) in text
              and next((v for k, v in toggles.items() if "움직이면" in k), "") == "Off", f"{values}, {toggles}")
        target.clear()
        target.focus()
        desk.tap(F9)
        target.wait_presses(7, 4)
        time.sleep(0.6)
        p = target.presses()
        check("불러온 설정대로 클릭", len(p) == 7 and {e["b"] for e in p} == {"right"} and spots(p) == [POINT]
              and abs(statistics.fmean(steady(p)) - 123) < 4, f"{len(p)}회 {({e['b'] for e in p})} {describe(steady(p)) if len(p) > 2 else ''}")
        check("창 위치·크기 기억", again.window["rect"] == first_rect, f"처음 {first_rect}, 다시 {again.window['rect']}")
    with Bench(active_tab=0) as b:
        b.app.close()
        b.app.settings_path.write_text("{깨진 파일", encoding="utf-8")
        b.app = desk.App(COMMAND, b.folder, None, 40)
        text = desk.text_of(b.screen())
        code = b.app.close()
        backup = b.folder / "settings.json.bak"
        check("깨진 설정: 켜지고 알리고 원본을 남김", "기본값으로 복구" in text and code == 0 and backup.exists()
              and backup.read_text(encoding="utf-8") == "{깨진 파일", sorted(p.name for p in b.folder.iterdir()))


def second_copy():
    with Bench(**repeat(interval_infinite=False, click_count=20)) as b:
        other = subprocess.Popen(COMMAND, env=b.app.env)
        try:
            code = other.wait(15)
        except subprocess.TimeoutExpired:
            other.kill()
            code = "15초 뒤에도 실행 중"
        found = desk.windows_of(title=desk.APP_TITLE)
        check("두 번째는 켜지지 않고 끝남", code == 0 and [x["pid"] for x in found] == [b.app.proc.pid], f"종료 코드 {code}, 창 {len(found)}개")
        time.sleep(0.3)
        check("먼저 켠 창이 앞으로 나옴", desk.user32.GetForegroundWindow() == b.app.window["hwnd"] or
              "기존 창을 앞으로" in desk.text_of(b.screen()), "로그: 이미 실행 중이라 기존 창을 앞으로 가져왔어요")
        target.focus()
        desk.move(*POINT)
        desk.tap(F9)
        target.wait_presses(20, 5)
        time.sleep(1)
        check("F9 한 번에 정한 횟수만", len(target.presses()) == 20, f"클릭 {len(target.presses())}회 (설정 20회)")
    both = []
    procs = []
    folder = ROOT / "동시"
    folder.mkdir()
    env = {**os.environ, "SSAK_MACRO_CONFIG_DIR": str(folder), "SSAK_MACRO_LOG_DIR": str(folder)}
    try:
        for _ in range(4):
            p = subprocess.Popen(COMMAND, env=env)
            desk._bind_to_me(p)
            procs.append(p)
        time.sleep(12)
        both = desk.windows_of(title=desk.APP_TITLE)
        check("네 개를 동시에 켜도 하나만 남음", len(both) == 1 and sum(p.poll() is None for p in procs) == 1,
              f"창 {len(both)}개, 살아 있는 것 {sum(p.poll() is None for p in procs)}개")
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()


def second_copy_rights():
    """먼저 관리자 권한으로 켠 뒤 일반 권한으로 또 켠다."""
    if not FROZEN:
        note("건너뜀", "설치한 실행 파일로만 확인")
        return
    with Bench(**repeat(interval_infinite=False, click_count=20)) as b:
        done = subprocess.run(["runas", "/trustlevel:0x20000", f'"{COMMAND[0]}"'], env=b.app.env, capture_output=True,
                              text=True, errors="replace")
        time.sleep(6)
        found = desk.windows_of(title=desk.APP_TITLE)
        others = {x["pid"] for x in desk.windows_of() if x["pid"] != b.app.proc.pid and "싹싹매크로" in x["title"]}
        texts = [desk.text_of(screen.dump(x["hwnd"]))[:200] for x in found if x["pid"] != b.app.proc.pid]
        target.focus()
        desk.move(*POINT)
        desk.tap(F9)
        target.wait_presses(20, 5)
        time.sleep(1.5)
        n = len(target.presses())
        note("일반 권한 실행", f"runas {done.returncode} {done.stdout.strip()[:150]!r}, 다른 권한 창 {len(others)}개, 글 {texts}")
        check("권한이 달라도 두 번 클릭하지 않음", n == 20, f"클릭 {n}회 (설정 20회), 창 {len(found)}개")
        desk.tap(F10)
        subprocess.run(["taskkill", "/F", "/IM", Path(COMMAND[0]).name], capture_output=True)


def closing():
    with Bench(**repeat(use_locked=False, locked_coords=None, interval_val=20)) as b:
        desk.tap(F9)
        target.wait_presses(20, 4)
        b.app.ask_close()
        time.sleep(1)
        running = len(target.presses())
        time.sleep(0.4)
        dialogs = [x for x in desk.windows_of(b.app.proc.pid) if x["hwnd"] != b.app.window["hwnd"]]
        items = [i for x in dialogs for i in screen.dump(x["hwnd"])]
        note("종료 확인 창", (len(dialogs), desk.text_of(items)[:200], f"그동안 클릭 {len(target.presses()) - running}회"))
        desk.mouse_click(*desk.center(desk.pick(items, "계속 실행", "Button")))
        time.sleep(0.4)
        desk.move(*POINT)
        n = len(target.presses())
        time.sleep(0.5)
        check("'계속 실행'이면 이어서 클릭", len(target.presses()) > n + 5 and b.app.proc.poll() is None, f"{len(target.presses()) - n}회")
        b.app.ask_close()
        time.sleep(1)
        dialogs = [x for x in desk.windows_of(b.app.proc.pid) if x["hwnd"] != b.app.window["hwnd"]]
        items = [i for x in dialogs for i in screen.dump(x["hwnd"])]
        desk.mouse_click(*desk.center(desk.pick(items, "매크로 중단하고 종료", "Button")))
        try:
            code = b.app.proc.wait(6)
        except subprocess.TimeoutExpired:
            code = None
        desk.move(*POINT)
        check("'중단하고 종료'로 끝남", code == 0, f"종료 코드 {code}")
        b.quiet("종료 뒤 클릭도 눌린 버튼도 없음", paired=False)
    with Bench(**repeat(interval_val=10)) as b:
        desk.tap(F9)
        target.wait_presses(50, 4)
        subprocess.run(["taskkill", "/F", "/PID", str(b.app.proc.pid)], capture_output=True)
        time.sleep(0.5)
        n = len(target.presses())
        time.sleep(1)
        check("강제로 끝내도 클릭이 이어지지 않음", len(target.presses()) == n, f"끝난 뒤 {len(target.presses()) - n}회")
        note("강제 종료 뒤 눌린 버튼", desk.held_buttons())


def own_window():
    with Bench(**repeat(use_locked=False, locked_coords=None, interval_val=50)) as b:
        desk.tap(F9)
        target.wait_presses(5, 4)
        left, top, right, bottom = b.app.window["rect"]
        desk.move((left + right) // 2, top + 60)
        time.sleep(0.6)
        text = desk.text_of(b.screen())
        n = len(target.presses())
        desk.move(*POINT)
        time.sleep(0.5)
        check("앱 창 위에서는 건너뛰고 나오면 이어짐", "매크로 창" in text and len(target.presses()) > n + 4,
              f"돌아온 뒤 {len(target.presses()) - n}회")


def swapped_buttons():
    """마우스 왼쪽·오른쪽 바꾸기를 켠 컴퓨터에서 무엇이 눌리는지 알아본다 (판정하지 않음)."""
    desk.user32.SwapMouseButton(True)
    try:
        for index, name in ((0, "왼쪽"), (1, "오른쪽"), (2, "더블")):
            with Bench(**repeat(interval_infinite=False, click_count=2, interval_val=700, click_type=index)) as b:
                desk.tap(F9)
                target.wait_presses(2, 4)
                time.sleep(0.6)
                note(f"좌우 바꾸기에서 '{name}' 설정", [(e["k"], e["b"]) for e in target.presses()])
    finally:
        desk.user32.SwapMouseButton(False)


def default_folder():
    """환경 변수 없이, 사용자와 똑같이 켰을 때 기본 폴더에 설정과 기록이 남는지."""
    if not FROZEN:
        return
    env = {k: v for k, v in os.environ.items() if not k.startswith("SSAK_")}
    data = Path(os.environ["LOCALAPPDATA"]) / "SsakSsakMacro"
    began = time.time()
    app = desk.App(COMMAND, data, None, 60)
    try:
        app.close()
    finally:
        app.kill()
    p = subprocess.Popen(COMMAND, env=env)
    desk._bind_to_me(p)
    try:
        end = time.time() + 20
        while time.time() < end and not desk.windows_of(p.pid, desk.APP_TITLE):
            time.sleep(0.1)
        time.sleep(1)
        desk.user32.PostMessageW(desk.windows_of(p.pid, desk.APP_TITLE)[0]["hwnd"], 0x0010, 0, 0)
        code = p.wait(10)
    finally:
        if p.poll() is None:
            p.kill()
    fresh = [n for n in ("settings.json", "macro_log.txt") if (data / n).exists() and (data / n).stat().st_mtime >= began]
    check("기본 폴더에 설정과 기록 저장", code == 0 and len(fresh) == 2, f"종료 코드 {code}, {fresh}")


TESTS = {
    "카운트다운": countdown, "반복 횟수와 간격": interval_count, "F9 시작 · F10 정지": start_stop,
    "시작·정지 단추": buttons, "클릭 종류": click_types, "좌표 고정과 현재 위치": positions,
    "모서리 비상 정지": corner, "커서를 움직이면 정지": move_stop, "예약 클릭": schedule, "예약 취소": schedule_stop,
    "설정 저장": settings, "하나만 켜짐": second_copy, "권한이 다른 두 번째 창": second_copy_rights,
    "종료": closing, "앱 창 보호": own_window, "좌우 바꾼 마우스": swapped_buttons, "기본 폴더": default_folder,
}

if __name__ == "__main__":
    SCREEN = desk.set_resolution(1920, 1080)
    APP_W, APP_H = (940, 1000) if SCREEN[0] >= 1600 else (430, SCREEN[1] - 60)
    area = (APP_W + 30, 0, SCREEN[0] - APP_W - 30, SCREEN[1])
    POINT = (area[0] + 200, 300)
    print("화면", SCREEN, "앱", COMMAND, "시험 창", area, "시험 좌표", POINT, flush=True)
    only = [x for x in os.environ.get("CHECK_ONLY", "").split(",") if x]
    desk.move(*POINT)
    target = desk.Target(ROOT, area)
    screen = desk.Screen()
    try:
        for feature, test in TESTS.items():
            if only and feature not in only:
                continue
            began = time.time()
            try:
                test()
            except Exception as exc:
                traceback.print_exc()
                check("시험이 끝까지 돌지 못함", False, f"{type(exc).__name__}: {str(exc)[:600]}")
            finally:
                desk.release_all()
            print(f"TIME|{feature}|{time.time() - began:.0f}초", flush=True)
    finally:
        desk.tap(F10)
        target.close()
        screen.close()
    bad = [r for r in results if not r[0]]
    print(f"\n통과 {len(results) - len(bad)} / 전체 {len(results)}")
    for _, area_name, name, detail in bad:
        print(f"FAILED|{area_name}|{name}|{detail}")
    raise SystemExit(1 if bad else 0)
