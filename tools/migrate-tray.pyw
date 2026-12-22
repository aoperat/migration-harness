"""migrate-tray — 마이그레이션 진행 중 트레이 아이콘 (클릭 → 진행 현황 창)

- 한 번에 하나만 뜬다(이름 있는 mutex). 이미 떠 있으면 --show 요청만 넘기고 끝난다.
- 아이콘 색: 진행 중=파랑 · 사람 판단 대기=주황 · 중단 있음=빨강 · 할 일 없음=회색. 툴팁에 건수.
- 상태가 바뀌면(완료·중단·판단 대기) 윈도우 알림을 띄운다.
- 진행·대기가 하나도 없고 창이 닫힌 채로 IDLE_EXIT_MIN 분이 지나면 스스로 종료한다.

실행: pyw -3.14 tools/migrate-tray.pyw [--show]
     (orchestrator run/resume, tools/lane.sh 가 시작할 때 자동으로 띄운다 — MIGRATE_TRAY=0 이면 안 띄움)
읽기 전용 — 진행 중인 마이그레이션에는 아무것도 쓰지 않는다.
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import queue
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SHOW_FLAG = REPO / "state" / "lanes" / ".tray-show"
IDLE_EXIT_MIN = 10
MUTEX_NAME = "Local\\ACME_AI2026_migrate_tray"


def _load_gui():
    loader = importlib.machinery.SourceFileLoader("migrate_status_gui", str(HERE / "migrate-status-gui.pyw"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _single_instance() -> bool:
    """True = 첫 인스턴스. mutex 핸들은 프로세스가 끝날 때까지 쥔다."""
    import ctypes
    k32 = ctypes.windll.kernel32
    global _MUTEX  # noqa: PLW0603 — 핸들 유지
    _MUTEX = k32.CreateMutexW(None, False, MUTEX_NAME)
    return k32.GetLastError() != 183   # ERROR_ALREADY_EXISTS


def _icon_image(color: str, badge: str = ""):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, 62, 62), fill=color)
    if badge:
        try:
            font = ImageFont.truetype("malgunbd.ttf", 34 if len(badge) == 1 else 26)
        except OSError:
            font = ImageFont.load_default()
        box = d.textbbox((0, 0), badge, font=font)
        w, h = box[2] - box[0], box[3] - box[1]
        d.text(((64 - w) / 2 - box[0], (64 - h) / 2 - box[1]), badge, fill="white", font=font)
    return img


COLORS = {"failed": "#c62828", "paused": "#ef6c00", "running": "#1565c0", "idle": "#757575"}


def main() -> int:
    want_show = "--show" in sys.argv
    if not _single_instance():
        SHOW_FLAG.parent.mkdir(parents=True, exist_ok=True)
        if want_show:
            SHOW_FLAG.touch()
        return 0

    import pystray

    gui = _load_gui()
    gui.dpi_aware()
    app = gui.App(hide_on_close=True, start_hidden=not want_show)
    cmds: queue.Queue[str] = queue.Queue()
    state = {"level": None, "badge": None, "idle_since": None, "prev": {}}

    def on_open(_icon=None, _item=None):
        cmds.put("show")

    def on_logs(_icon=None, _item=None):
        cmds.put("logs")

    def on_quit(_icon=None, _item=None):
        cmds.put("quit")

    icon = pystray.Icon("migrate-tray", _icon_image(COLORS["idle"]), "마이그레이션 진행 현황",
                        menu=pystray.Menu(pystray.MenuItem("진행 현황 열기", on_open, default=True),
                                          pystray.MenuItem("로그 폴더 열기", on_logs),
                                          pystray.Menu.SEPARATOR,
                                          pystray.MenuItem("트레이 종료", on_quit)))

    def notify(msg: str):
        try:
            icon.notify(msg, "마이그레이션")
        except Exception:  # noqa: BLE001 — 알림 실패는 무시
            pass

    def on_summary(rows, s):
        level = ("failed" if s["failed"] else "paused" if s["paused"] else
                 "running" if s["running"] or s["queued"] else "idle")
        active = s["running"] + s["queued"]
        badge = str(active) if 0 < active < 10 else ("9+" if active >= 10 else "")
        if (level, badge) != (state["level"], state["badge"]):
            icon.icon = _icon_image(COLORS[level], badge)
            state["level"], state["badge"] = level, badge
        tip = f"마이그레이션 — 진행 {s['running']} · 대기 {s['queued']}"
        if s["paused"]:
            tip += f" · 판단대기 {s['paused']}"
        if s["failed"]:
            tip += f" · 중단 {s['failed']}"
        icon.title = tip[:127]
        # 상태 변화 알림 (처음 한 번은 기준만 잡음)
        cur = {r["tobe_id"]: r["status"] for r in rows}
        if state["prev"]:
            for tid, st in cur.items():
                old = state["prev"].get(tid)
                if old == st or old is None and st not in ("paused", "blocked", "crashed"):
                    continue
                msg = {"ok": f"{tid} 완료", "paused": f"{tid} 사람 판단 필요", "blocked": f"{tid} 중단(blocked)",
                       "crashed": f"{tid} 오류 종료", "running": f"{tid} 시작"}.get(st)
                if msg and not (st == "running" and old == "queued"):
                    notify(msg)
        state["prev"] = cur
        # 유휴 종료
        if s["running"] or s["queued"] or s["paused"] or app.state() != "withdrawn":
            state["idle_since"] = None
        elif state["idle_since"] is None:
            state["idle_since"] = time.time()

    app.on_summary = on_summary

    def pump():
        while True:
            try:
                c = cmds.get_nowait()
            except queue.Empty:
                break
            if c == "show":
                app.show()
            elif c == "logs":
                os.startfile(gui.LOGS)
            elif c == "quit":
                icon.stop()
                app.destroy()
                return
        if SHOW_FLAG.exists():
            try:
                SHOW_FLAG.unlink()
            except OSError:
                pass
            app.show()
        if state["idle_since"] and time.time() - state["idle_since"] > IDLE_EXIT_MIN * 60:
            icon.stop()
            app.destroy()
            return
        app.after(300, pump)

    threading.Thread(target=icon.run, daemon=True).start()
    if want_show:
        # 첫 창은 시작 옵션(최소화 등)을 따라갈 수 있어 명시적으로 복원해 앞으로 띄운다
        app.after(400, app.show)
    app.after(300, pump)
    app.mainloop()
    return 0


def spawn(show: bool = False) -> None:
    """다른 프로세스(orchestrator·lane.sh)가 트레이를 띄울 때 — 실패해도 조용히 넘어간다."""
    if os.environ.get("MIGRATE_TRAY", "1") == "0" or os.environ.get("PYTEST_CURRENT_TEST"):
        return
    import subprocess
    try:
        subprocess.Popen(["pyw", "-3.14", str(Path(__file__).resolve())] + (["--show"] if show else []),
                         creationflags=0x00000008 | 0x00000200,   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         close_fds=True, cwd=str(REPO))
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(main())
