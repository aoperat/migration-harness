#!/usr/bin/env python3
"""sp-viewer.py — 페이지-SP-Table 조회 웹 UI

실행:
    pip install fastapi "uvicorn[standard]"
    python tools/sp-viewer.py

접속:
    http://localhost:5380  (브라우저 자동 열림)
"""
from __future__ import annotations

import io
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

# ── 의존성 확인 ───────────────────────────────────────────────────────────────
try:
    import uvicorn
    from fastapi import FastAPI, HTTPException
    from fastapi.responses import HTMLResponse
    from pydantic import BaseModel
except ImportError:
    print(
        "[sp-viewer] fastapi / uvicorn 이 없습니다.\n"
        '    pip install fastapi "uvicorn[standard]"\n'
        "설치 후 다시 실행하세요.",
        file=sys.stderr,
    )
    sys.exit(1)

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_DB = REPO_ROOT / "state" / "migration.db"
PORT = 5380


# ── DB 헬퍼 ───────────────────────────────────────────────────────────────────
@contextmanager
def _db() -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(str(DEFAULT_DB))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


# ── MSSQL 실시간 조회 (pyodbc + .db-config.json 선택적) ───────────────────────
_DB_CONFIG_PATH = REPO_ROOT / "tools" / ".db-config.json"

_SP_EXISTS_CACHE_TTL = 120  # 2분
_sp_exists_set: set[str] | None = None
_sp_exists_at: float = 0.0


def _get_mssql_conn_str() -> str | None:
    if not _DB_CONFIG_PATH.exists():
        return None
    try:
        import json as _json
        cfg = _json.loads(_DB_CONFIG_PATH.read_text(encoding="utf-8"))
        conn_str = cfg.get("ConnectionString", "")
        return conn_str if conn_str and "your_id" not in conn_str else None
    except Exception:
        return None


def _get_existing_sp_names() -> set[str] | None:
    """sys.procedures에서 차세대_ 프로시저명 세트 반환. 2분 TTL. 연결 불가 시 None."""
    global _sp_exists_set, _sp_exists_at
    if _sp_exists_set is not None and time.monotonic() - _sp_exists_at < _SP_EXISTS_CACHE_TTL:
        return _sp_exists_set
    conn_str = _get_mssql_conn_str()
    if not conn_str:
        return None
    try:
        import pyodbc as _pyodbc
        with _pyodbc.connect(conn_str, timeout=8) as mc:
            rows = mc.execute(
                "SELECT name FROM sys.procedures WHERE name LIKE N'차세대_%'"
            ).fetchall()
        _sp_exists_set = {r[0] for r in rows}
        _sp_exists_at = time.monotonic()
        return _sp_exists_set
    except Exception as _e:
        print(f"[sp-viewer] sp-exists fetch error: {_e!r}", file=sys.stderr, flush=True)
        return None


def _sp_name_to_proc_name(sp_name: str) -> str:
    """'[appdb1].[차세대_...]' → '차세대_...'"""
    return sp_name.split(".")[-1].strip("[]")


def _fetch_live_sp(sp_name: str) -> str | None:
    """캐시 없는 SP를 MSSQL에서 직접 조회. .db-config.json 없거나 pyodbc 미설치면 None."""
    if not _DB_CONFIG_PATH.exists():
        return None
    try:
        import json as _json
        import pyodbc as _pyodbc
    except ImportError:
        return None
    try:
        cfg = _json.loads(_DB_CONFIG_PATH.read_text(encoding="utf-8"))
        conn_str = cfg.get("ConnectionString", "")
        if not conn_str or "your_id" in conn_str:
            return None
        sp_lit = sp_name.replace("'", "''")
        sql = f"SELECT OBJECT_DEFINITION(OBJECT_ID(N'{sp_lit}')) AS definition"
        with _pyodbc.connect(conn_str, timeout=8) as mconn:
            row = mconn.execute(sql).fetchone()
        return row[0] if row and row[0] else None
    except Exception as _e:
        print(f"[sp-viewer] live fetch error: {_e!r}", file=sys.stderr, flush=True)
        return None


