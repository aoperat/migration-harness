"""묶음(부모+자식 페이지) 실행 — 계획 선행 → 병렬 생성 → 연결 → 마무리 (GC-079).

왜: 페이지를 하나씩 따로 돌리면 (1) 같은 부모의 서브페이지는 SP 번호가 겹쳐 순차 실행만 가능했고(BASE 잠금),
(2) 부모↔자식 연결(탭 호스트·상세 이동)이 매번 "별도 1회 작업"으로 남아 고아 페이지·재전송이 반복됐다
(VFB004·TJD001·SID004·VFB007 실사례).

어떻게 — 한 묶음(같은 BASE_ID)을 다섯 단계로 돈다. 기존 그래프·노드는 그대로 쓰고 정지 지점만 바꾼다:
  0 discover  코드. 프로그램 목록·ASIS 소스에서 묶음 구성원을 찾는다. 요청에 없는 형제·TOBE ID 없는 이동 대상은
              `questions` 로 남기고(수령팀 문의용) **부모는 그대로 진행**한다.
  1 plan      순차. 구성원마다 preflight~SPEC 게이트까지(`interrupt_before=sp_ownership`). 앞 구성원이 확정한
              SP 이름을 다음 구성원 NOTES 에 "예약됨" 으로 넘겨 번호 충돌을 막는다. 끝에 LLM 이 SPEC 들을 읽고
              연결 약속(구조·넘기는 값·공용 파일 담당)을 `{BASE}_FAMILY.md` 로 쓴다.
  2 generate  병렬(기본 2). 구성원마다 별도 프로세스로 SP·백엔드·프론트·스캔·검증까지(`interrupt_before=post_entry`).
  3 wire      LLM 1회. FAMILY.md 의 연결 약속 범위 안에서 호스트↔자식을 연결한다(프론트만).
  4 post      순차. 구성원마다 빌드·등록·마무리. 끝에 코드로 연결 여부를 다시 확인한다.

정지는 LangGraph 정적 breakpoint 라 체크포인트에 그대로 남는다 — `family continue {BASE}` 는 구성원별 위치를 읽어
남은 단계만 돈다.

CLI:  python -m orchestrator family run <인자파일> [--parallel 2]
      python -m orchestrator family continue <BASE_ID> [--parallel 2]
      (내부) python -m orchestrator.family member <TOBE_ID> --until post_entry
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .adapters.logs import write_result
from .args import ArgsError, MigrationArgs, parse_args
from .config import REPO_ROOT
from .driver import EXIT_BLOCKED, EXIT_CRASH, EXIT_OK, EXIT_PAUSED, drive
from .errors import FatalNodeError
from .graphs.main import Deps, build_main_graph, status_log
from .locks import LockBusy, acquire, release
from .nodes.common import bare_sp, llm
from .nodes.phase3 import tsx_refs
from .prompts import render
from .runs import LOCK_DIR, latest_thread, new_thread_id, open_store, record_run, set_run_status
from .schemas import load_schema

PLAN_STOP = "sp_ownership"      # 이 노드 앞에서 멈추면 SPEC·SP 이름까지 확정된 상태
GEN_STOP = "post_entry"         # 이 노드 앞에서 멈추면 생성·스캔·검증까지 끝난 상태
POST_NODES = {"post_entry", "cs_recompile", "build", "build_fix", "register", "finalize"}
PLAN_NODES = {"preflight", "facts", "asis_model", "phase1", "spec_check", "answer_key", "pl_compare", "equiv",
              "missing_obj_pre", "missing_interrupt", "_gate_route", "gate_lite", "spec_gate", "spec_autofix",
              "gate_confirm", "gate_critical_interrupt", "pl_conflict_interrupt"}
DEFAULT_PARALLEL = 2            # 구성원 하나가 에이전트를 여러 개 띄운다(검증 5개) — 메모리 여유 8GB 기준 2가 안전
FAMILIES_DIR = REPO_ROOT / "state" / "families"
LANES_DIR = REPO_ROOT / "state" / "lanes"
_ASPX_REF = re.compile(r"([A-Za-z][A-Za-z0-9]{3,}(?:_\d{2})?)\.aspx", re.I)


# ───────────────────────────────────────── 구성원·위치
def read_members(path: Path) -> list[MigrationArgs]:
    """인자 파일(한 줄에 run 인자 하나) → 구성원. BASE_ID 가 둘 이상이면 오류(묶음 = 한 부모)."""
    out: list[MigrationArgs] = []
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        if ln.strip() and not ln.lstrip().startswith("#"):
            out.append(parse_args(ln))
    if not out:
        raise ArgsError(f"구성원 없음: {path}")
    bases = {m.base_id for m in out}
    if len(bases) > 1:
        raise ArgsError(f"한 묶음은 같은 부모여야 합니다 — {sorted(bases)} (부모별로 파일을 나누세요)")
    ids = [m.tobe_id for m in out]
    if len(set(ids)) != len(ids):
        raise ArgsError(f"중복 TOBE_ID: {ids}")
    return sorted(out, key=lambda m: (not m.is_main, m.tobe_id))   # 부모 먼저


def position(next_nodes: tuple, status: str | None, paused: bool) -> str:
    """구성원의 현재 위치: none / paused / plan(계획 미완) / planned / gen(생성 미완) / generated / post(마무리 미완) / done."""
    if status is None:
        return "none"
    if paused:
        return "paused"
    if not next_nodes:
        return "done" if status == "ok" else "none"     # 중단(abort)·크래시로 끝난 실행은 새로 시작
    n = next_nodes[0]
    if n == PLAN_STOP:
        return "planned"
    if n == GEN_STOP:
        return "generated"
    if n in PLAN_NODES:
        return "plan"
    if n in POST_NODES:
        return "post"
    return "gen"


def _is_paused(snap) -> bool:
    return any(getattr(t, "interrupts", ()) for t in snap.tasks)


def member_position(conn, app, tobe_id: str) -> tuple[str, str | None, object]:
    found = latest_thread(conn, tobe_id)
    if not found:
        return "none", None, None
    thread_id, status = found
    snap = app.get_state({"configurable": {"thread_id": thread_id}})
    return position(tuple(snap.next or ()), status, _is_paused(snap)), thread_id, snap


# ───────────────────────────────────────── 0. discover
def load_pl_index(path: Path | None = None) -> list[dict]:
    p = path or (REPO_ROOT / "state" / "program-lists" / "index.json")
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("rows") or []
    except (OSError, ValueError):
        return []


def find_asis_sources(roots: list[Path], asis_id: str) -> list[Path]:
    """ASIS 원본 {asis_id}.aspx(.cs) — 2024 루트 우선, 없으면 2015."""
    names = {f"{asis_id}.aspx".lower(), f"{asis_id}.aspx.cs".lower()}
    for root in roots:
        hits: list[Path] = []
        if root and Path(root).is_dir():
            for dirpath, _dirs, files in os.walk(root):
                hits += [Path(dirpath) / f for f in files if f.lower() in names]
        if hits:
            return hits
    return []


def asis_targets(files: list[Path], self_id: str) -> list[str]:
    """ASIS 소스가 가리키는 다른 화면(.aspx) ID — 자기 자신 제외, 등장 순서 유지."""
    seen: list[str] = []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for m in _ASPX_REF.finditer(text):
            t = m.group(1)
            if t.lower() != self_id.lower() and t not in seen:
                seen.append(t)
    return seen


def discover(members: list[MigrationArgs], pl_rows: list[dict], asis_roots: list[Path], tobe_root: Path) -> dict:
    """묶음 구성 파악 — 요청에 없는 형제, ASIS 가 이동하는 화면 중 TOBE ID 가 없는 것. 부모 진행은 막지 않는다."""
    base = members[0].base_id
    ids = {m.tobe_id for m in members}
    by_asis = {str(r.get("asis_id") or "").strip().upper(): r for r in pl_rows if r.get("asis_id")}
    siblings = sorted({str(r.get("tobe_id") or "").strip() for r in pl_rows
                       if re.fullmatch(rf"{re.escape(base)}(_\d{{2}})?", str(r.get("tobe_id") or "").strip())} - ids)
    siblings_new = [s for s in siblings if tsx_refs_self(tobe_root, s) == 0]     # 아직 TOBE 파일이 없는 형제
    unassigned: list[dict] = []
    popups: list[str] = []
    # 이번 묶음 구성원의 ASIS 화면은 이미 TOBE ID 가 있다 — 프로그램 목록 ASIS ID 가 틀려 인자로 정정한 경우에도
    # (VFB005_06 ← KEB07U_07, 목록엔 KEB07U_06) 목록만 보고 "TOBE ID 없음" 으로 묻지 않는다.
    member_asis = {str(m.asis_id).strip().upper() for m in members}
    for m in members:
        for t in asis_targets(find_asis_sources(asis_roots, m.asis_id), m.asis_id):
            if "pop" in t.lower():
                if t not in popups:
                    popups.append(t)
                continue
            if t.upper() in member_asis:
                continue
            row = by_asis.get(t.upper())
            tobe = str((row or {}).get("tobe_id") or "").strip()
            if not tobe and not any(u["asis"] == t for u in unassigned):
                unassigned.append({"from": m.tobe_id, "asis": t})
    host = next((m.tobe_id for m in members if m.is_main), None)
    host_existing = host is None and tsx_refs_self(tobe_root, base) > 0
    questions = []
    if siblings_new:
        questions.append(f"{base} 묶음에 프로그램 목록에는 있는데 이번 요청에 없는 페이지: {', '.join(siblings_new)} — 함께 진행할까요?")
    for u in unassigned:
        questions.append(f"{u['from']} 화면이 ASIS 에서 {u['asis']} 로 이동하는데 프로그램 목록에 TOBE ID 가 없습니다 — "
                         "배정해 주시면 연결하겠습니다(지금은 이동 없이 진행).")
    return {"base": base, "host": host or base, "host_in_family": host is not None, "host_existing": host_existing,
            "siblings_unrequested": siblings, "siblings_missing": siblings_new, "unassigned_targets": unassigned,
            "popups": popups, "questions": questions}


def tsx_refs_self(tobe_root: Path, tobe_id: str) -> int:
    """{tobe_id}.tsx 파일 존재 수(0/1+) — 이미 생성된 페이지인지."""
    apps = Path(tobe_root) / "80.Client" / "acme.app.client" / "apps"
    base = apps if apps.is_dir() else Path(tobe_root)
    n = 0
    for dirpath, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in ("node_modules", "dist", "bin", "obj", ".git")]
        n += sum(1 for f in files if f == f"{tobe_id}.tsx")
    return n


# ───────────────────────────────────────── 1. plan
def reservation_note(reserved: dict[str, str], base: str, plan_path: Path | None = None) -> str:
    """구성원 NOTES 뒤에 붙이는 묶음 안내 — 예약된 SP 이름, (있으면) 연결 약속 파일."""
    parts = [f"[묶음 {base}] 이 페이지는 부모·자식 묶음의 구성원이다. 부모↔자식 연결(탭 호스트·상세 이동 배선)은 "
             "묶음 '연결 단계'가 맡으므로 이 페이지에서는 하지 말 것(자기 화면만 단독으로 동작하게 생성)."]
    if reserved:
        names = "; ".join(f"{n} ← {owner}" for n, owner in sorted(reserved.items()))
        parts.append("같은 묶음의 다른 페이지가 이미 확정한 신규 SP 이름(아직 DB 에 없어도 **사용 금지** — 같은 기능어면 "
                     f"다음 번호를 쓸 것): {names}.")
    if plan_path:
        parts.append(f"연결 약속 문서 {plan_path} 를 읽고, 거기 적힌 이 페이지의 수신 파라미터 이름·복귀 방식을 그대로 따를 것.")
    return " ".join(parts)


def new_sp_names(p1: dict | None, existing: set[str]) -> list[str]:
    """Phase 1 이 확정한 SP 중 DB 에 아직 없는(=이 페이지가 새로 만들) 이름."""
    out = []
    for n in (p1 or {}).get("spNames") or []:
        b = bare_sp(n)
        if b and b.lower() not in existing and b not in out:
            out.append(b)
    return out


def existing_sp_names(mssql, base_prefix_names: list[str]) -> set[str]:
    """이름 목록 중 DB 에 이미 있는 것(소문자). 조회 실패면 빈 집합(=전부 신규로 보고 예약 — 안전한 쪽)."""
    names = [bare_sp(n) for n in base_prefix_names if n]
    if not names:
        return set()
    try:
        marks = ",".join("?" for _ in names)
        rows = mssql.query(f"SELECT name FROM appdb1.sys.procedures WHERE name IN ({marks})", tuple(names))
        return {str(r["name"]).lower() for r in rows}
    except Exception:  # noqa: BLE001
        return set()


def find_collisions(reserved: dict[str, str], names: list[str], owner: str) -> list[str]:
    return [n for n in names if n in reserved and reserved[n] != owner]


def _invoke_until(app, graph_input, thread_id: str, conn, deps: Deps, tobe_id: str, stop_status: str) -> tuple[int, str]:
    """정적 breakpoint 까지 실행. (종료코드, 상태) — 멈춘 지점에 닿으면 stop_status(planned/generated)."""
    cfg = {"configurable": {"thread_id": thread_id}}
    log = status_log(deps, tobe_id)
    result_path = deps.config.paths.logs_root / f"{tobe_id}_RESULT.json"

    def finish(status: str, payload: dict, code: int) -> tuple[int, str]:
        try:
            write_result(result_path, {"status": status, "thread_id": thread_id, **payload})
            set_run_status(conn, thread_id, status, deps.clock())
        except Exception as e:  # noqa: BLE001 — 기록 실패가 결과를 가리지 않게
            print(f"⚠ 기록 실패 — {type(e).__name__}: {e}", file=sys.stderr)
        return code, status

    try:
        app.invoke(graph_input, cfg)
    except FatalNodeError as e:
        log.append("❌", f"중단 — {e.reason}: {e.detail} (family continue 로 실패 노드부터 재실행)")
        return finish("blocked", {"reason": e.reason, "detail": e.detail}, EXIT_BLOCKED)
    except Exception as e:  # noqa: BLE001
        log.append("❌", f"크래시 — {type(e).__name__}: {e} (family continue 가능)")
        return finish("crashed", {"error": f"{type(e).__name__}: {e}"}, EXIT_CRASH)
    snap = app.get_state(cfg)
    values = {k: v for k, v in (snap.values or {}).items() if not k.startswith("__")}
    if _is_paused(snap):
        payload = [i.value for t in snap.tasks for i in getattr(t, "interrupts", ())]
        log.append("⏸", f"사람 판단 대기 — python -m orchestrator resume {tobe_id} --action recheck|proceed|abort")
        return finish("paused", {"interrupt": payload}, EXIT_PAUSED)
    if snap.next:
        log.append("✔", {"planned": "계획 완료 — 묶음 생성 단계 대기", "generated": "생성·검증 완료 — 묶음 연결 단계 대기"}
                   .get(stop_status, stop_status))
        return finish(stop_status, {"next": list(snap.next), "warnings": values.get("warnings") or []}, EXIT_OK)
    status = values.pop("status", "ok")
    if status == "blocked" and values.get("block_reason"):
        values.setdefault("reason", values["block_reason"])
    return finish(status, values, EXIT_OK if status == "ok" else EXIT_BLOCKED)


def plan_member(deps: Deps, conn, saver, args: MigrationArgs, note: str) -> tuple[str, dict | None]:
    """구성원 하나를 계획 지점까지. (상태, p1)."""
    app = build_main_graph(deps).compile(checkpointer=saver, interrupt_before=[PLAN_STOP])
    pos, thread_id, snap = member_position(conn, app, args.tobe_id)
    if pos in ("planned", "gen", "generated", "post", "done"):
        return ("planned" if pos != "done" else "ok"), (snap.values or {}).get("p1")
    if pos == "paused":
        return "paused", None
    if pos == "plan":                                   # 계획 도중 실패 → 실패 노드부터
        status_log(deps, args.tobe_id).append("↻", f"재개(묶음 계획) — 다음 노드 {list(snap.next)}")
        graph_input = None
    else:
        a = asdict(args)
        a["notes"] = (a["notes"] if a["notes"] != "없음" else "") + (" " if a["notes"] != "없음" else "") + note
        thread_id = new_thread_id(args.tobe_id, deps.clock())
        status_log(deps, args.tobe_id).init(args.tobe_id, args.asis_id)
        record_run(conn, thread_id, args.tobe_id, "running", deps.clock())
        graph_input = {"args": a}
    set_run_status(conn, thread_id, "running", deps.clock())
    _code, status = _invoke_until(app, graph_input, thread_id, conn, deps, args.tobe_id, "planned")
    p1 = (app.get_state({"configurable": {"thread_id": thread_id}}).values or {}).get("p1")
    return status, p1


def attach_plan_note(deps: Deps, conn, saver, tobe_id: str, base: str, plan_path: Path) -> None:
    """연결 약속 문서 경로를 구성원 NOTES 에 덧붙인다(생성 단계의 2a·2b·3 프롬프트가 NOTES 를 읽는다)."""
    app = build_main_graph(deps).compile(checkpointer=saver, interrupt_before=[PLAN_STOP])
    pos, thread_id, snap = member_position(conn, app, tobe_id)
    if pos != "planned":
        return
    a = dict((snap.values or {}).get("args") or {})
    mark = f"연결 약속 문서 {plan_path}"
    if mark in str(a.get("notes") or ""):
        return
    a["notes"] = f"{a.get('notes') or ''} {mark} 를 읽고, 거기 적힌 이 페이지의 수신 파라미터 이름·복귀 방식을 그대로 따를 것.".strip()
    app.update_state({"configurable": {"thread_id": thread_id}}, {"args": a})


def family_plan_llm(deps: Deps, members: list[MigrationArgs], disc: dict, reserved: dict[str, str]) -> tuple[dict | None, Path]:
    p = deps.config.paths
    plan_path = p.logs_root / f"{disc['base']}_FAMILY.md"
    prompt = render("family_plan", base=disc["base"], host=disc["host"], host_in_family=disc["host_in_family"],
                    host_existing=disc["host_existing"],
                    members=[{"tobe_id": m.tobe_id, "asis_id": m.asis_id, "subpage": m.subpage,
                              "spec": str(p.specs_root / f"{m.tobe_id}_SPEC.md")} for m in members],
                    reserved=[{"name": n, "owner": o} for n, o in sorted(reserved.items())],
                    discovery=disc, plan_path=str(plan_path), tobe_root=str(p.tobe_root),
                    commands_root=str(p.commands_root), host_spec=str(p.specs_root / f"{disc['host']}_SPEC.md"))
    out, _m = llm(deps.runner, "family_plan", prompt, model="opus", schema=load_schema("FAMILY_PLAN"), timeout_s=1500)
    return out, plan_path


# ───────────────────────────────────────── 2·4. generate / post (구성원 단위)
def member_resume(tobe_id: str, until: str | None, deps: Deps | None = None, store=None) -> int:
    """구성원을 다음 정지 지점(until)까지, until=None 이면 끝까지. 묶음 전용 — BASE 잠금을 잡지 않는다."""
    from .__main__ import make_deps      # 지연 import — __main__ 이 family 를 import 한다
    deps = deps or make_deps()
    conn, saver = store or open_store()
    app = build_main_graph(deps).compile(checkpointer=saver, interrupt_before=[until] if until else None)
    pos, thread_id, snap = member_position(conn, app, tobe_id)
    if pos in ("none", "paused", "done"):
        print(f"{tobe_id}: 이어갈 수 없는 위치({pos})", file=sys.stderr)
        return EXIT_OK if pos == "done" else EXIT_BLOCKED
    if until and until in (snap.next or ()):
        return EXIT_OK                                   # 이미 그 지점
    status_log(deps, tobe_id).append("↻", f"재개(묶음 {'생성' if until else '마무리'}) — 다음 노드 {list(snap.next)}")
    set_run_status(conn, thread_id, "running", deps.clock())
    if until:
        code, _status = _invoke_until(app, None, thread_id, conn, deps, tobe_id, "generated")
        return code
    return drive(app, None, thread_id, conn, deps, tobe_id)


def _spawn_member(tobe_id: str, until: str, logs_root: Path) -> int:
    # 구성원 로그는 _family-member-{ID}.out — 부모 ID 와 같은 _family-{BASE}.out 은 묶음 전체 출력(호출자 리다이렉트)이
    # 쓰는 이름이라, 같은 이름을 "w" 로 열면 묶음 출력이 잘려 진행을 볼 수 없었다(VFB005 실사고).
    out = logs_root / f"_family-member-{tobe_id}.out"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "MIGRATE_TRAY": "0"}
    with open(out, "w", encoding="utf-8") as f:
        return subprocess.run([sys.executable, "-m", "orchestrator.family", "member", tobe_id, "--until", until],
                              cwd=str(REPO_ROOT), stdout=f, stderr=subprocess.STDOUT, env=env).returncode


def generate_parallel(ids: list[str], parallel: int, logs_root: Path, spawn=_spawn_member) -> dict[str, int]:
    """구성원을 동시에 최대 parallel 개씩 생성 지점까지. {tobe_id: 종료코드}."""
    if not ids:
        return {}
    with ThreadPoolExecutor(max_workers=max(1, parallel)) as ex:
        futs = {tid: ex.submit(spawn, tid, GEN_STOP, logs_root) for tid in ids}
        return {tid: f.result() for tid, f in futs.items()}


# ───────────────────────────────────────── 3. wire
def wire_llm(deps: Deps, disc: dict, plan_path: Path, ids: list[str]) -> dict | None:
    p = deps.config.paths
    prompt = render("family_wire", base=disc["base"], host=disc["host"], host_in_family=disc["host_in_family"],
                    members=ids, plan_path=str(plan_path), tobe_root=str(p.tobe_root),
                    commands_root=str(p.commands_root))
    out, _m = llm(deps.runner, "family_wire", prompt, model="opus", schema=load_schema("FAMILY_WIRE"), timeout_s=2400)
    return out


def connection_check(deps: Deps, ids: list[str], host: str) -> dict[str, dict]:
    """구성원별 연결 여부(코드) — 메뉴 등록 또는 다른 tsx 의 참조가 있어야 열 수 있다."""
    out: dict[str, dict] = {}
    for tid in ids:
        try:
            menu = int(deps.mssql.menu_count(tid))
        except Exception:  # noqa: BLE001
            menu = -1
        refs = tsx_refs(deps.config.paths.tobe_root, tid)
        out[tid] = {"menu": menu, "refs": refs, "connected": menu >= 1 or refs > 0 or tid == host}
    return out


# ───────────────────────────────────────── 묶음 실행
def _vpn(cmd: str, owner: str) -> None:
    script = REPO_ROOT / "tools" / "vpn" / "vpn-guard.ps1"
    if os.name != "nt" or not script.is_file() or os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("ORCH_NO_VPN"):
        return
    try:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), cmd,
                        "-Owner", owner], capture_output=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _write_lane(base: str, ids: list[str], started: str, finished: str | None) -> None:
    """진행 현황 창(migrate-status-gui)의 대기열 표시용."""
    try:
        LANES_DIR.mkdir(parents=True, exist_ok=True)
        (LANES_DIR / f"fam-{base}.json").write_text(json.dumps(
            {"lane": f"fam-{base}"[:12], "started_at": started, "ids": ids, "finished_at": finished},
            ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _save(state: dict) -> None:
    FAMILIES_DIR.mkdir(parents=True, exist_ok=True)
    (FAMILIES_DIR / f"{state['base']}.json").write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def load_family(base: str) -> dict | None:
    try:
        return json.loads((FAMILIES_DIR / f"{base}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def run_family(members: list[MigrationArgs], parallel: int = DEFAULT_PARALLEL, deps: Deps | None = None,
               store=None, spawn=_spawn_member, say=print) -> int:
    """묶음 전체. 종료코드 0=전부 완료 / 3=사람 판단 대기 있음 / 2=중단 있음."""
    from .__main__ import make_deps
    deps = deps or make_deps()
    conn, saver = store or open_store()
    p = deps.config.paths
    base = members[0].base_id
    ids = [m.tobe_id for m in members]
    started = f"{deps.clock():%Y-%m-%dT%H:%M:%S}"
    owner = f"family-{base}"
    _write_lane(base, ids, started, None)
    _vpn("acquire", owner)
    fam = load_family(base) or {}
    fam.update({"base": base, "members": [asdict(m) for m in members], "started_at": fam.get("started_at") or started,
                "parallel": parallel})
    try:
        # 0 ─ discover
        disc = discover(members, load_pl_index(), [p.asis_2024_root, p.asis_2015_root], p.tobe_root)
        fam["discovery"] = disc
        for q in disc["questions"]:
            say(f"❓ {q}")
        _save(fam)

        # 1 ─ plan (순차 · BASE 잠금)
        say(f"▶ 1/4 계획 — {', '.join(ids)}")
        try:
            lock = acquire(LOCK_DIR, base, f"family:{base}")
        except LockBusy as e:
            say(f"❌ 같은 부모({base}) 실행 중 — {e.info}")
            return EXIT_BLOCKED
        reserved: dict[str, str] = dict(fam.get("reserved") or {})
        states: dict[str, str] = {}
        collisions: list[str] = []
        try:
            for m in members:
                others = {n: o for n, o in reserved.items() if o != m.tobe_id}
                status, p1 = plan_member(deps, conn, saver, m, reservation_note(others, base))
                states[m.tobe_id] = status
                names = (p1 or {}).get("spNames") or []
                fresh = new_sp_names(p1, existing_sp_names(deps.mssql, names))
                hit = find_collisions(reserved, fresh, m.tobe_id)
                if hit:
                    collisions += [f"{m.tobe_id}: {n} (이미 {reserved[n]} 가 예약)" for n in hit]
                for n in fresh:
                    reserved.setdefault(n, m.tobe_id)
                fam["reserved"], fam["plan_states"] = reserved, states
                _save(fam)
                say(f"   {m.tobe_id}: {status}" + (f" · 신규 SP {len(fresh)}개" if fresh else ""))
        finally:
            release(lock)
        if collisions:
            fam["collisions"] = collisions
            _save(fam)
            say("❌ SP 이름 충돌 — 병렬 생성 중단. SPEC 의 SP 이름을 고친 뒤 family continue:\n   " + "\n   ".join(collisions))
            return EXIT_BLOCKED
        go = [tid for tid in ids if states.get(tid) in ("planned", "ok")]
        held = {tid: s for tid, s in states.items() if tid not in go}

        plan_path = p.logs_root / f"{base}_FAMILY.md"
        if len(go) > 1 or not disc["host_in_family"]:
            if not fam.get("plan") or not plan_path.is_file():
                plan, plan_path = family_plan_llm(deps, [m for m in members if m.tobe_id in go], disc, reserved)
                fam["plan"] = plan or {"structure": "unknown"}
                _save(fam)
                if plan is None:
                    say("⚠ 연결 약속 작성 실패 — 생성은 진행, 연결 단계는 건너뜀")
            if plan_path.is_file():
                for tid in go:
                    attach_plan_note(deps, conn, saver, tid, base, plan_path)

        # 2 ─ generate (병렬)
        say(f"▶ 2/4 생성 — {len(go)}건 · 동시 {parallel}")
        codes = generate_parallel(go, parallel, p.logs_root, spawn)
        app = build_main_graph(deps).compile(checkpointer=saver)
        gen_ok = []
        for tid in go:
            pos, _t, _s = member_position(conn, app, tid)
            if pos in ("generated", "post", "done"):
                gen_ok.append(tid)
            else:
                held[tid] = pos if pos != "gen" else f"생성 중단(exit {codes.get(tid)})"
        fam["generated"], fam["held"] = gen_ok, held
        _save(fam)

        # 3 ─ wire
        wire = None
        if gen_ok and plan_path.is_file() and (fam.get("plan") or {}).get("structure") not in (None, "unknown", "independent"):
            if not fam.get("wire"):
                say(f"▶ 3/4 연결 — 호스트 {disc['host']}")
                wire = wire_llm(deps, disc, plan_path, gen_ok)
                fam["wire"] = wire or {"failed": True}
                _save(fam)
            else:
                wire = fam["wire"]
        else:
            say("▶ 3/4 연결 — 건너뜀(연결 약속 없음 또는 독립 페이지)")

        # 4 ─ post (순차)
        say(f"▶ 4/4 마무리 — {', '.join(gen_ok)}")
        final: dict[str, int] = {}
        for tid in gen_ok:
            final[tid] = member_resume(tid, None, deps, (conn, saver))
            say(f"   {tid}: exit {final[tid]}")
        conn_chk = connection_check(deps, gen_ok, disc["host"])
        unconnected = [tid for tid, c in conn_chk.items() if not c["connected"]]
        host_touched = bool(wire) and not disc["host_in_family"] and any(
            disc["host"] in str(f) for f in (wire or {}).get("filesChanged") or [])
        fam.update({"final": final, "connection": conn_chk, "unconnected": unconnected,
                    "host_resend": host_touched, "finished_at": f"{deps.clock():%Y-%m-%dT%H:%M:%S}"})
        _save(fam)
        write_result(p.logs_root / f"{base}_FAMILY_RESULT.json", fam)
        if host_touched:
            say(f"⚠ 이미 전달한 부모 {disc['host']} 를 연결 단계에서 고쳤습니다 — 스냅샷 갱신(baseline-capture --force) 후 함께 재전송")
        if unconnected:
            say(f"⚠ 연결 안 된 페이지: {', '.join(unconnected)}")
        if held:
            say("⚠ 보류: " + ", ".join(f"{k}({v})" for k, v in held.items()))
        if any(v == "paused" for v in held.values()):
            return EXIT_PAUSED
        return EXIT_OK if not held and not unconnected and all(c == 0 for c in final.values()) else EXIT_BLOCKED
    finally:
        _write_lane(base, ids, started, f"{deps.clock():%Y-%m-%dT%H:%M:%S}")
        _vpn("release", owner)


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            # line_buffering — 파일로 리다이렉트해도 단계 줄(▶ 1/4 …)이 바로 보이게
            s.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser(prog="orchestrator family")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("args_file")
    r.add_argument("--parallel", type=int, default=DEFAULT_PARALLEL)
    c = sub.add_parser("continue")
    c.add_argument("base_id")
    c.add_argument("--parallel", type=int)
    m = sub.add_parser("member")
    m.add_argument("tobe_id")
    m.add_argument("--until", default=None)
    ns = ap.parse_args(argv)
    try:
        if ns.cmd == "member":
            return member_resume(ns.tobe_id, ns.until)
        if ns.cmd == "run":
            members = read_members(Path(ns.args_file))
            return run_family(members, ns.parallel)
        fam = load_family(ns.base_id)
        if not fam:
            print(f"❌ {ns.base_id} 묶음 기록 없음 — family run <인자파일>", file=sys.stderr)
            return EXIT_BLOCKED
        members = [MigrationArgs(**a) for a in fam["members"]]
        return run_family(members, ns.parallel or fam.get("parallel") or DEFAULT_PARALLEL)
    except ArgsError as e:
        print(f"❌ 인자 오류: {e}", file=sys.stderr)
        return EXIT_BLOCKED
    except FileNotFoundError as e:
        print(f"❌ 인자 파일 없음: {e.filename}", file=sys.stderr)
        return EXIT_BLOCKED


if __name__ == "__main__":
    sys.exit(main())
