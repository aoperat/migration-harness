"""생성 원본(baseline) ↔ 작업자 최종본 대조 — 공통 모듈.

baseline-capture.py / worker-diff.py / tobe-sync.ps1 이 함께 쓴다.
DB 접속 정보는 sp-checker.py 의 DB_CONFIG 를 그대로 불러 쓴다(비밀번호를 새 파일에 복사하지 않는다).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
DB_PATH = REPO / "state" / "migration.db"
BASE_ROOT = REPO / "state" / "baselines"
DIFF_ROOT = REPO / "state" / "worker-diffs"
CONFIG_MD = REPO / ".claude" / "commands" / "migrate-asis" / "config.md"

SKIP_DIRS = {"node_modules", ".git", "bin", "obj", "dist", ".vs", ".vite", "build", "coverage", ".turbo"}
CODE_EXT = {".cs", ".ts", ".tsx"}
SUFFIXES = ("Controller", "Service", "Repository", "Dto")

# TOBE 소스의 SP 호출 문자열 (sp-retrofit.py 와 동일 규칙)
SP_REF = re.compile(r'"(?:\[?(?:appdb1|dbo)\]?\.)?\[?(차세대_[^"\[\]\r\n]+?)\]?"')
# SP 본문(주석·문자열 마스킹 후)에서 테이블 후보
TABLE_REF = re.compile(
    r"\b(?:from|join|into|update|delete\s+from|merge\s+into|merge)\s+"
    r"(?:\[?\w+\]?\.){0,2}\[?([A-Za-z_][\w$]*)\]?",
    re.IGNORECASE,
)


def now() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


# ── 설정 ───────────────────────────────────────────────────────────
def tobe_root() -> Path:
    if os.environ.get("WD_TOBE_ROOT"):          # 시험용 덮어쓰기 (임시 복제본 등)
        return Path(os.environ["WD_TOBE_ROOT"])
    text = CONFIG_MD.read_text(encoding="utf-8")
    m = re.search(r"\|\s*TOBE_ROOT\s*\|\s*(.+?)\s*\|", text)
    if not m:
        sys.exit("config.md 에서 TOBE_ROOT 를 찾을 수 없습니다")
    return Path(m.group(1).strip())


# ── 파일 탐색 ──────────────────────────────────────────────────────
def page_of(filename: str) -> str:
    """VFE003_01Controller.cs → VFE003_01, VFE003.tsx → VFE003"""
    stem = filename.split(".")[0]
    for s in SUFFIXES:
        if stem.endswith(s) and len(stem) > len(s):
            return stem[: -len(s)]
    return stem


def id_pattern(page_id: str, with_subpages: bool) -> re.Pattern:
    sub = r"(?:_\d+)?" if with_subpages else ""
    return re.compile(rf"^{re.escape(page_id)}{sub}(?:{'|'.join(SUFFIXES)})?$")


def find_tobe_files(root: Path, page_ids: list[str], with_subpages: bool) -> dict[str, list[str]]:
    """작업 트리에서 페이지 파일 찾기 → {page: [상대경로(/)]}"""
    pats = [id_pattern(p, with_subpages) for p in page_ids]
    found: dict[str, list[str]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in filenames:
            ext = os.path.splitext(fn)[1]
            if ext not in CODE_EXT:
                continue
            stem = fn.split(".")[0]
            if any(p.match(stem) for p in pats):
                rel = os.path.relpath(os.path.join(dirpath, fn), root).replace("\\", "/")
                found.setdefault(page_of(fn), []).append(rel)
    return {k: sorted(v) for k, v in found.items()}


# ── 정규화 ─────────────────────────────────────────────────────────
def norm(text: str) -> str:
    if text.startswith("﻿"):
        text = text[1:]
    return "\n".join(l.rstrip() for l in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")).rstrip("\n") + "\n"


def sha1(text: str) -> str:
    return hashlib.sha1(norm(text).encode("utf-8")).hexdigest()


def strip_ts_header_detail(text: str, basename: str) -> str:
    """export-migration.ps1 Remove-TsHeaderDetail 와 같은 규칙.
    작업자는 익스포트 ZIP(헤더 상세부 제거본)을 받아 시작하므로, 대조 시 양쪽에 똑같이 적용해 익스포트 흔적을 지운다."""
    lines = text.replace("\r\n", "\n").split("\n")
    start = next((i for i, l in enumerate(lines[:200]) if re.match(r"^\s*/\*", l)), -1)
    if start < 0 or start + 1 >= len(lines):
        return text
    if not re.match(r"^\s*\*\s*" + re.escape(basename) + r"\b", lines[start + 1]):
        return text
    end = next((j for j in range(start + 1, len(lines)) if "*/" in lines[j]), -1)
    if end < 0:
        return text
    cut = next((j for j in range(start + 2, end) if re.match(r"^\s*\*\s*$", lines[j])), -1)
    if cut < 0:
        return text
    return "\n".join(lines[:cut] + lines[end:])


_PRETTIER_CACHE: dict[str, str] = {}


def prettier(text: str, filename: str) -> str:
    """TOBE 클라이언트의 Prettier(.prettierrc.js)로 서식 통일 — 작업자 저장 시 자동 서식과 같은 결과를 만들어
    import 줄바꿈·따옴표 같은 서식 차이를 대조에서 뺀다. Prettier 가 없거나 구문 오류면 원문 그대로."""
    key = hashlib.sha1((filename + "\0" + text).encode("utf-8")).hexdigest()
    if key in _PRETTIER_CACHE:
        return _PRETTIER_CACHE[key]
    client = tobe_root() / "80.Client" / "acme.app.client"
    cli = client / "node_modules" / "prettier" / "bin" / "prettier.cjs"
    out = text
    if cli.exists():
        p = subprocess.run(["node", str(cli), "--log-level", "silent", "--stdin-filepath", filename],
                           input=text.encode("utf-8"), capture_output=True, cwd=str(client))
        if p.returncode == 0 and p.stdout:
            out = p.stdout.decode("utf-8", "replace")
    _PRETTIER_CACHE[key] = out
    return out


def comparable(text: str, relpath: str) -> str:
    base = os.path.basename(relpath)
    if base.endswith((".ts", ".tsx")):
        text = strip_ts_header_detail(text.replace("\r\n", "\n"), base.split(".")[0])
        text = prettier(text, base)
    return norm(text)


# ── SQL 파싱 ───────────────────────────────────────────────────────
def mask_sql(sql: str) -> str:
    """주석·문자열을 같은 길이로 덮는다 (sp-retrofit.mask 와 동일)."""
    out = list(sql); i = 0; n = len(sql)
    while i < n:
        if sql.startswith("/*", i):
            j = sql.find("*/", i + 2); j = n if j < 0 else j + 2
            for k in range(i, j):
                if out[k] != "\n": out[k] = " "
            i = j
        elif sql.startswith("--", i):
            j = sql.find("\n", i); j = n if j < 0 else j
            for k in range(i, j): out[k] = " "
            i = j
        elif sql[i] == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'" and j + 1 < n and sql[j + 1] == "'": j += 2; continue
                if sql[j] == "'": break
                j += 1
            for k in range(i + 1, min(j, n)):
                if out[k] != "\n": out[k] = "x"
            i = j + 1
        else:
            i += 1
    return "".join(out)


def sp_refs_in_code(texts: list[str]) -> list[str]:
    names: set[str] = set()
    for t in texts:
        names.update(m.group(1).strip() for m in SP_REF.finditer(t))
    return sorted(names)


def table_candidates(sql: str) -> set[str]:
    return {m.group(1).lower() for m in TABLE_REF.finditer(mask_sql(sql))}


def header_history(sql: str) -> list[str]:
    """SP 머리 주석의 수정일자·수정자·수정이력 줄"""
    head = sql[: sql.lower().find("procedure")] if "procedure" in sql.lower() else sql[:2000]
    return [l.strip() for l in head.splitlines()
            if re.search(r"수\s*정|/표준보정/|^\s*--\s*\d{4}[.\-]\d{2}[.\-]\d{2}", l) and l.strip()]


def header_modifier(sql: str) -> str:
    # 콜론 뒤 공백은 줄 안에서만 — 빈 칸일 때 다음 줄('-- 수정이력 :')을 수정자로 읽지 않도록
    m = re.search(r"수[ \t]*정[ \t]*자[ \t]*:[ \t]*([^\r\n]*)", sql[:3000])
    v = m.group(1).strip() if m else ""
    return "" if v.startswith("--") else v


# ── MSSQL ──────────────────────────────────────────────────────────
_DB = None


def mssql():
    """sp-checker.py 의 DB_CONFIG 로 접속. 실패하면 None (호출자가 '미캡처' 로 기록)."""
    global _DB
    if _DB is not None:
        return _DB or None
    try:
        import pymssql  # noqa
        spec = importlib.util.spec_from_file_location("spc_cfg", HERE / "sp-checker.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cfg = dict(mod.DB_CONFIG)
        cfg["login_timeout"] = 8
        _DB = pymssql.connect(**cfg)
    except Exception as e:  # VPN 꺼짐 등
        print(f"  ⚠️ MSSQL 접속 실패 — SP·테이블은 건너뜀 ({type(e).__name__}: {str(e)[:120]})")
        _DB = False
    return _DB or None


def sp_definitions(names: list[str]) -> dict[str, dict]:
    db = mssql()
    if not db or not names:
        return {}
    cur = db.cursor(as_dict=True)
    out = {}
    for n in names:
        cur.execute(
            "select OBJECT_DEFINITION(p.object_id) as body, convert(varchar(19), p.create_date, 120) as created,"
            " convert(varchar(19), p.modify_date, 120) as modified"
            " from sys.procedures p join sys.schemas s on s.schema_id = p.schema_id"
            " where p.name = %s and s.name = 'appdb1'", (n,))
        r = cur.fetchone()
        if r and r["body"]:
            out[n] = {"body": r["body"], "created": r["created"], "modified": r["modified"]}
    return out


def table_schemas(names: set[str]) -> dict[str, dict]:
    db = mssql()
    if not db or not names:
        return {}
    cur = db.cursor(as_dict=True)
    lst = sorted(names)
    out: dict[str, dict] = {}
    for i in range(0, len(lst), 200):
        chunk = lst[i:i + 200]
        ph = ",".join(["%s"] * len(chunk))
        cur.execute(
            "select lower(t.name) as tbl, convert(varchar(19), t.create_date, 120) as created,"
            " convert(varchar(19), t.modify_date, 120) as modified, c.column_id, c.name as col, ty.name as type,"
            " c.max_length, c.precision, c.scale, c.is_nullable"
            " from sys.tables t join sys.columns c on c.object_id = t.object_id"
            " join sys.types ty on ty.user_type_id = c.user_type_id"
            f" where lower(t.name) in ({ph}) order by t.name, c.column_id", tuple(chunk))
        for r in cur.fetchall():
            t = out.setdefault(r["tbl"], {"created": r["created"], "modified": r["modified"], "columns": []})
            t["columns"].append({"name": r["col"], "type": r["type"], "max_length": r["max_length"],
                                 "precision": r["precision"], "scale": r["scale"], "nullable": bool(r["is_nullable"])})
    return out


# ── git (TOBE) ─────────────────────────────────────────────────────
def git(root: Path, *args: str, check: bool = True) -> str:
    p = subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=false", *args],
                       capture_output=True)
    if check and p.returncode != 0:
        raise RuntimeError(p.stderr.decode("utf-8", "replace").strip())
    return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else ""


def upstream(root: Path) -> str:
    ref = git(root, "rev-parse", "--abbrev-ref", "@{u}", check=False).strip()
    return ref or "origin/dev"


def show(root: Path, ref: str, path: str) -> str | None:
    p = subprocess.run(["git", "-C", str(root), "show", f"{ref}:{path}"], capture_output=True)
    return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else None


_FIRST_ADD: dict[tuple, dict[str, str]] = {}


def first_add_commit(root: Path, ref: str, path: str) -> str | None:
    """경로가 처음 추가된 커밋. 전체 이력을 한 번만 읽어 캐시한다 (파일마다 git log 를 돌리면 수십 분)."""
    key = (str(root), ref)
    if key not in _FIRST_ADD:
        m: dict[str, str] = {}
        out = git(root, "log", ref, "--diff-filter=A", "--name-only", "--format=@@%H", "--reverse", check=False)
        sha = None
        for l in out.splitlines():
            if l.startswith("@@"):
                sha = l[2:]
            elif l and sha and l not in m:
                m[l] = sha
        _FIRST_ADD[key] = m
    return _FIRST_ADD[key].get(path)


def commits_for(root: Path, ref: str, path: str) -> list[str]:
    out = git(root, "log", ref, "--format=%h|%an|%ad|%s", "--date=short", "--", path, check=False)
    return [l for l in out.splitlines() if l.strip()]


# ── SQLite ─────────────────────────────────────────────────────────
def sqlite():
    con = sqlite3.connect(DB_PATH)
    have = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    if not {"gen_baselines", "worker_changes"} <= have:
        con.executescript((HERE / "db-migrate-005-worker-changes.sql").read_text(encoding="utf-8"))
    # gen_baselines 는 dump 에서 빠진다(db-dump.sh) — 비어 있으면 manifest 파일로 재구성
    if con.execute("select count(*) from gen_baselines").fetchone()[0] == 0:
        reindex(con)
    return con


def reindex(con) -> int:
    rows = []
    for m in BASE_ROOT.glob("*/manifest.json") if BASE_ROOT.exists() else []:
        man = json.loads(m.read_text(encoding="utf-8"))
        pg, src, at = man["tobe_id"], man["source"], man["captured_at"]
        rows += [(pg, "file", r, src, man["source_ref"], s, at) for r, s in man["files"].items()]
        rows += [(pg, "sp", n, src, v["modified"], v["sha1"], at) for n, v in man.get("sps", {}).items()]
        rows += [(pg, "table", n, src, v["modified"], None, at) for n, v in man.get("tables", {}).items()]
    con.execute("delete from gen_baselines")
    con.executemany("insert or replace into gen_baselines values (?,?,?,?,?,?,?)", rows)
    con.commit()
    return len(rows)


def load_manifest(page: str) -> dict | None:
    p = BASE_ROOT / page / "manifest.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