# ── FastAPI ───────────────────────────────────────────────────────────────────
app = FastAPI(docs_url=None, redoc_url=None)


@app.get("/api/pages")
def api_pages():
    with _db() as conn:
        rows = conn.execute(
            """
            SELECT t.tobe_id, t.asis_id, t.menu_name,
                   COUNT(m.sp_role) AS sp_count,
                   GROUP_CONCAT(m.sp_name) AS sp_names
              FROM tracker t
              LEFT JOIN page_sp_mapping m ON t.tobe_id = m.tobe_id
             GROUP BY t.tobe_id
             ORDER BY t.tobe_id
            """
        ).fetchall()

    existing = _get_existing_sp_names()
    result = []
    for r in rows:
        d = dict(r)
        sp_names_raw: str = d.pop("sp_names") or ""
        if not sp_names_raw:
            d["created_count"] = 0
        elif existing is not None:
            sp_names = sp_names_raw.split(",")
            d["created_count"] = sum(
                1 for n in sp_names if _sp_name_to_proc_name(n) in existing
            )
        else:
            d["created_count"] = None
        result.append(d)
    return result


@app.get("/api/pages/{tobe_id}/sps")
def api_page_sps(tobe_id: str):
    with _db() as conn:
        rows = conn.execute(
            """
            SELECT sp_role, sp_name, db_name, call_type, method_name,
                   cache_file, last_cached_at
              FROM page_sp_mapping
             WHERE tobe_id = ?
             ORDER BY sp_role
            """,
            (tobe_id,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/pages/{tobe_id}/sps/{sp_role:path}/content")
def api_sp_content(tobe_id: str, sp_role: str):
    with _db() as conn:
        row = conn.execute(
            "SELECT sp_name, cache_file FROM page_sp_mapping WHERE tobe_id=? AND sp_role=?",
            (tobe_id, sp_role),
        ).fetchone()

    if not row:
        raise HTTPException(404, detail={"error": "sp_not_found"})

    sp_name: str = row["sp_name"]
    cache_file: str | None = row["cache_file"]

    # 1. MSSQL 실시간 우선 — 항상 최신 본문
    live_body = _fetch_live_sp(sp_name)
    if live_body:
        return {"sp_role": sp_role, "sp_name": sp_name, "content": live_body, "source": "live"}

    # 2. 로컬 캐시 fallback (MSSQL 연결 불가 시)
    if cache_file:
        cache_path = REPO_ROOT / cache_file
        if cache_path.exists():
            return {
                "sp_role": sp_role,
                "sp_name": sp_name,
                "content": cache_path.read_text(encoding="utf-8", errors="replace"),
                "source": "cache",
            }

    # 3. 조회 불가 — SQL 힌트 제공
    sp_lit = sp_name.replace("'", "''")
    raise HTTPException(
        404,
        detail={
            "error": "no_cache",
            "sp_name": sp_name,
            "live_sql": f"SELECT OBJECT_DEFINITION(OBJECT_ID(N'{sp_lit}')) AS definition;",
        },
    )


@app.get("/api/pages/{tobe_id}/tables")
def api_page_tables(tobe_id: str):
    with _db() as conn:
        rows = conn.execute(
            """
            SELECT table_name, access_type, via_sp_roles
              FROM page_table_mapping
             WHERE tobe_id = ?
             ORDER BY table_name
            """,
            (tobe_id,),
        ).fetchall()
    return [dict(r) for r in rows]


# ── Scan ──────────────────────────────────────────────────────────────────────
_SCAN_SCRIPT = SCRIPT_DIR / "scan-page-sp-tables.py"


class _ScanReq(BaseModel):
    tobe_id: str | None = None


@app.post("/api/scan")
def api_scan(req: _ScanReq):
    cmd = [sys.executable, str(_SCAN_SCRIPT)]
    if req.tobe_id:
        cmd += ["--only", req.tobe_id]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=180,
            encoding="utf-8",
            errors="replace",
        )
        return {
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    except subprocess.TimeoutExpired:
        return {"returncode": -1, "stdout": "", "stderr": "타임아웃 (180초 초과)"}
    except Exception as exc:
        return {"returncode": -1, "stdout": "", "stderr": str(exc)}


# ── HTML (Bootstrap 5 + Alpine.js + highlight.js, CDN) ───────────────────────
HTML_CONTENT = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SP Viewer</title>
<link rel="stylesheet"
  href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css">
<link rel="stylesheet"
  href="https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/styles/github.min.css">
<script src="https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/highlight.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/languages/sql.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/alpinejs@3.14.1/dist/cdn.min.js"></script>
<style>
  body   { height:100vh; overflow:hidden; font-size:.875rem; }
  .panel { height:calc(100vh - 50px); overflow-y:auto; border-right:1px solid #dee2e6; }
  .panel-right { border-right:none; }
  .page-item { cursor:pointer; padding:.3rem .75rem; border-radius:4px; line-height:1.35; }
  .page-item:hover  { background:#f0f4ff; }
  .page-item.active { background:#dde7ff; }
  .sp-item  { cursor:pointer; padding:.25rem .75rem; border-radius:4px; line-height:1.3; }
  .sp-item:hover  { background:#f8f9fa; }
  .sp-item.active { background:#e9ecef; }
  .dot-ok  { color:#198754; font-size:.65rem; }
  .dot-no  { color:#ced4da; font-size:.65rem; }
  pre      { margin:0; }
  pre code.hljs { border-radius:6px; font-size:.78rem; }
  .live-box { background:#fff8e1; border:1px solid #ffe082; border-radius:6px; padding:.75rem 1rem; }
  .sp-small { font-size:.7rem; color:#6c757d; font-family:monospace; white-space:nowrap;
              overflow:hidden; text-overflow:ellipsis; }
  .hdr { background:#1e293b; color:#f1f5f9; height:50px; }
  .sec-title { font-size:.68rem; color:#94a3b8; font-weight:600; text-transform:uppercase;
               letter-spacing:.04em; padding:.6rem .75rem .2rem; }
  .tbl-chip  { font-size:.7rem; background:#e2e8f0; color:#334155;
               border-radius:3px; padding:1px 5px; display:inline-block; margin:1px; }
</style>
</head>
<body x-data="spViewer()" x-init="init()">

<!-- 헤더 -->
<div class="d-flex align-items-center px-3 hdr">
  <span class="fw-semibold me-3">SP Viewer</span>
  <span class="text-secondary small" x-text="`페이지 ${pages.length}개`"></span>
  <span class="text-secondary small ms-3"
        x-show="pages.length"
        x-text="pages[0]?.created_count !== null ? `SP 매핑 ${pages.reduce((s,p)=>s+p.sp_count,0)}건 / 생성 ${pages.reduce((s,p)=>s+(p.created_count||0),0)}건` : `SP 매핑 ${pages.reduce((s,p)=>s+p.sp_count,0)}건`">
  </span>
  <button class="btn btn-sm btn-outline-light ms-auto" style="font-size:.75rem"
          @click="scan(null)" :disabled="scanning">
    <span x-show="scanning" class="spinner-border spinner-border-sm me-1" style="width:.8rem;height:.8rem"></span>
    <span x-text="scanning ? '스캔 중...' : 'Scan All'"></span>
  </button>
</div>

<!-- 3패널 -->
<div class="container-fluid p-0" style="height:calc(100vh - 50px)">
  <div class="row g-0 h-100">

    <!-- 패널 1: 페이지 목록 -->
    <div class="col-3 panel">
      <div class="p-2 border-bottom">
        <input type="text" class="form-control form-control-sm"
               placeholder="검색 (ID / 메뉴명)..."
               x-model="pageSearch">
      </div>
      <template x-for="p in filteredPages" :key="p.tobe_id">
        <div class="page-item"
             :class="{ active: selectedPage && selectedPage.tobe_id === p.tobe_id }"
             @click="selectPage(p)">
          <div class="d-flex justify-content-between align-items-center">
            <span class="fw-medium" x-text="p.tobe_id"></span>
            <span class="badge rounded-pill"
                  style="font-size:.65rem"
                  :class="p.created_count !== null
                    ? (p.created_count === p.sp_count && p.sp_count > 0
                        ? 'bg-success bg-opacity-10 text-success'
                        : (p.created_count > 0 ? 'bg-warning bg-opacity-25 text-warning-emphasis' : 'bg-light text-secondary'))
                    : 'bg-light text-secondary'"
                  x-text="p.created_count !== null ? `${p.created_count}/${p.sp_count}` : `?/${p.sp_count}`"></span>
          </div>
          <div class="sp-small" x-text="p.menu_name || p.asis_id || ''"></div>
        </div>
      </template>
      <div x-show="filteredPages.length === 0" class="text-muted text-center py-4 small">
        결과 없음
      </div>
    </div>

    <!-- 패널 2: SP / Table 목록 -->
    <div class="col-3 panel">
      <template x-if="!selectedPage">
        <div class="text-muted text-center py-5 small pt-5 mt-3">
          ← 페이지를 선택하세요
        </div>
      </template>
      <template x-if="selectedPage">
        <div>
          <div class="px-3 py-2 border-bottom d-flex align-items-center">
            <div style="min-width:0;flex:1">
              <div class="fw-semibold" x-text="selectedPage.tobe_id"></div>
              <div class="sp-small" x-text="selectedPage.menu_name || selectedPage.asis_id || '(메뉴명 없음)'"></div>
            </div>
            <button class="btn btn-outline-primary flex-shrink-0"
                    style="font-size:.68rem;padding:2px 8px"
                    @click="scan(selectedPage.tobe_id)" :disabled="scanning">
              <span x-show="scanning" class="spinner-border spinner-border-sm" style="width:.7rem;height:.7rem"></span>
              <span x-show="!scanning">Scan</span>
            </button>
          </div>

          <div class="sec-title" x-text="`SP (${sps.length})`"></div>
          <template x-if="sps.length === 0">
            <div class="text-muted small px-3 py-1">
              SP 없음 — 상단 Scan 버튼을 클릭하세요
            </div>
          </template>
          <template x-for="sp in sps" :key="sp.sp_role">
            <div class="sp-item"
                 :class="{ active: selectedSp && selectedSp.sp_role === sp.sp_role }"
                 @click="selectSp(sp)">
              <div class="d-flex align-items-center gap-1">
                <span :class="sp.cache_file ? 'dot-ok' : 'dot-no'">&#9679;</span>
                <span x-text="sp.sp_role"></span>
                <span class="text-muted" style="font-size:.68rem;margin-left:auto"
                      x-text="sp.call_type || ''"></span>
              </div>
              <div class="sp-small ps-2" x-text="sp.sp_name"></div>
            </div>
          </template>

          <div class="sec-title mt-1" x-text="`Table (${tables.length})`"></div>
          <template x-if="tables.length === 0">
            <div class="text-muted small px-3 py-1">
              미수집 (SP 본문 파싱 후 채워짐)
            </div>
          </template>
          <div class="px-3 pb-2">
            <template x-for="t in tables" :key="t.table_name">
              <span class="tbl-chip" x-text="t.table_name"></span>
            </template>
          </div>
        </div>
      </template>
    </div>

    <!-- 패널 3: SP 본문 -->
    <div class="col-6 panel-right panel">
      <!-- 빈 상태 -->
      <template x-if="!selectedSp">
        <div class="text-muted text-center py-5 small mt-3">
          ← SP를 선택하면 본문이 표시됩니다
        </div>
      </template>

      <!-- 오류 상태 -->
      <template x-if="selectedSp && spError">
        <div class="p-3">
          <div class="fw-semibold mb-1" x-text="selectedSp.sp_role"></div>
          <div class="sp-small mb-3" x-text="selectedSp.sp_name || ''"></div>

          <!-- 캐시 없음 → OBJECT_DEFINITION SQL -->
          <template x-if="spError.error === 'no_cache'">
            <div class="live-box">
              <div class="small fw-semibold mb-2 text-warning-emphasis">
                캐시가 없습니다 — 아래 SQL을 SSMS 또는 mcp__mssql 로 실행하세요
              </div>
              <pre class="mb-3" style="background:transparent;padding:0;font-size:.78rem"
                   x-text="spError.live_sql"></pre>
              <button class="btn btn-sm btn-outline-secondary" @click="copyLive()">
                <span x-show="!copied">SQL 복사</span>
                <span x-show="copied" class="text-success">복사 완료!</span>
              </button>
            </div>
          </template>

          <!-- 파일 누락 -->
          <template x-if="spError.error === 'file_missing'">
            <div class="alert alert-warning small">
              캐시 파일이 DB에 등록되어 있으나 실제 파일이 없습니다:<br>
              <code x-text="spError.cache_file"></code>
            </div>
          </template>

          <!-- 기타 오류 -->
          <template x-if="spError.error === 'sp_not_found'">
            <div class="alert alert-danger small">SP 매핑을 찾을 수 없습니다.</div>
          </template>
        </div>
      </template>

      <!-- SP 본문 (캐시 있음) -->
      <template x-if="selectedSp && spContentHtml">
        <div class="d-flex flex-column h-100">
          <div class="px-3 py-2 border-bottom d-flex justify-content-between align-items-center flex-shrink-0">
            <div style="min-width:0">
              <div class="d-flex align-items-center gap-1">
                <span :class="spSource === 'live' ? 'text-primary' : 'dot-ok'">&#9679;</span>
                <span class="fw-semibold" x-text="selectedSp.sp_role"></span>
                <span class="small ms-1"
                      :class="spSource === 'live' ? 'text-primary' : 'text-muted'"
                      x-text="spSource === 'live' ? '실시간' : '캐시'"></span>
              </div>
              <div class="sp-small" x-text="selectedSp.sp_name || ''"></div>
            </div>
            <button class="btn btn-sm btn-outline-secondary flex-shrink-0"
                    @click="copyContent()">
              <span x-show="!copied">SQL 복사</span>
              <span x-show="copied" class="text-success">복사 완료!</span>
            </button>
          </div>
          <div class="flex-grow-1 overflow-auto p-2">
            <pre><code class="language-sql hljs" x-html="spContentHtml"></code></pre>
          </div>
        </div>
      </template>
    </div>

  </div>
</div>

<!-- 스캔 결과 오버레이 -->
<div x-show="scanVisible"
     style="position:fixed;bottom:0;left:0;right:0;height:38vh;background:#0f172a;
            color:#e2e8f0;font-family:monospace;font-size:.72rem;overflow:hidden;
            border-top:2px solid #334155;z-index:1000;display:flex;flex-direction:column">
  <div class="d-flex align-items-center px-3 flex-shrink-0"
       style="height:32px;border-bottom:1px solid #334155">
    <span class="me-auto" style="color:#94a3b8;font-size:.7rem;font-weight:600;letter-spacing:.04em">
      SCAN 결과
      <span x-show="scanReturncode === 0" style="color:#4ade80"> ✓ 완료</span>
      <span x-show="scanReturncode !== 0 && scanReturncode !== null" style="color:#f87171"> ✗ 오류</span>
    </span>
    <button @click="scanVisible=false"
            style="background:none;border:1px solid #475569;color:#94a3b8;
                   border-radius:4px;padding:1px 10px;font-size:.68rem;cursor:pointer">
      닫기
    </button>
  </div>
  <pre style="margin:0;padding:.75rem 1rem;overflow-y:auto;flex:1;white-space:pre-wrap;word-break:break-all"
       x-text="scanOutput"></pre>
</div>

<script>
function spViewer() {
  return {
    pages: [],
    pageSearch: '',
    selectedPage: null,
    sps: [],
    tables: [],
    selectedSp: null,
    spContent: null,
    spContentHtml: '',
    spSource: null,
    spError: null,
    copied: false,
    scanning: false,
    scanOutput: '',
    scanVisible: false,
    scanReturncode: null,

    get filteredPages() {
      const q = this.pageSearch.toLowerCase().trim();
      if (!q) return this.pages;
      return this.pages.filter(p =>
        p.tobe_id.toLowerCase().includes(q) ||
        (p.menu_name && p.menu_name.toLowerCase().includes(q)) ||
        (p.asis_id && p.asis_id.toLowerCase().includes(q))
      );
    },

    async init() {
      try {
        const res = await fetch('/api/pages');
        this.pages = await res.json();
      } catch (e) {
        console.error('페이지 목록 로드 실패', e);
      }
    },

    async selectPage(p) {
      this.selectedPage = p;
      this.selectedSp = null;
      this.spContent = null;
      this.spContentHtml = '';
      this.spSource = null;
      this.spError = null;
      this.sps = [];
      this.tables = [];
      const [spRes, tblRes] = await Promise.all([
        fetch('/api/pages/' + p.tobe_id + '/sps'),
        fetch('/api/pages/' + p.tobe_id + '/tables'),
      ]);
      this.sps = await spRes.json();
      this.tables = await tblRes.json();
    },

    async selectSp(sp) {
      this.selectedSp = sp;
      this.spContent = null;
      this.spContentHtml = '';
      this.spSource = null;
      this.spError = null;
      this.copied = false;
      const encoded = encodeURIComponent(sp.sp_role);
      const res = await fetch(
        '/api/pages/' + this.selectedPage.tobe_id + '/sps/' + encoded + '/content'
      );
      if (res.ok) {
        const data = await res.json();
        this.spContent = data.content;
        this.spSource = data.source || 'cache';
        if (typeof hljs !== 'undefined') {
          this.spContentHtml = hljs.highlight(data.content, { language: 'sql' }).value;
        } else {
          this.spContentHtml = data.content
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        }
      } else {
        const body = await res.json();
        this.spError = body.detail || body;
      }
    },

    copyContent() {
      if (!this.spContent) return;
      navigator.clipboard.writeText(this.spContent).then(() => {
        this.copied = true;
        setTimeout(() => { this.copied = false; }, 1500);
      });
    },

    copyLive() {
      if (!this.spError || !this.spError.live_sql) return;
      navigator.clipboard.writeText(this.spError.live_sql).then(() => {
        this.copied = true;
        setTimeout(() => { this.copied = false; }, 1500);
      });
    },

    async scan(tobeId) {
      this.scanning = true;
      this.scanOutput = tobeId ? `[scan] ${tobeId} 스캔 중...\\n` : '[scan] 전체 스캔 중...\\n';
      this.scanVisible = true;
      this.scanReturncode = null;
      try {
        const res = await fetch('/api/scan', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ tobe_id: tobeId || null }),
        });
        const data = await res.json();
        this.scanReturncode = data.returncode;
        let out = data.stdout || '';
        if (data.stderr) out += '\\n[stderr]\\n' + data.stderr;
        this.scanOutput = out || '(출력 없음)';
        // SP/Table 목록 새로고침
        if (this.selectedPage) {
          const [spRes, tblRes] = await Promise.all([
            fetch('/api/pages/' + this.selectedPage.tobe_id + '/sps'),
            fetch('/api/pages/' + this.selectedPage.tobe_id + '/tables'),
          ]);
          this.sps = await spRes.json();
          this.tables = await tblRes.json();
        }
        // 페이지 목록 통계 새로고침
        const listRes = await fetch('/api/pages');
        this.pages = await listRes.json();
      } catch (e) {
        this.scanReturncode = -1;
        this.scanOutput = '오류: ' + e.message;
      } finally {
        this.scanning = false;
      }
    },
  };
}
</script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
def index():
    return HTML_CONTENT


# ── 진입점 ────────────────────────────────────────────────────────────────────
def main() -> None:
    if not DEFAULT_DB.exists():
        print(
            f"[sp-viewer] DB 없음: {DEFAULT_DB}\n"
            "    tools/db-init.sh 또는 tools/db-restore.sh 를 먼저 실행하세요.",
            file=sys.stderr,
        )
        sys.exit(1)

    url = f"http://127.0.0.1:{PORT}"
    print(f"[sp-viewer] 서버 시작 → {url}  (Ctrl+C 로 종료)")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
