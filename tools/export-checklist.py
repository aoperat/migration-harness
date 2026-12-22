#!/usr/bin/env python
"""tools/export-checklist.py — 익스포트 체크리스트 (GC-071)

산출물을 내보내기 전에 페이지별 점검 항목이 모두 끝났는지 확인한다.
체크는 에이전트의 "완료" 보고가 아니라 **도구 실행 결과로만** 찍힌다. 자동 항목은 점검 당시 파일 해시를
같이 남기므로, 그 뒤 파일이 바뀌면 STALE(재점검 필요)가 되어 다시 막힌다.
export-migration.ps1 이 `gate --run` 을 호출하고, 미완료가 있으면 ZIP 을 만들지 않는다.

항목 (모두 필수)
  pipeline    생성 단계        tracker 의 phase1·2a·2b·2c·build 가 ✅/⏭ (파이프라인 노드가 기록한 값)
  scan        정적 점검        phase3/scan.sh — Critical/High 0 (Low 만 있으면 WARN)        [파일 해시 연동]
  cs_compile  C# 컴파일        tools/cs-compile-check.sh — own=0 other=0 reason=ok            [파일 해시 연동]
  tsc         TS 타입검사      tools/tsc-check.sh — own=0                                     [파일 해시 연동]
  reach       화면 연결        서브페이지: 다른 tsx 가 문자열로 ID 를 연다 / 본 페이지: 등록 ✅ 또는 참조
  sp_notes    수정본 SP 메모   tools/sp_revision_note.py check (GC-063)
  baseline    원본 스냅샷      state/baselines/{ID} 가 지금 파일과 같다 (GC-048 작업자 대조 기준)
  human:N     사람 확인        ask 로 추가, approve 로만 통과 (예: 수령팀 결정이 필요한 사항)

사용
  python tools/export-checklist.py gate VFB008 VFB008_01 --run      # 없거나 STALE 인 항목만 실행 → 판정 (exit 0/1)
  python tools/export-checklist.py run VFB008 [--only scan,tsc]     # 강제 재실행
  python tools/export-checklist.py status VFB008 VFB008_01
  python tools/export-checklist.py override VFB008 cs_compile --reason "다른 화면 오류로 가려짐, 단독 빌드 확인"
  python tools/export-checklist.py override-failing VFB008 VFB008_01 --reason "…"   # export -Force 가 호출
  python tools/export-checklist.py ask VFB008_01 --label "모달 입력폼 헤더 여부 — 개발자C 선임 확인"
  python tools/export-checklist.py approve VFB008_01 human:1 --reason "모달이라 헤더 생략 합의(11-10)"
  python tools/export-checklist.py pending-overrides VFB008 VFB008_01 [--json]   # 수령팀 메시지에 붙일 문안
  python tools/export-checklist.py mark-reported VFB008 VFB008_01
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import worker_diff_common as W  # noqa: E402  (tobe_root·find_tobe_files·sha1·load_manifest 재사용)

REPO = W.REPO
DB_PATH = W.DB_PATH
MIGRATION_SQL = REPO / "tools" / "db-migrate-009-export-checks.sql"
SCAN_SH = REPO / ".claude" / "commands" / "migrate-asis" / "phase3" / "scan.sh"

AUTO_CHECKS = ["pipeline", "scan", "cs_compile", "tsc", "reach", "sp_notes", "baseline"]
HASHED = {"scan", "cs_compile", "tsc"}          # 느린 항목 — 파일이 그대로면 재실행하지 않는다
LABELS = {
    "pipeline": "생성 단계(Phase1·2a·2b·2c·빌드)",
    "scan": "정적 점검(scan.sh)",
    "cs_compile": "C# 컴파일",
    "tsc": "TS 타입검사",
    "reach": "화면 연결(도달성)",
    "sp_notes": "보호 SP 수정본 메모",
    "baseline": "생성 원본 스냅샷 일치",
}
OK = {"PASS", "WARN", "NA", "OVERRIDE", "APPROVED"}
ICON = {"PASS": "✅", "WARN": "🟡", "NA": "➖", "FAIL": "❌", "PENDING": "⏳", "OVERRIDE": "⚠️",
        "APPROVED": "🙋", "MISSING": "⬜", "STALE": "🔄"}
ANSI = re.compile(r"\x1b\[[0-9;]*m")
SUB_ID = re.compile(r"_\d{2}$")
_WSL_STUB = re.compile(r"\\Windows\\System32\\bash\.exe$", re.I)


# ── 환경 ───────────────────────────────────────────────────────────
def cfg(key: str) -> str:
    m = re.search(rf"\|\s*{key}\s*\|\s*(.+?)\s*\|", W.CONFIG_MD.read_text(encoding="utf-8"))
    return m.group(1).strip() if m else ""


def bash_exe() -> str | None:
    if os.environ.get("ORCH_BASH"):
        return os.environ["ORCH_BASH"]
    w = shutil.which("bash")
    if w and not _WSL_STUB.search(w):
        return w
    for c in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\bash.exe"):
        if Path(c).is_file():
            return c
    return None


def run(cmd: list[str], timeout: int) -> tuple[int, str]:
    env = {k: v for k, v in os.environ.items() if k != "MSYS_NO_PATHCONV"}
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        p = subprocess.run(cmd, cwd=str(REPO), capture_output=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return -1, f"timeout {timeout}s"
    except OSError as e:
        return -1, f"실행 실패: {e}"
    out = (p.stdout + p.stderr).decode("utf-8", "replace")
    return p.returncode, ANSI.sub("", out)


def run_sh(script: Path, args: list[str], timeout: int) -> tuple[int, str]:
    exe = bash_exe()
    if not exe:
        return -1, "Git bash 없음"
    return run([exe, script.as_posix(), *args], timeout)


def summary(text: str, key: str) -> dict[str, str]:
    """`KEY a=1 b=x` 또는 `KEY: a=1` 마지막 줄 → dict"""
    line = next((l for l in reversed(text.splitlines()) if l.startswith(key)), "")
    return dict(re.findall(r"(\w+)=(\S+)", line[len(key):]))


# ── DB ─────────────────────────────────────────────────────────────
def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.executescript(MIGRATION_SQL.read_text(encoding="utf-8"))
    return con


DETAIL_MAX = 6000        # export_checks.detail 저장 상한 — scan 의 막는 줄이 이 안에서 잘리지 않게 넉넉히 (구 2000)


def save(con, tobe_id, check_id, kind, status, detail="", files_hash=None, label=None, reason=None):
    con.execute(
        """INSERT INTO export_checks (tobe_id, check_id, kind, status, detail, files_hash, label, reason,
                                      checked_at, reported_at)
           VALUES (?,?,?,?,?,?,?,?, datetime('now','localtime'), NULL)
           ON CONFLICT(tobe_id, check_id) DO UPDATE SET
             kind=excluded.kind, status=excluded.status, detail=excluded.detail, files_hash=excluded.files_hash,
             label=COALESCE(excluded.label, export_checks.label), reason=excluded.reason,
             checked_at=excluded.checked_at,
             -- 같은 OVERRIDE(같은 사유)를 재점검으로 다시 저장할 때는 '이미 알림' 표시를 지우지 않는다
             reported_at=CASE WHEN export_checks.status = excluded.status
                               AND IFNULL(export_checks.reason, '') = IFNULL(excluded.reason, '')
                              THEN export_checks.reported_at END""",
        (tobe_id, check_id, kind, status, detail[:DETAIL_MAX], files_hash, label, reason))
    con.commit()


def rows(con, tobe_id: str) -> dict[str, sqlite3.Row]:
    return {r["check_id"]: r for r in con.execute("SELECT * FROM export_checks WHERE tobe_id=?", (tobe_id,))}


# ── 페이지 파일 ────────────────────────────────────────────────────
class Page:
    _found: dict[str, list[str]] = {}

    def __init__(self, tobe_id: str):
        self.id = tobe_id
        self.root = W.tobe_root()
        rels = Page._found.get(tobe_id, [])
        self.files = {r: (self.root / r).read_text(encoding="utf-8", errors="replace") for r in rels}
        self.hashes = {r: W.sha1(t) for r, t in self.files.items()}
        self.hash = hashlib.sha1(json.dumps(sorted(self.hashes.items())).encode()).hexdigest() if rels else None

    @classmethod
    def preload(cls, ids: list[str]) -> None:
        cls._found = W.find_tobe_files(W.tobe_root(), ids, False)

    def file(self, *exts: str) -> Path | None:
        for r in self.files:
            name = r.rsplit("/", 1)[-1]
            if any(name == f"{self.id}{e}" for e in exts):
                return self.root / r
        return None


_TSX_CACHE: list[tuple[Path, str]] | None = None


def all_tsx(apps: Path) -> list[tuple[Path, str]]:
    global _TSX_CACHE
    if _TSX_CACHE is None:
        _TSX_CACHE = []
        for dp, dns, fns in os.walk(apps):
            dns[:] = [d for d in dns if d not in W.SKIP_DIRS and not d.startswith(".")]
            for fn in fns:
                if fn.endswith(".tsx"):
                    p = Path(dp) / fn
                    try:
                        _TSX_CACHE.append((p, p.read_text(encoding="utf-8", errors="ignore")))
                    except OSError:
                        pass
    return _TSX_CACHE


# ── 점검 ───────────────────────────────────────────────────────────
def chk_pipeline(con, pg: Page) -> tuple[str, str]:
    r = con.execute("SELECT phase1, phase2a, phase2b, phase2c, build FROM tracker WHERE tobe_id=?", (pg.id,)).fetchone()
    if not r:
        return "FAIL", "tracker 행 없음 — 파이프라인 기록이 없다"
    bad = [f"{k}={r[k] or '(빈값)'}" for k in r.keys() if not str(r[k] or "").startswith(("✅", "⏭"))]
    return ("FAIL", "미완료: " + ", ".join(bad)) if bad else ("PASS", " ".join(f"{k}={r[k]}" for k in r.keys()))


# 재사용(보호) SP 라서 고치지 않고 알리기만 하는 scan 줄의 표식 — sp-checker.py 의 같은 상수와 글자까지 같아야 한다
REUSE_NOTICE_MARK = "재사용 SP(GC-026 보호"
_FAIL_SEP = " / "


def _is_low(line: str) -> bool:
    return "[Low]" in line


def join_fails(fails: list[str], rest_budget: int = 1500) -> str:
    """scan FAIL 줄 → 한 줄 요약. 막는 줄(Low 가 아닌 것 — [High]·[Critical]·시그니처 세부)을 먼저, 자르지 않고 싣는다.
    그다음 재사용 SP 알림 줄(안내 문안에 써야 하므로 역시 자르지 않음), 나머지 Low 만 rest_budget 자로 자른다.
    (2026-11-21: 1500자 절단에 두 번째 High 가 가려져 '막는 항목 1종'으로 오판한 사고)"""
    block = [f for f in fails if not _is_low(f)]
    notice = [f for f in fails if _is_low(f) and REUSE_NOTICE_MARK in f]
    rest = [f for f in fails if _is_low(f) and REUSE_NOTICE_MARK not in f]
    head = _FAIL_SEP.join(block + notice)
    tail = _FAIL_SEP.join(rest)[:rest_budget]
    return head + (_FAIL_SEP if head and tail else "") + tail


def _fail_lines(detail: str) -> list[str]:
    body = detail.split(" | ", 1)[1] if " | " in detail else ""
    return [x for x in re.split(r" / (?=FAIL\s+\[)", body) if x.startswith("FAIL")]


def blocking_lines(detail: str) -> list[str]:
    """저장된 scan detail 에서 게이트를 막는 줄(Low 가 아닌 FAIL 줄) 전부."""
    return [x for x in _fail_lines(detail) if not _is_low(x)]


def reuse_notices(detail: str) -> list[str]:
    """저장된 scan detail 에서 재사용 SP 알림 줄 — 'FAIL [Low] ' 머리는 떼고 돌려준다."""
    return [re.sub(r"^FAIL\s+\[Low\]\s*", "", x) for x in _fail_lines(detail) if REUSE_NOTICE_MARK in x]


def chk_scan(con, pg: Page) -> tuple[str, str]:
    code, out = run_sh(SCAN_SH, [pg.id], 900)
    s = summary(out, "SCAN_SUMMARY")
    if not s:
        return "FAIL", f"SCAN_SUMMARY 없음 (exit {code}) {out.strip()[-300:]}"
    line = f"pass={s.get('pass')} fail={s.get('fail')} critical_high={s.get('critical_high')} low={s.get('low')}"
    fails = [l.strip() for l in out.splitlines() if re.match(r"\s*FAIL\s+\[", l)]
    if int(s.get("critical_high", 0)) > 0:
        return "FAIL", line + " | " + join_fails(fails)
    if int(s.get("fail", 0)) > 0:
        return "WARN", line + " | " + join_fails(fails)
    return "PASS", line


def chk_cs_compile(con, pg: Page) -> tuple[str, str]:
    if not pg.file("Controller.cs", "Service.cs", "Repository.cs", "Dto.cs"):
        return "NA", "C# 파일 없음 (출력전용 등)"
    code, out = run_sh(REPO / "tools" / "cs-compile-check.sh", [str(pg.root), pg.id, "300"], 420)
    s = summary(out, "CS_COMPILE_SUMMARY")
    if not s:
        return "FAIL", f"CS_COMPILE_SUMMARY 없음 (exit {code}) {out.strip()[-300:]}"
    line = " ".join(f"{k}={v}" for k, v in s.items())
    if s.get("reason") == "no-cs-files":
        return "NA", line
    ok = s.get("ran") == "1" and s.get("own_errors") == "0" and s.get("other_errors") == "0" and s.get("reason") == "ok"
    if ok:
        return "PASS", line
    own = [l.strip() for l in out.splitlines() if "error CS" in l][:5]
    return "FAIL", line + (" | " + " / ".join(own) if own else "")


def chk_tsc(con, pg: Page) -> tuple[str, str]:
    tsx = pg.file(".tsx")
    if not tsx:
        return "NA", "tsx 없음"
    client = Path(cfg("FRONTEND_CLIENT_ROOT"))
    cur, app = tsx.parent, None
    while client in cur.parents:
        if (cur / "tsconfig.json").is_file():
            app = cur.relative_to(client).as_posix()
            break
        cur = cur.parent
    if not app:
        return "FAIL", f"앱 tsconfig 미발견: {tsx}"
    code, out = run_sh(REPO / "tools" / "tsc-check.sh", [str(client), app, pg.id, "300"], 600)
    s = summary(out, "TSC_RESULT:")
    if not s:
        return "FAIL", f"TSC_RESULT 없음 (exit {code}) {out.strip()[-300:]}"
    line = " ".join(f"{k}={v}" for k, v in s.items())
    if s.get("ran") != "1":
        return "FAIL", "미검사 " + line
    if s.get("own") != "0":
        own = [l[len("OWN_ERROR "):] for l in out.splitlines() if l.startswith("OWN_ERROR ")][:5]
        return "FAIL", line + " | " + " / ".join(own)
    return "PASS", line


def chk_reach(con, pg: Page) -> tuple[str, str]:
    apps = pg.root / "80.Client" / "acme.app.client" / "apps"
    # 문자열 리터럴이 ID 로 끝나야 참조로 친다 — componentCode 'X_01' · tabPath '/A/B/X_01' · import './X_01'.
    # 주석 속 언급("VFB004_07 모달")은 연결이 아니므로 세지 않는다(VFB008→VFB004_07 오연결 사례, 2026-11-10).
    pat = re.compile(rf"""['"`][^'"`\n]*(?<![A-Za-z0-9_]){re.escape(pg.id)}['"`]""")
    refs = sorted({p.name for p, t in all_tsx(apps) if p.stem != pg.id and pat.search(t)})
    if SUB_ID.search(pg.id):
        if refs:
            return "PASS", "여는 화면: " + ", ".join(refs)
        return "FAIL", "어떤 화면도 이 서브페이지를 열지 않음 — 부모 탭/모달 연결 필요"
    reg = con.execute("SELECT register FROM tracker WHERE tobe_id=?", (pg.id,)).fetchone()
    reg = (reg["register"] if reg else "") or ""
    if reg.startswith("✅"):
        return "PASS", f"메뉴 등록 {reg}" + (f" / 참조 {', '.join(refs)}" if refs else "")
    if refs:
        return "PASS", "참조: " + ", ".join(refs)
    return "FAIL", f"메뉴 미등록({reg or '기록 없음'}) · 참조 없음"


def chk_sp_notes(con, pg: Page) -> tuple[str, str]:
    code, out = run([sys.executable, str(REPO / "tools" / "sp_revision_note.py"), "check", pg.id], 120)
    tail = " ".join(out.strip().splitlines()[-3:])
    return ("PASS", tail or "수정본 호출 없음") if code == 0 else ("FAIL", tail)


def chk_baseline(con, pg: Page) -> tuple[str, str]:
    man = W.load_manifest(pg.id)
    if not man:
        return "FAIL", f"스냅샷 없음 — python tools/baseline-capture.py {pg.id} 실행"
    base = man.get("files", {})
    diff = sorted(set(base) ^ set(pg.hashes) | {r for r in base if r in pg.hashes and base[r] != pg.hashes[r]})
    if diff:
        names = ", ".join(d.rsplit("/", 1)[-1] for d in diff)
        return "FAIL", (f"스냅샷({man.get('captured_at')}) 이후 바뀐 파일: {names} — 의도한 수정이면 "
                        f"python tools/baseline-capture.py {pg.id} --force")
    return "PASS", f"스냅샷 {man.get('captured_at')} 와 일치 ({len(base)}개)"


CHECKS = {"pipeline": chk_pipeline, "scan": chk_scan, "cs_compile": chk_cs_compile, "tsc": chk_tsc,
          "reach": chk_reach, "sp_notes": chk_sp_notes, "baseline": chk_baseline}


def effective(r: sqlite3.Row | None, pg: Page) -> str:
    """DB 행 + 현재 파일 해시 → 실효 상태"""
    if r is None:
        return "MISSING"
    if r["files_hash"] and r["files_hash"] != pg.hash:
        return "STALE"
    return r["status"]


def execute(con, pg: Page, check_id: str) -> None:
    prev = rows(con, pg.id).get(check_id)
    print(f"  … {pg.id} {LABELS[check_id]}", flush=True)
    status, detail = CHECKS[check_id](con, pg)
    fh = pg.hash if check_id in HASHED else None
    # 사람이 통과시킨(OVERRIDE) 항목은 파일이 그대로이고 결과도 여전히 실패일 때만 유지한다
    # (자동 항목 OVERRIDE 는 항상 그때의 파일 해시에 묶인다 — 파일을 고치면 다시 판단받아야 한다)
    if (status == "FAIL" and prev is not None and prev["status"] == "OVERRIDE"
            and prev["files_hash"] == pg.hash):
        save(con, pg.id, check_id, "auto", "OVERRIDE", detail, prev["files_hash"], reason=prev["reason"])
        return
    save(con, pg.id, check_id, "auto", status, detail, fh)


# ── 출력 ───────────────────────────────────────────────────────────
def report(con, pages: list[Page]) -> bool:
    ok_all = True
    for pg in pages:
        rs = rows(con, pg.id)
        print(f"\n■ {pg.id}  (파일 {len(pg.files)}개)")
        if not pg.files:
            print("  ❌ TOBE 파일 없음")
            ok_all = False
            continue
        ids = AUTO_CHECKS + sorted(k for k in rs if k.startswith("human:"))
        for cid in ids:
            r = rs.get(cid)
            st = effective(r, pg)
            label = LABELS.get(cid) or (r["label"] if r else cid)
            extra = (r["detail"] or "") if r else ""
            if st in ("OVERRIDE", "APPROVED") and r is not None:
                extra = f"사유: {r['reason']}  ({extra})" if extra else f"사유: {r['reason']}"
            if st == "STALE":
                extra = "점검 후 파일이 바뀜 — 재점검 필요"
            print(f"  {ICON.get(st, '?')} {st:<8} {label:<22} {extra[:220]}")
            if cid == "scan" and r is not None and st in ("FAIL", "OVERRIDE"):
                for b in blocking_lines(r["detail"] or ""):       # 막는 줄은 한 줄씩, 자르지 않고
                    print(f"      ⛔ {b}")
            if st not in OK:
                ok_all = False
    return ok_all


# ── 명령 ───────────────────────────────────────────────────────────
def load_pages(ids: list[str]) -> list[Page]:
    ids = [i.upper() for i in ids]
    Page.preload(ids)
    return [Page(i) for i in ids]


def cmd_run(args) -> int:
    con = connect()
    only = [c.strip() for c in args.only.split(",")] if args.only else AUTO_CHECKS
    pages = load_pages(args.ids)
    for pg in pages:
        if pg.files:
            for c in only:
                execute(con, pg, c)
    return 0 if report(con, pages) else 1


def cmd_gate(args) -> int:
    con = connect()
    pages = load_pages(args.ids)
    if args.run:
        for pg in pages:
            if not pg.files:
                continue
            rs = rows(con, pg.id)
            for c in AUTO_CHECKS:
                st = effective(rs.get(c), pg)
                # 빠른 항목은 매번, 느린 항목은 결과가 없거나 파일이 바뀌었을 때만
                if c not in HASHED or st in ("MISSING", "STALE"):
                    execute(con, pg, c)
    ok = report(con, pages)
    print("\nCHECKLIST_GATE " + ("PASS" if ok else "FAIL") + " ids=" + ",".join(p.id for p in pages))
    if not ok:
        print("→ 실패 항목을 고친 뒤 다시 실행하세요. 사람이 판단해 통과시킬 때만 "
              "override(사유 필수) 또는 export-migration.ps1 -Force -Reason \"…\"")
    return 0 if ok else 1


def cmd_status(args) -> int:
    con = connect()
    return 0 if report(con, load_pages(args.ids)) else 1


def cmd_override(args) -> int:
    if not args.reason.strip():
        sys.exit("--reason 필수")
    con = connect()
    pg = load_pages([args.id])[0]
    r = rows(con, pg.id).get(args.check)
    if args.check.startswith("human:"):
        sys.exit("human 항목은 approve 를 쓰세요")
    if args.check not in CHECKS:
        sys.exit(f"알 수 없는 항목: {args.check} ({', '.join(CHECKS)})")
    save(con, pg.id, args.check, "auto", "OVERRIDE", (r["detail"] if r else "") or "",
         pg.hash, reason=args.reason.strip())
    print(f"⚠️ {pg.id} {LABELS[args.check]} → OVERRIDE ({args.reason.strip()})")
    return 0


def cmd_override_failing(args) -> int:
    if not args.reason.strip():
        sys.exit("--reason 필수")
    con = connect()
    for pg in load_pages(args.ids):
        rs = rows(con, pg.id)
        for c in AUTO_CHECKS:
            r = rs.get(c)
            if effective(r, pg) not in OK:
                save(con, pg.id, c, "auto", "OVERRIDE", (r["detail"] if r else "점검 결과 없음") or "",
                     pg.hash, reason=args.reason.strip())
                print(f"⚠️ {pg.id} {LABELS[c]} → OVERRIDE")
        # 대기 중인 사람 확인 항목도 같은 사유로 남겨 Teams 본문 [확인 필요] 에 실리게 한다
        for c, r in rs.items():
            if c.startswith("human:") and r["status"] == "PENDING":
                save(con, pg.id, c, "human", "OVERRIDE", r["detail"] or "", None, r["label"], args.reason.strip())
                print(f"⚠️ {pg.id} {r['label']} → OVERRIDE")
    return 0


def cmd_ask(args) -> int:
    con = connect()
    tid = args.id.upper()
    n = 1 + max([int(k.split(":")[1]) for k in rows(con, tid) if k.startswith("human:")] or [0])
    save(con, tid, f"human:{n}", "human", "PENDING", "", None, label=args.label.strip())
    print(f"⏳ {tid} human:{n} — {args.label.strip()} (approve 로만 통과)")
    return 0


def cmd_approve(args) -> int:
    if not args.reason.strip():
        sys.exit("--reason 필수")
    con = connect()
    tid = args.id.upper()
    r = rows(con, tid).get(args.check)
    if not r or r["kind"] != "human":
        sys.exit(f"{tid} 에 사람 확인 항목 {args.check} 가 없습니다 (status 로 확인)")
    save(con, tid, args.check, "human", "APPROVED", r["detail"] or "", None, r["label"], args.reason.strip())
    print(f"🙋 {tid} {args.check} — {r['label']} → APPROVED")
    return 0


def _id_filter(ids: list[str]) -> tuple[str, list[str]]:
    """페이지 ID 와 그 서브페이지(ID_NN) — ZIP 이름에는 부모 ID 만 있으므로 서브페이지까지 함께 잡는다."""
    ids = [i.upper() for i in ids]
    cond = " OR ".join("(tobe_id = ? OR tobe_id GLOB ?)" for _ in ids)
    args = [x for i in ids for x in (i, f"{i}_[0-9][0-9]")]
    return f"({cond})", args


def pending_overrides(con, ids: list[str]) -> list[sqlite3.Row]:
    if not ids:
        return []
    where, args = _id_filter(ids)
    # OVERRIDE(사람이 통과시킨 미통과 항목) + 재사용 SP 알림 줄이 든 scan 행(막지는 않지만 받는 쪽에 알릴 것)
    q = (f"SELECT * FROM export_checks WHERE reported_at IS NULL AND {where} "
         "AND (status='OVERRIDE' OR (check_id='scan' AND instr(IFNULL(detail,''), ?) > 0)) "
         "ORDER BY tobe_id, check_id")
    return con.execute(q, args + [REUSE_NOTICE_MARK]).fetchall()


def build_message(rs: list[sqlite3.Row]) -> str:
    if not rs:
        return ""
    lines: list[str] = []
    ov = [r for r in rs if r["status"] == "OVERRIDE"]
    if ov:
        lines.append("[확인 필요 — 점검 미통과 상태로 전달]")
        lines += [f"- {r['tobe_id']} {LABELS.get(r['check_id']) or r['label'] or r['check_id']}: {r['reason']}" for r in ov]
    # 재사용 SP 알림 — 같은 SP 를 여러 페이지가 부르면 한 줄로 묶는다
    seen: dict[str, list[str]] = {}
    for r in rs:
        if r["check_id"] == "scan":
            for n in reuse_notices(r["detail"] or ""):
                seen.setdefault(n, []).append(r["tobe_id"])
    if seen:
        if lines:
            lines.append("")
        lines.append("[알림 — 기존(재사용) SP, 수정하지 않고 전달]")
        lines += [f"- {', '.join(ids)}: {n}" for n, ids in seen.items()]
    return "\n".join(lines)


def cmd_pending(args) -> int:
    con = connect()
    rs = pending_overrides(con, args.ids)
    if args.json:
        print(json.dumps({"rows": [dict(r) for r in rs], "message": build_message(rs)}, ensure_ascii=False))
    else:
        print(build_message(rs) or "미보고 OVERRIDE 없음")
    return 0


def cmd_mark_con(con, ids: list[str]) -> None:
    where, args = _id_filter(ids)
    con.execute("UPDATE export_checks SET reported_at=datetime('now','localtime') "
                f"WHERE reported_at IS NULL AND {where} "
                "AND (status='OVERRIDE' OR (check_id='scan' AND instr(IFNULL(detail,''), ?) > 0))",
                args + [REUSE_NOTICE_MARK])
    con.commit()


def cmd_mark(ids: list[str], via: str = "teams") -> int:
    cmd_mark_con(connect(), ids)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run"); p.add_argument("ids", nargs="+"); p.add_argument("--only", default="")
    p = sub.add_parser("gate"); p.add_argument("ids", nargs="+"); p.add_argument("--run", action="store_true")
    p = sub.add_parser("status"); p.add_argument("ids", nargs="+")
    p = sub.add_parser("override"); p.add_argument("id"); p.add_argument("check"); p.add_argument("--reason", required=True)
    p = sub.add_parser("override-failing"); p.add_argument("ids", nargs="+"); p.add_argument("--reason", required=True)
    p = sub.add_parser("ask"); p.add_argument("id"); p.add_argument("--label", required=True)
    p = sub.add_parser("approve"); p.add_argument("id"); p.add_argument("check"); p.add_argument("--reason", required=True)
    p = sub.add_parser("pending-overrides"); p.add_argument("ids", nargs="*"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("mark-reported"); p.add_argument("ids", nargs="+")
    a = ap.parse_args()
    return {"run": cmd_run, "gate": cmd_gate, "status": cmd_status, "override": cmd_override,
            "override-failing": cmd_override_failing, "ask": cmd_ask, "approve": cmd_approve,
            "pending-overrides": cmd_pending, "mark-reported": lambda x: cmd_mark(x.ids)}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
