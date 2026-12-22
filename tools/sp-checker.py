#!/usr/bin/env python3
"""tools/sp-checker.py — TOBE SP 원문 검증 (MSSQL sys.sql_modules 기반)

사용법: python tools/sp-checker.py <TOBE_ID> [TOBE_ROOT] [--names SP1 SP2 ...]
예시:   python tools/sp-checker.py VJC003
        python tools/sp-checker.py VJC003 C:/LegacySolution2026 --names 차세대_X_조회 차세대_X_저장
  --names: Repository 추출 대신 지정 SP 만 검사(Phase 2c 직후 — Repository 미생성). TOBE_ROOT 는 재사용 판정에만 쓰고
           Repository 기반 규칙(Rule 31·33, HTML 렌더 판정)은 건너뛴다.
"""
import sys
import re
import io

# Windows cp949 환경에서 한글/특수문자 출력 보장
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
else:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

try:
    import pymssql
except ImportError:
    print("  \033[1;33mSKIP\033[0m SP 원문 검증 — pymssql 미설치 (pip install pymssql)")
    sys.exit(0)

# ── DB 연결 설정 ─────────────────────────────────────────────────
def _load_db_config() -> dict:
    """DB 접속정보는 코드에 두지 않는다.
    우선순위: 환경변수 APP_DB_SERVER / APP_DB_USER / APP_DB_PASSWORD / APP_DB_NAME
            → tools/.db-config.json 의 ConnectionString (tools/.db-config.json.example 참고, gitignore 대상)."""
    import json as _json, os as _os
    from pathlib import Path as _Path
    cfg = {}
    p = _Path(__file__).resolve().parent / ".db-config.json"
    if p.exists():
        cs = _json.loads(p.read_text(encoding="utf-8-sig")).get("ConnectionString", "")
        for part in cs.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                cfg[k.strip().lower()] = v.strip()
    server = _os.environ.get("APP_DB_SERVER") or cfg.get("server") or cfg.get("data source") or ""
    conf = {
        "server":        server,
        "user":          _os.environ.get("APP_DB_USER") or cfg.get("uid") or cfg.get("user id") or "",
        "password":      _os.environ.get("APP_DB_PASSWORD") or cfg.get("pwd") or cfg.get("password") or "",
        "database":      _os.environ.get("APP_DB_NAME") or cfg.get("database") or "appdb1",
        "charset":       "UTF-8",
        "login_timeout": 10,
    }
    if "," in server:                       # "host,port" 형식
        conf["server"], conf["port"] = (s.strip() for s in server.split(",", 1))
    return conf


DB_CONFIG = _load_db_config()

# ── 색상 ─────────────────────────────────────────────────────────
RED    = '\033[0;31m'
GREEN  = '\033[0;32m'
YELLOW = '\033[1;33m'
CYAN   = '\033[0;36m'
BOLD   = '\033[1m'
NC     = '\033[0m'

# ── 허용 기능어 ──────────────────────────────────────────────────
ALLOWED_SUFFIXES = {'조회', '저장', '삭제', '엑셀', '출력'}

# ── GC-063: 보호 SP 수정본 — `{원본}_수정본` (원본 번호 유지, 새 _NN 카운팅 금지) ─────────────
#    기능어·인덱스 판정은 접미를 뗀 원본 이름으로 한다. 메모(state/migration.db sp_revisions)는 tools/sp_revision_note.py.
REV_SUFFIX = "_수정본"


def strip_rev(name: str) -> str:
    return name[:-len(REV_SUFFIX)] if name.endswith(REV_SUFFIX) else name

# ── 카운터 ───────────────────────────────────────────────────────
PASS_CNT = 0
FAIL_CNT = 0
SKIP_CNT = 0
CH_CNT   = 0   # FAIL 중 Critical/High 건수 (SP_RESULT CH= 로 노출 — scan.sh 심각도 집계용)


def _pass(label: str):
    global PASS_CNT
    print(f"  {GREEN}PASS{NC} {label}")
    PASS_CNT += 1


# 재사용(보호) SP 라서 고치지 않고 알리기만 하는 항목의 표식 — export-checklist.py 의 같은 상수와 글자까지 같아야 한다
REUSE_NOTICE_MARK = "재사용 SP(GC-026 보호"


def _fail(sev: str, label: str, hits: list = None):
    global FAIL_CNT, CH_CNT
    print(f"  {RED}FAIL{NC} [{sev}] {label}")
    if hits:
        for h in list(hits)[:3]:
            print(f"         {h}")
    FAIL_CNT += 1
    if sev in ("Critical", "High"):
        CH_CNT += 1


def _skip(label: str):
    global SKIP_CNT
    print(f"  {YELLOW}SKIP{NC} {label}")
    SKIP_CNT += 1


# ── Repository.cs에서 SP명 추출 ──────────────────────────────────
def extract_sp_names_from_repo(tobe_id: str, tobe_root: str) -> list[str]:
    """TOBE_ROOT 하위 {TOBE_ID}*Repository.cs 파일에서 SP명 추출"""
    import glob
    import os

    # Windows 경로를 Python용으로 정규화
    tobe_root = tobe_root.replace("\\", "/")
    pattern   = f"{tobe_root}/**/{tobe_id}*Repository*.cs"
    repo_files = glob.glob(pattern, recursive=True)

    sp_names = []
    # "appdb1.차세대_..." 또는 "[appdb1].[차세대_...]" 패턴
    sp_re = re.compile(
        r'"(?:\[appdb1\]\.\[|appdb1\.)(차세대_[^"\]]+)[\]"]',
        re.IGNORECASE,
    )
    for fpath in repo_files:
        try:
            with open(fpath, encoding="utf-8", errors="replace") as f:
                content = f.read()
            for m in sp_re.finditer(content):
                name = m.group(1).strip()
                if name not in sp_names:
                    sp_names.append(name)
        except OSError:
            pass

    return sp_names


# ── MSSQL SP 원문 조회 ────────────────────────────────────────────
def fetch_sps_by_names(sp_names: list[str]) -> list:
    """SP 이름 목록으로 sys.sql_modules 조회"""
    if not sp_names:
        return []
    conn = pymssql.connect(**DB_CONFIG)
    cur  = conn.cursor(as_dict=True)
    rows = []
    for name in sp_names:
        cur.execute(
            "SELECT o.name AS sp_name, m.definition AS def,"
            "       CONVERT(varchar(10), o.create_date, 23) AS create_dt"
            "  FROM sys.sql_modules m"
            "  JOIN sys.objects o ON m.object_id = o.object_id"
            " WHERE o.type = 'P'"
            "   AND o.name = %s",
            (name,),
        )
        r = cur.fetchone()
        if r:
            rows.append(r)
        else:
            # DB에 없는 SP는 미배포 가능성 기록
            rows.append({"sp_name": name, "def": None, "not_deployed": True})
    conn.close()
    return rows


def fetch_style_context(tobe_id: str) -> tuple[dict, list]:
    """GC-039·040 검사 자료: ({소문자 함수명: 실제명}, [program_nm…]).
    taa005m 등 한글 varchar 는 드라이버(UTF-8)에서 깨지므로 반드시 nvarchar 로 변환해 받는다 (KI-090)."""
    funcs, nms = {}, []
    try:
        conn = pymssql.connect(**DB_CONFIG)
        cur = conn.cursor()
        cur.execute("SELECT name FROM sys.objects WHERE type IN ('FN','IF','TF','FS','FT')")
        funcs = {r[0].lower(): r[0] for r in cur.fetchall()}
        base = re.sub(r"(_\d+)+$", "", tobe_id)
        cur.execute("SELECT DISTINCT convert(nvarchar(200), program_nm) FROM appdb1.taa005m WHERE program_id IN (%s, %s)",
                    (tobe_id, base))
        nms = [r[0].strip() for r in cur.fetchall() if r[0]]
        conn.close()
    except Exception:
        pass
    return funcs, nms


def fetch_sps_by_like(tobe_id: str) -> list:
    """TOBE_ROOT 없을 때 fallback: LIKE 검색 (SP명에 TOBE_ID 포함 시에만 유효)"""
    conn = pymssql.connect(**DB_CONFIG)
    cur  = conn.cursor(as_dict=True)
    cur.execute(
        "SELECT o.name AS sp_name, m.definition AS def,"
        "       CONVERT(varchar(10), o.create_date, 23) AS create_dt"
        "  FROM sys.sql_modules m"
        "  JOIN sys.objects o ON m.object_id = o.object_id"
        " WHERE o.type = 'P'"
        "   AND o.name LIKE %s"
        " ORDER BY o.name",
        (f"차세대_%{tobe_id}%",),
    )
    rows = cur.fetchall()
    conn.close()
    return rows


# ── GC-026: 재사용 SP 판정 + 마이그레이션 ALTER 흔적 검출 ─────────────────
# 수령팀 요청(2026-08-25): 기존 SP 재사용 시 수정 금지. 실사례 — SOA003_01(갭 스캔이 set nocount on+헤더 추가),
# SOD009_01(헤더 주석 추가), "헤더 주석 블록형식 정비 (로직 변경 없음)" ALTER.
_REUSE_ALTER_MARKERS = [
    # 수정자 란에 마이그레이션 흔적
    re.compile(r"수\s*정\s*자\s*:\s*[^\r\n]*(마이그레이션|갭\s*스캔|자동\s*수정|Claude|verifier|scan-fix)", re.IGNORECASE),
    # 수정이력 란에 "로직 변경 없음" 류 무해 정비 흔적
    re.compile(r"수정이력\s*:\s*[^\r\n]*(로직\s*변경\s*없음|헤더\s*주석|블록형식\s*정비|set\s*nocount\s*on\s*추가|표준화\s*\(sp-content-rules|갭\s*스캔|마이그레이션)", re.IGNORECASE),
    # tools/sp-retrofit.py 소급 보정 이력 줄 (-- 2026.10.29/표준보정/...)
    re.compile(r"--[ \t]*\d{4}\.\d{2}\.\d{2}/표준보정/[^\r\n]*"),
]


def find_other_callers(sp_name: str, tobe_id: str, tobe_root: str) -> list[str]:
    """TOBE_ROOT 하위 Repository 중 {TOBE_ID}* 가 아닌 파일이 sp_name 을 호출하면 그 파일명 목록 (=재사용 근거)."""
    import glob, os
    if not tobe_root:
        return []
    tobe_root = tobe_root.replace("\\", "/")
    hits = []
    for fpath in glob.glob(f"{tobe_root}/**/*Repository*.cs", recursive=True):
        base = os.path.basename(fpath)
        if base.startswith(tobe_id):
            continue
        try:
            with open(fpath, encoding="utf-8", errors="replace") as f:
                if sp_name in f.read():
                    hits.append(base)
        except OSError:
            pass
    return hits


def is_reused_sp(sp_name: str, tobe_id: str, tobe_root: str | None) -> bool | None:
    """재사용 SP 여부. True=다른 화면 Repository 가 호출(재사용), False=이 화면만 호출(신규), None=판정 불가(TOBE_ROOT 없음)."""
    if not tobe_root:
        return None
    return bool(find_other_callers(sp_name, tobe_id, tobe_root))


def reuse_alter_hits(defn: str) -> list[str]:
    """정의문에서 마이그레이션 ALTER 흔적 문자열 목록 (순수 함수 — 합성 테스트 대상)."""
    hits = []
    for rx in _REUSE_ALTER_MARKERS:
        m = rx.search(defn or "")
        if m:
            hits.append(m.group(0).strip()[:90])
    return hits


# ── GC-036·037·038: 신규 SP 표기 규칙 (수령팀 요청 2026-10-29) ───────────────
#    적용 시작일 이후 생성(create_date)된 신규 SP만 검사 — 이전 완료분은 소급하지 않음(GC retrofit_needed=0),
#    재사용 SP 는 GC-026 보호로 제외.
GC_STYLE_FROM = __import__("os").environ.get("SP_STYLE_FROM", "2026-10-29")  # 소급 감사 시 SP_STYLE_FROM=2000-01-01

_DOUBLE_SCHEMA = re.compile(r"(?:\[appdb1\]|\bappdb1)\s*\.\s*(?:\[appdb1\]|appdb1)\s*\.", re.IGNORECASE)
_ALIAS_CMT     = re.compile(r"\bas[ \t]+(\[?[A-Za-z_]\w*\]?)((?:[ \t]*,)?)([ \t]*)--", re.IGNORECASE)
_AUTHOR        = re.compile(r"작\s*성\s*자\s*:[ \t]*([^\r\n]*)")


def _blank_block_comments(defn: str) -> str:
    """/* */ 블록을 줄 수만 보존한 채 지운다 (줄 단위 검사의 줄 번호 유지)."""
    return re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), defn or "", flags=re.DOTALL)


def _code_lines(defn: str):
    """주석(블록·라인) 제거 + 문자열 리터럴을 '' 로 치환한 코드 줄들 (원문 줄과 쌍으로)."""
    for raw in _blank_block_comments(defn).splitlines():
        code = re.sub(r"'[^']*'", "''", raw)
        code = re.sub(r"--.*$", "", code)
        yield raw, code


def double_schema_hits(defn: str) -> list[str]:
    """appdb1.appdb1. / [appdb1].[appdb1]. 표기가 있는 코드 줄 (주석 처리된 옛 코드는 제외 — 2026-10-29 실측 SLB002)."""
    return [raw.strip()[:90] for raw, code in _code_lines(defn) if _DOUBLE_SCHEMA.search(code)]


# ── GC-039 SP-LEGACY-FUNC: 차세대판이 있는 레거시 함수 호출 ─────────────────
_FUNC_CALL = re.compile(r"(?:\[appdb1\]|\bappdb1|\[dbo\]|\bdbo)\s*\.\s*\[?((?:sf|fn)_[\w가-힣·]+)\]?\s*\(", re.IGNORECASE)


def legacy_func_hits(defn: str, funcs_lower: dict) -> list[str]:
    """'sf_X(' 호출 중 'sf_차세대_X' 가 DB에 존재하는 것 → ['sf_X → sf_차세대_X']. funcs_lower: {소문자명: 실제명}."""
    out = []
    for _, code in _code_lines(defn):
        for m in _FUNC_CALL.finditer(code):
            fn = m.group(1)
            if re.match(r"(?:sf|fn)_차세대_", fn, re.IGNORECASE):
                continue
            pre, rest = fn[:3], fn[3:]
            cand = funcs_lower.get(f"{pre}차세대_{rest}".lower())
            if cand:
                s = f"{fn} → {cand}"
                if s not in out:
                    out.append(s)
    return out


# ── GC-040 SP-PROGNAME-PAREN: 프로그램명 괄호 보존 ─────────────────────────
def progname_paren_hit(sp_name: str, program_nms: list) -> str | None:
    """taa005m program_nm 에 괄호가 있는데 SP명이 괄호를 뺀/밑줄로 바꾼 형태를 쓰면 기대 세그먼트를 돌려준다."""
    for nm in program_nms or []:
        nm = (nm or "").replace(" ", "")
        if not re.search(r"[()]", nm) or nm in sp_name:
            continue
        variants = {nm.replace("(", "_").replace(")", ""), re.sub(r"[()]", "", nm), nm.replace("(", "").replace(")", "_")}
        if any(v and f"_{v.strip('_')}_" in f"{sp_name}_" for v in variants):
            return nm
    return None


# ── GC-041 SP-HTML-TAG / GC-042 SP-SIMPLE-CASE / GC-043 SP-DYNAMIC-SQL ─────────
_HTML_TAG    = re.compile(r"<\s*/?\s*(?:br|font|span|b|u|i|div|p|table|tr|td|strong|em)\b[^>']*>", re.IGNORECASE)
_SIMPLE_CASE = re.compile(r"\bcase\s+(?!when\b)(@\w+|\[?[A-Za-z_]\w*\]?(?:\.\[?\w+\]?)?)\s+when\b", re.IGNORECASE)
_DYN_SQL     = re.compile(r"\bsp_executesql\b|\bexec(?:ute)?\s*\(\s*@", re.IGNORECASE)


def html_tag_hits(defn: str) -> list[tuple[str, bool]]:
    """문자열 리터럴 안의 HTML 태그 → [(줄, raiserror 메시지 여부)]. 주석 줄 제외.
    raiserror 메시지는 알림창이 HTML 을 렌더링하지 않아 항상 결함. 데이터 컬럼은 화면이 encodeHtml:false 로
    렌더링할 때만 정당하다 (2026-10-29 실측: 32 SP 중 10 렌더링 / 22 태그 노출)."""
    out = []
    for raw in _blank_block_comments(defn).splitlines():
        if raw.lstrip().startswith("--"):
            continue
        line = re.sub(r"--[^']*$", "", raw)  # 따옴표 없는 줄끝 주석 제거
        for lit in re.findall(r"'([^']*)'", line):
            if _HTML_TAG.search(lit):
                out.append((raw.strip()[:90], bool(re.search(r"\braiserror\b|\bthrow\b", line, re.IGNORECASE))))
                break
    return out


def page_renders_html(tobe_id: str, tobe_root: str | None) -> bool | None:
    """이 화면 TSX 가 HTML 을 의도적으로 렌더링하는가 (encodeHtml:false / dangerouslySetInnerHTML). TSX 못 찾으면 None."""
    if not tobe_root:
        return None
    import glob
    root = tobe_root.replace("\\", "/")
    files = glob.glob(f"{root}/80.Client/**/src/pages/**/{tobe_id}*.tsx", recursive=True)
    if not files:
        return None
    for f in files:
        try:
            s = open(f, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        if re.search(r"encodeHtml\s*[:=]\s*\{?\s*false|dangerouslySetInnerHTML", s):
            return True
    return False


def simple_case_hits(defn: str) -> list[str]:
    """'case @x when' / 'case a.col when' 단순 CASE (sp-content-rules §8 — case when 형식만 허용)."""
    return [raw.strip()[:90] for raw, code in _code_lines(defn) if _SIMPLE_CASE.search(code)]


def dynamic_sql_hits(defn: str) -> tuple[list[str], bool]:
    """(동적 SQL 실행 줄, pivot 사용 여부). pivot(데이터로 열이 정해지는 경우)은 불가피 예외."""
    lines = [raw.strip()[:90] for raw, code in _code_lines(defn) if _DYN_SQL.search(code)]
    return lines, bool(re.search(r"\bpivot\b", defn or "", re.IGNORECASE))


_TABLE_ALIAS_CTX = re.compile(r"\b(?:from|join|apply|update|into)\s+[\w.\[\]@#]+\s*$", re.IGNORECASE)


def alias_comment_hits(defn: str) -> list[str]:
    """컬럼 'as alias[,]' 뒤 주석 간격이 정확히 공백 1칸이 아닌 줄 (패딩·탭·붙여쓰기).
    제외: 주석 전용 줄, /* */ 블록 안, 문자열 리터럴 안, 테이블 alias(from/join x as a)."""
    src = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), defn or "", flags=re.DOTALL)
    hits = []
    for raw in src.splitlines():
        if raw.lstrip().startswith("--"):
            continue
        ln = re.sub(r"'[^']*'", "''", raw)
        for m in _ALIAS_CMT.finditer(ln):
            if _TABLE_ALIAS_CTX.search(ln[:m.start()]):
                continue
            if m.group(3) != " ":
                hits.append(raw.strip()[:90])
                break
    return hits


def header_author(defn: str) -> str | None:
    """헤더 블록의 '작 성 자 :' 값. 헤더/항목이 없으면 None."""
    hdr = re.search(r"/\*.*?\*/", defn or "", re.DOTALL)
    if not hdr:
        return None
    m = _AUTHOR.search(hdr.group(0))
    return m.group(1).strip() if m else None


def expected_author_src(tobe_id: str) -> tuple[str, str]:
    """(담당자, 출처) — tools/program-list/pl.py find_owner. 출처: exact/parent/none/ambiguous:../no-index/error."""
    try:
        import importlib.util
        from pathlib import Path as _P
        pl_path = _P(__file__).resolve().parent / "program-list" / "pl.py"
        spec = importlib.util.spec_from_file_location("_pl", pl_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.find_owner(tobe_id)
    except Exception as e:
        return "", f"error:{type(e).__name__}"


def expected_author(tobe_id: str) -> str:
    return expected_author_src(tobe_id)[0]


# ── GC-052: 신규 SP 감사·관리자 파라미터 명명 (작업자 수정 대조 2026-11-03) ───────────────
#    생성기가 @iblyeog_id/@sujeong_ip·@is_admin 처럼 비표준 이름으로 만들면 작업자가 SP 를 표준(@id/@ip·@isadmin)으로
#    고치는 순간 같은 SP 를 부르던 다른 화면 Repository 가 연쇄로 깨진다(VFE002_01·VCH009 실증).
GC_PARAM_FROM = __import__("os").environ.get("SP_PARAM_FROM", "2026-11-03")
_SIG_END       = re.compile(r"\)\s*\bas\b|\bas\s+begin\b", re.IGNORECASE)
_AUDIT_PARAM   = re.compile(r"@(?:iblyeog|sujeong)_(?:id|ip)\b", re.IGNORECASE)
_ISADMIN_BAD   = re.compile(r"@is_admin\b", re.IGNORECASE)


def signature_part(defn: str) -> str:
    """procedure 선언 ~ 본문 시작(as) 사이 — 파라미터 선언부만 (주석 제외)"""
    code = "\n".join(l for _, l in _code_lines(defn))
    i = code.lower().find("procedure")
    if i < 0:
        return ""
    m = _SIG_END.search(code, i)
    return code[i:m.start() if m else len(code)]


def check_param_naming(sp_name: str, defn: str):
    """Rule 29·30 — 호출측이 '신규 SP + GC_PARAM_FROM 이후 생성' 을 판정한 뒤 부른다."""
    sig = signature_part(defn)
    if not sig:
        return
    # Rule 29 (GC-052 · SP-AUDIT-PARAM) — 저장·삭제 SP 감사 파라미터는 @id/@ip 2개 (sp-content-rules §2)
    if re.search(r"_(저장|삭제)(_\d+)?$", sp_name):
        h29 = sorted({m.group(0).lower() for m in _AUDIT_PARAM.finditer(sig)})
        if h29:
            _fail("Low", f"[{sp_name}] 감사 파라미터 비표준 {', '.join(h29)} → @id/@ip 로 통합 (GC-052 SP-AUDIT-PARAM · sp-content-rules §2)")
        else:
            _pass(f"[{sp_name}] 감사 파라미터 @id/@ip 표준")
    # Rule 30 (GC-052 · SP-ISADMIN-NAME) — 관리자 여부는 @isadmin (DB 1,080 : 82)
    if _ISADMIN_BAD.search(sig):
        _fail("Low", f"[{sp_name}] 관리자 파라미터 @is_admin → @isadmin (GC-052 SP-ISADMIN-NAME · Repository 키 isadmin 동시 변경)")


# ── GC-053: 같은 프로그램 가족 안의 중복 사본 (SP-DUP-EQUIV) ───────────────────────────
#    같은 ASIS SP(헤더 '이전 프로시저명')·같은 기능어·같은 가족(_NN 만 다름)의 더 오래된 SP 가 있고 본문이 사실상 같으면
#    재사용했어야 할 사본이다(VCB005 실증). 다른 프로그램 가족의 사본은 명명 규칙상 관례라 보지 않는다(10월 실측 94건 중 83건).
#    정당한 분기 분리(같은 ASIS SP 의 다른 rowstate 분기)는 본문 유사도가 낮다(실측 0.5 미만 34/77) → 0.9 기준.
GC_DUP_FROM  = __import__("os").environ.get("SP_DUP_FROM", "2026-11-03")
DUP_RATIO    = 0.9
_PREV_NAME   = re.compile(r"이전\s*프로시저명\s*:\s*([^\r\n]*)")
_ROLE_SUFFIX = re.compile(r"_(조회|저장|삭제|엑셀|출력)(?:_\d+)?(?:_수정본)?$")


def _asis_of(defn: str) -> str | None:
    m = _PREV_NAME.search((defn or "")[:3000])
    if not m:
        return None
    names = [n for n in re.findall(r"\[?([가-힣A-Za-z0-9_()·]+_[가-힣A-Za-z0-9_()·]+)\]?", m.group(1))
             if not n.startswith("차세대") and n.lower() not in ("appdb1", "dbo")]
    return names[0] if names else None


def _norm_body(defn: str, *names: str) -> str:
    s = re.sub(r"/\*.*?\*/", " ", defn or "", flags=re.S)
    s = re.sub(r"--[^\n]*", " ", s)
    for n in names:
        s = s.replace(n, "@@SPNAME@@")
    return re.sub(r"\s+", " ", s).lower()


def check_dup_equiv(sp_name: str, defn: str, cdt: str):
    """Rule 32 — 호출측이 '신규 SP + GC_DUP_FROM 이후 생성' 을 판정한 뒤 부른다."""
    import difflib
    if sp_name.endswith(REV_SUFFIX):
        _skip(f"[{sp_name}] 등가 SP 판정 제외 — 보호 SP 수정본은 원본과 본문이 비슷한 것이 의도 (GC-063)")
        return
    asis = _asis_of(defn)
    role = _ROLE_SUFFIX.search(sp_name)
    if not asis or not role:
        _skip(f"[{sp_name}] 등가 SP 판정 — 헤더 '이전 프로시저명' 또는 기능어 없음 (GC-053)")
        return
    fam = _ROLE_SUFFIX.sub("", sp_name)
    like = asis.replace("[", "[[]").replace("_", "[_]").replace("%", "[%]")
    try:
        c = pymssql.connect(**DB_CONFIG); k = c.cursor(as_dict=True)
        k.execute(
            "SELECT p.name, CONVERT(varchar(10), p.create_date, 23) AS cd, m.definition AS d FROM sys.procedures p"
            " JOIN sys.sql_modules m ON m.object_id = p.object_id JOIN sys.schemas s ON s.schema_id = p.schema_id"
            " WHERE s.name = 'appdb1' AND p.name LIKE N'차세대[_]%%' AND p.name <> %s AND p.create_date < %s"
            "   AND CHARINDEX(N'이전 프로시저명', m.definition) > 0"
            "   AND SUBSTRING(m.definition, CHARINDEX(N'이전 프로시저명', m.definition), 400) LIKE %s",
            (sp_name, cdt, f"%{like}%"))
        olds = k.fetchall(); c.close()
    except Exception as e:
        _skip(f"[{sp_name}] 등가 SP 판정 — 조회 실패 {type(e).__name__} (GC-053)")
        return
    best = None
    for o in olds:
        r2 = _ROLE_SUFFIX.search(o["name"])
        if not r2 or r2.group(1) != role.group(1) or _ROLE_SUFFIX.sub("", o["name"]) != fam or _asis_of(o["d"]) != asis:
            continue
        ratio = difflib.SequenceMatcher(None, _norm_body(o["d"], o["name"], sp_name)[:8000],
                                        _norm_body(defn, o["name"], sp_name)[:8000], autojunk=False).ratio()
        if best is None or ratio > best[1]:
            best = (o, ratio)
    if best and best[1] >= DUP_RATIO:
        _fail("Low", f"[{sp_name}] 기존 {best[0]['name']}({best[0]['cd']}) 와 본문 사실상 동일(유사도 {best[1]:.2f}, 같은 ASIS {asis}) — "
                     f"사본 대신 재사용 (GC-053 SP-DUP-EQUIV)")
    else:
        _pass(f"[{sp_name}] 같은 가족 중복 사본 없음 (GC-053)" + (f" — 가장 가까운 {best[0]['name']} 유사도 {best[1]:.2f}" if best else ""))


# ── GC-054: 프로그램 목록 'TO-BE프로시저명' 정답지 ↔ Repository 호출 SP (SP-PL-MISMATCH) ──────
#    PL 이 미리 변환해 엑셀에 적어 둔 SP 를 AI 가 못 찾고 다른 이름(차세대_일반행정_… / "(신)" 유무 / _NN 사본)
#    으로 새로 만드는 사고 — 작업자 수정 1위(파일럿 34건/34페이지). 엑셀 이름이 정답이다.
_PL_INDEX = __import__("pathlib").Path(__file__).resolve().parent.parent / "state" / "program-lists" / "index.json"
_PL_SPLIT = re.compile(r"\n|\||;|,(?![^()]*\))")          # 괄호 안 쉼표는 구분자 아님
_PL_ROLE  = re.compile(r"_(조회|저장|삭제|엑셀|출력)(?:_\d+)?(?:_수정본)?$")


def pl_sp_names(tobe_id: str) -> tuple:
    """(엑셀 TO-BE프로시저명 목록, 해당 TOBE_ID 행 수). 인덱스 없음·손상이면 (None, 0)."""
    if not _PL_INDEX.exists():
        return None, 0
    try:
        rows = __import__("json").load(open(_PL_INDEX, encoding="utf-8")).get("rows", [])
    except Exception:
        return None, 0
    tid = tobe_id.strip().upper()
    names: list = []
    cnt = 0
    for r in rows:
        if (r.get("tobe_id") or "").strip().upper() != tid:
            continue
        cnt += 1
        for s in _PL_SPLIT.split(str(r.get("tobe_sp") or "")):
            s = re.sub(r"^\d+\s*[.)]\s*", "", s.strip())              # "1.차세대_…" 번호 표기 (회계 엑셀)
            s = re.sub(r"^(\[?appdb1\]?\.)?(\[?dbo\]?\.)?", "", s, flags=re.I).strip("[] ")
            if s and s not in names:
                names.append(s)
    return names, cnt


def exact_page_repo_sps(tobe_id: str, tobe_root) -> list:
    """{TOBE_ID}Repository*.cs 만 (접두 매칭 함정 회피 — extract_sp_names_from_repo 는 _01/_02 서브페이지 파일까지 끌어와
    부모 정답지와 비교하면 서브페이지 SP 가 전부 오탐이 된다: TEC003 +18 · SQD001 +28 실측)."""
    import glob
    root = str(tobe_root).replace("\\", "/")
    sp_re = re.compile(r'"(?:\[appdb1\]\.\[|appdb1\.)(차세대_[^"\]]+)[\]"]', re.IGNORECASE)
    out: list = []
    for f in glob.glob(f"{root}/**/{tobe_id}Repository*.cs", recursive=True):
        try:
            for m in sp_re.finditer(open(f, encoding="utf-8", errors="replace").read()):
                n = m.group(1).strip()
                if n not in out:
                    out.append(n)
        except OSError:
            pass
    return out


def check_revision_note(sp_name: str, defn: str, tobe_id: str):
    """Rule 34 (GC-063 SP-REVISION-NOTE) — `_수정본` SP 는 ① 헤더에 '원본 프로시저명' ② sp_revisions 메모가 있어야 한다.
    메모가 없으면 수령팀 메시지에서 빠진다 → High (python tools/sp_revision_note.py record {TOBE_ID} 로 복구)."""
    import sqlite3
    hdr_m = re.search(r'/\*.*?\*/', defn or "", re.DOTALL)
    if not hdr_m or "원본 프로시저명" not in hdr_m.group(0):
        _fail("Low", f"[{sp_name}] 수정본 헤더에 '원본 프로시저명' 없음 — `-- 원본 프로시저명 : [appdb1].[{strip_rev(sp_name)}]` 필수 (GC-063)")
    else:
        _pass(f"[{sp_name}] 수정본 헤더 '원본 프로시저명' 존재 (GC-063)")
    db = __import__("pathlib").Path(__file__).resolve().parent.parent / "state" / "migration.db"
    try:
        c = sqlite3.connect(str(db), timeout=10)
        has_tbl = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sp_revisions'").fetchone()
        row = c.execute("SELECT reason FROM sp_revisions WHERE tobe_id=? AND revised_sp=?", (tobe_id, sp_name)).fetchone() if has_tbl else None
        c.close()
    except sqlite3.Error as e:
        _skip(f"[{sp_name}] 수정본 메모 조회 실패 — {e} (GC-063)")
        return
    if row is None:
        _fail("High", f"[{sp_name}] 수정본 메모 없음 — 수령팀 안내에서 누락된다. python tools/sp_revision_note.py record {tobe_id} (GC-063 SP-REVISION-NOTE)")
    else:
        _pass(f"[{sp_name}] 수정본 메모 존재 — {row[0] or '(사유 미기재)'} (GC-063)")


def check_pl_mismatch(tobe_id: str, repo_sps: list, tobe_root):
    """Rule 33 — Repository 가 부르는 SP 가 프로그램 목록 정답지에 있는가 (차세대_공통_* 는 대상 외).
    repo_sps 는 접두 매칭 결과일 수 있어 정확 페이지 파일로 다시 뽑는다(비어 있으면 받은 목록 사용)."""
    if tobe_root:
        exact = exact_page_repo_sps(tobe_id, tobe_root)
        if exact:
            repo_sps = exact
    names, cnt = pl_sp_names(tobe_id)
    if names is None:
        _skip(f"[{tobe_id}] 프로그램 목록 정답지 대조 — 인덱스 없음 (/findpage sync 후 재실행)")
        return
    if cnt == 0 or not names:
        _skip(f"[{tobe_id}] 프로그램 목록 정답지 대조 — 엑셀에 {'행 없음' if cnt == 0 else 'TO-BE프로시저명 비어 있음'}")
        return
    common = lambda n: n.lower().startswith("차세대_공통_")
    listed = {n.lower() for n in names}
    called = [n for n in repo_sps if not common(n)]
    # GC-063: 정답지 SP 의 `_수정본` 호출은 이름 변형이 아니라 "원본 결함 → 수정본" — High 대신 Low 로 보고(수령팀 안내 대상)
    revs   = [n for n in called if n.endswith(REV_SUFFIX) and strip_rev(n).lower() in listed]
    wrong  = [n for n in called if n.lower() not in listed and n not in revs]
    called_l = {strip_rev(n).lower() for n in repo_sps}
    unused = [n for n in names if not common(n) and n.lower() not in called_l]
    if revs:
        _fail("Low", f"[{tobe_id}] 정답지 SP 의 수정본 호출 {len(revs)}건 — 원본 결함으로 `_수정본` 생성(GC-063 SP-REVISION), "
                     f"수령팀 메시지에 안내 필요 (python tools/sp_revision_note.py pending {tobe_id})",
              [f"{strip_rev(n)} → {n}" for n in revs])
    # 심각도 분리 (완료 449페이지 실측): ① 같은 가족·같은 기능어인데 _NN 만 다름 / 다른 가족(접두·프로그램명·"(신)") → High
    # ② 같은 가족이지만 목록에 그 기능어(저장/삭제…)가 아예 없음 → 엑셀이 조회만 적어 둔 경우가 대부분 → Low(목록 외 추가 사유 확인)
    fam = lambda n: _PL_ROLE.sub("", n.lower())
    rol = lambda n: (_PL_ROLE.search(n.lower()) or [None, ""])[1] if _PL_ROLE.search(n.lower()) else ""
    high, low = [], []
    for w in wrong:
        same_fam = [n for n in names if fam(n) == fam(w)]
        same_role = [n for n in same_fam if rol(n) == rol(w)]
        tag = "  (다른 화면도 호출 — 재사용 SP, 목록 갱신 여부 PL 확인)" if is_reused_sp(w, tobe_id, tobe_root) else ""
        if same_role:
            high.append(f"{w}  → 목록: {', '.join(same_role[:3])} (_NN 사본 의심){tag}")
        elif same_fam:
            low.append(f"{w}  → 같은 가족이나 목록에 '{rol(w) or '?'}' 기능어 없음 — 엑셀 미기재 가능, SPEC '목록 외 추가' 사유 확인{tag}")
        else:
            cand = [n for n in names if rol(n) == rol(w)]
            high.append(f"{w}  → 목록 후보: {', '.join(cand[:3]) if cand else '(같은 기능어 없음)'} (접두·프로그램명·(신) 변형 의심){tag}")
    if high:
        _fail("High", f"[{tobe_id}] 프로그램 목록(TO-BE프로시저명)과 다른 SP명 호출 {len(high)}건 — "
                      f"엑셀 이름이 정답, 접두·(신)·_NN 변형 사본 금지 (GC-054 SP-PL-MISMATCH)", high)
    if low:
        _fail("Low", f"[{tobe_id}] 프로그램 목록에 기능어 없는 같은 가족 SP {len(low)}건 — 엑셀 미기재이면 PL 에 추가 요청 (GC-054 SP-PL-MISMATCH)", low)
    if not wrong:
        _pass(f"[{tobe_id}] Repository 호출 SP {len(called)}건 전부 프로그램 목록(TO-BE프로시저명)과 일치")
    if unused:
        _fail("Low", f"[{tobe_id}] 프로그램 목록에 있으나 호출되지 않는 SP {len(unused)}건 — 누락 기능인지 확인 (GC-054 SP-PL-MISMATCH)", unused)


# ── GC-049 · KI-091: Repository 빈 문자열 전달 ↔ SP 의 NULL 전체조회 분기 ───────────────
#    ASIS SetParam 은 '' 를 DBNull 로 넘긴다 → SP `if @p is null set @p = '%'` 가 '공란 = 전체' 로 동작.
#    TOBE 가 `?? string.Empty` 로 '' 를 넘기면 NULL 분기를 타지 않아 0건(VFE004 Critical 2026-11-02).
_REPO_EMPTY = re.compile(r"\b([a-z][a-z0-9_]*)\s*=\s*[^,\r\n;]*?\?\?\s*(?:string\.Empty|\"\")", re.IGNORECASE)


def null_branch_hit(defn: str, p: str) -> str | None:
    """SP 가 @p 의 NULL 을 '' 와 다르게 다루는 줄 (if @p is null / isnull(@p,'X') = …, X 는 '' 도 '%' 도 아님)"""
    for raw, code in _code_lines(defn):
        if re.search(rf"\bif\s*\(?\s*@{re.escape(p)}\s+is\s+null\b", code, re.IGNORECASE):
            return raw.strip()
        # 리터럴 값을 봐야 하므로 원문 줄(라인 주석만 제거)로 판정
        m = re.search(rf"isnull\s*\(\s*@{re.escape(p)}\s*,\s*'([^']*)'\s*\)\s*(=|<>|!=|in\b)",
                      re.sub(r"--.*$", "", raw), re.IGNORECASE)
        if m and m.group(1) not in ("", "%"):
            return raw.strip()
    return None


# ── GC-064: Repository `isadmin` 고정값 금지 (ISADMIN-HARDCODED) ────────────────────────────────
#    페이지별 관리자권한은 시스템(메뉴 권한)이 부여한다 — SP @isadmin 은 항상 dto.CurrentPageIsAdmin.
#    "마스킹되면 안 되니 true 고정" 은 권한 부여로 풀 문제(수령팀 2026-11-05, WAB001_01 실증 7곳).
_ISADMIN_FIXED = re.compile(r"\bis_?admin\s*=\s*(true|false|1|0)\b", re.IGNORECASE)


def check_isadmin_hardcoded(tobe_id: str, tobe_root: str | None):
    """Rule 35 — {TOBE_ID}Repository*.cs 의 `isadmin = true/false/1/0` 고정 전달."""
    if not tobe_root:
        return
    import glob
    hits: list[str] = []
    root = str(tobe_root).replace("\\", "/")
    for f in glob.glob(f"{root}/**/{tobe_id}Repository*.cs", recursive=True):
        try:
            for i, ln in enumerate(open(f, encoding="utf-8", errors="replace"), 1):
                code = ln.split("//", 1)[0]
                if _ISADMIN_FIXED.search(code):
                    hits.append(f"{__import__('os').path.basename(f)}:{i}  {ln.strip()}")
        except OSError:
            pass
    if hits:
        _fail("High", f"[{tobe_id}] Repository isadmin 고정값 {len(hits)}건 — `isadmin = dto.CurrentPageIsAdmin` 로 (페이지별 관리자권한은 시스템 부여, GC-064 ISADMIN-HARDCODED)", hits)
    else:
        _pass(f"[{tobe_id}] Repository isadmin 고정값 없음 (GC-064)")


def check_empty_vs_null(tobe_id: str, tobe_root: str | None, sps: list):
    """Rule 31 — 페이지 Repository 의 `p = … ?? string.Empty` 가 SP 의 NULL 분기를 무력화하는가."""
    if not tobe_root:
        return
    import glob
    files = glob.glob(f"{tobe_root.replace(chr(92), '/')}/**/{tobe_id}*Repository*.cs", recursive=True)
    keys: dict[str, str] = {}
    for f in files:
        try:
            for ln in open(f, encoding="utf-8", errors="replace"):
                if ln.lstrip().startswith("//"):
                    continue
                m = _REPO_EMPTY.search(ln)
                if m:
                    keys.setdefault(m.group(1).lower(), ln.strip())
        except OSError:
            pass
    if not keys:
        _pass(f"[{tobe_id}] Repository 빈 문자열 고정 전달(?? string.Empty) 없음")
        return
    hits = []
    for row in sps:
        defn = row.get("def") or ""
        for p, src in keys.items():
            if re.search(rf"@{re.escape(p)}\b", signature_part(defn), re.IGNORECASE):
                h = null_branch_hit(defn, p)
                if h:
                    hits.append(f"{src}  ↔  [{row['sp_name']}] {h}")
    if hits:
        _fail("High", f"[{tobe_id}] 빈 값을 '' 로 넘겨 SP 의 NULL 전체조회 분기 무력화 → "
                      f"string.IsNullOrWhiteSpace(x) ? null : x.Trim() (GC-049 REPO-EMPTY-VS-NULL · KI-091)", hits)
    else:
        _pass(f"[{tobe_id}] ?? string.Empty 전달 {len(keys)}건 — SP NULL 분기와 충돌 없음")


def check_style_rules(sp_name: str, defn: str, author: str, funcs_lower: dict | None = None,
                      program_nms: list | None = None, renders_html: bool | None = None, sig_same=None):
    """Rule 21~28 — 호출측이 '신규 SP + 적용일 이후 생성' 조건을 판정한 뒤 부른다."""
    # Rule 21 (GC-037 · SP-DOUBLE-SCHEMA)
    h21 = double_schema_hits(defn)
    if h21:
        _fail("Low", f"[{sp_name}] 스키마 이중 표기 appdb1.appdb1. → appdb1. 로 (GC-037 SP-DOUBLE-SCHEMA, {len(h21)}줄)", h21)
    else:
        _pass(f"[{sp_name}] 스키마 단일 표기 (appdb1.)")
    # Rule 22 (GC-038 · SP-ALIAS-COMMENT)
    h22 = alias_comment_hits(defn)
    if h22:
        _fail("Low", f"[{sp_name}] alias 주석 간격 — 'as col, -- 설명' 처럼 한 칸만 (GC-038 SP-ALIAS-COMMENT, {len(h22)}줄)", h22)
    else:
        _pass(f"[{sp_name}] alias 주석 간격 준수")
    # Rule 23 (GC-036 · SP-AUTHOR) — 담당자를 아는 경우 '공란'만 판정.
    #   불일치는 판정하지 않는다: 실측(2026-10-29) 작성자 기입 SP 508개 중 141개(28%)가 엑셀 담당자와 달랐고
    #   (실제 작성자·인계자 등) 정당한 경우가 많다.
    if author:
        actual = header_author(defn)
        if actual == "":
            _fail("Low", f"[{sp_name}] SP 헤더 작성자 공란 — 담당자 '{author}' 기입 (GC-036 SP-AUTHOR)")
        elif actual:
            _pass(f"[{sp_name}] SP 헤더 작성자 기입 ({actual})")
    # Rule 24 (GC-039 · SP-LEGACY-FUNC) — 차세대판이 있는 레거시 함수 호출 (시그니처 동일 실측 → 이름만 치환)
    if funcs_lower:
        h24 = legacy_func_hits(defn, funcs_lower)
        if h24:
            same = [h for h in h24 if sig_same and sig_same(*h.split(" → ")) is True]
            diff = [h for h in h24 if h not in same]
            if same:
                _fail("High", f"[{sp_name}] 레거시 함수 호출 — 차세대판으로 이름만 치환 (시그니처 동일, GC-039 SP-LEGACY-FUNC, {len(same)}종)", same)
            if diff:
                _fail("Low", f"[{sp_name}] 레거시 함수 호출 — 차세대판 존재, 시그니처 다름/미확인 → 수동 검토 (GC-039 SP-LEGACY-FUNC, {len(diff)}종)", diff)
        else:
            _pass(f"[{sp_name}] 레거시 함수 호출 없음 (차세대판 존재 기준)")
    # Rule 25 (GC-040 · SP-PROGNAME-PAREN)
    if program_nms:
        exp = progname_paren_hit(sp_name, program_nms)
        if exp:
            _fail("Low", f"[{sp_name}] 프로그램명 괄호 누락 — '{exp}' 원문 그대로 (GC-040 SP-PROGNAME-PAREN, SP명·Repository 동시 변경)")
    # Rule 26 (GC-041 · SP-HTML-TAG)
    h26 = html_tag_hits(defn)
    msg26 = [l for l, is_msg in h26 if is_msg]
    data26 = [l for l, is_msg in h26 if not is_msg]
    if msg26:
        _fail("Low", f"[{sp_name}] 오류 메시지에 HTML 태그 — 알림창에 태그가 글자로 노출, 제거 (GC-041 SP-HTML-TAG, {len(msg26)}줄)", msg26)
    if data26 and renders_html is False:
        _fail("Low", f"[{sp_name}] 결과 데이터에 HTML 태그 — 화면이 렌더링하지 않아 글자로 노출 (GC-041 SP-HTML-TAG, {len(data26)}줄). "
                     f"줄바꿈·강조는 프론트(cellRender)로, ASIS처럼 렌더링이 필요하면 컬럼 encodeHtml:false", data26)
    elif data26 and renders_html is None:
        _skip(f"[{sp_name}] 결과 데이터 HTML 태그 {len(data26)}줄 — 화면 TSX 미발견, 렌더링 여부 미판정 (GC-041)")
    if not h26 or (not msg26 and renders_html is True):
        _pass(f"[{sp_name}] HTML 태그 없음/화면 렌더링 의도")
    # Rule 27 (GC-042 · SP-SIMPLE-CASE)
    h27 = simple_case_hits(defn)
    if h27:
        _fail("Low", f"[{sp_name}] 단순 CASE 'case X when' → 'case when X = ..' 형식 (GC-042 SP-SIMPLE-CASE · §8, {len(h27)}줄)", h27)
    else:
        _pass(f"[{sp_name}] CASE when 형식 준수")
    # Rule 28 (GC-043 · SP-DYNAMIC-SQL) — pivot(열이 데이터로 정해짐)만 예외
    h28, has_pivot = dynamic_sql_hits(defn)
    if h28 and not has_pivot:
        _fail("Low", f"[{sp_name}] 동적 SQL — 정적 쿼리로 전환 (GC-043 SP-DYNAMIC-SQL, 불가피하면 SPEC에 사유 + sp_executesql 파라미터화)", h28)
    elif h28:
        _pass(f"[{sp_name}] 동적 SQL — pivot 예외")


# ── GC-084: SP 서식 (개발자C 선임 물품마스터등록 확인사항 2026-11-18) ─────────
#    적용일 이후 생성된 신규 SP 만 검사. 재사용 SP 는 GC-026 보호로 제외.
GC_SPFMT_FROM = __import__("os").environ.get("SP_FORMAT_FROM", "2026-11-18")
_FMT_PARAM = re.compile(r"^\s*,?\s*@\w+[ \t]+(?=\S)")
_FMT_IF    = re.compile(r"(?:^|;|\bbegin\b|\belse\b)\s*if\b(?!\s*\()", re.IGNORECASE)


def sp_format_hits(defn: str) -> tuple[list[str], list[str], list[str]]:
    """(파라미터 정렬 위반, as~begin/end 위반, if 소괄호 위반) 을 돌려준다."""
    raw = _blank_block_comments(defn).splitlines()
    code = [re.sub(r"--.*$", "", re.sub(r"'[^']*'", "''", l)) for l in raw]
    start = next((i for i, c in enumerate(code) if re.match(r"\s*(?:create|alter)\b.*\bproc(?:edure)?\b", c, re.I)), None)
    as_i = None if start is None else next((i for i in range(start, len(code)) if re.match(r"\s*\)?\s*as\b", code[i], re.I)), None)
    if as_i is None:
        return [], [], []
    types, cmts, rows = set(), set(), []
    for i in range(start + 1, as_i):
        line = raw[i].expandtabs(4)
        m = _FMT_PARAM.match(re.sub(r"--.*$", "", line))
        if m:
            types.add(m.end())
            rows.append(line.strip()[:80])
            if "--" in line:
                cmts.add(line.index("--"))
    align = rows if len(rows) > 1 and (len(types) > 1 or len(cmts) > 1) else []
    rest = re.sub(r"^\s*\)?\s*as\b", "", code[as_i], flags=re.I)
    body = [c for c in [rest] + code[as_i + 1:] if c.strip()]
    wrap = []
    if not body or not re.match(r"\s*begin\b", body[0], re.I):
        wrap.append("as 다음에 begin 없음")
    if not body or not re.search(r"\bend\s*;?\s*$", body[-1], re.I):
        wrap.append("마지막 줄이 end 아님")
    ifs = [raw[i].strip()[:80] for i in range(as_i + 1, len(code)) if _FMT_IF.search(code[i])]
    return align, wrap, ifs


def check_sp_format(sp_name: str, defn: str):
    """Rule 36~38 (GC-084) — 호출측이 '신규 SP + 적용일 이후 생성' 을 판정한 뒤 부른다."""
    align, wrap, ifs = sp_format_hits(defn)
    if align:
        _fail("Low", f"[{sp_name}] 파라미터 타입·주석 시작 위치 세로 정렬 (GC-084 SP-PARAM-ALIGN)", align)
    else:
        _pass(f"[{sp_name}] 파라미터 세로 정렬")
    if wrap:
        _fail("Low", f"[{sp_name}] 본문을 as 다음 begin ~ 마지막 end 로 감싸기 (GC-084 SP-AS-BEGIN)", wrap)
    else:
        _pass(f"[{sp_name}] as 뒤 begin ~ end")
    if ifs:
        _fail("Low", f"[{sp_name}] if·else if 조건 소괄호 (GC-084 SP-IF-PAREN, {len(ifs)}줄)", ifs)
    else:
        _pass(f"[{sp_name}] if 조건 소괄호")


# ── 규칙 검사 (SP 1개) ────────────────────────────────────────────
def check_sp(sp_name: str, defn: str, reused: bool | None = None):
    """reused: True=재사용 SP(보호 — 헤더 규칙 미적용 + ALTER 흔적 검출), False=신규, None=판정 불가(신규 취급 + 흔적 검출)"""

    # ── Rule 1: 차세대_ 접두사 ──────────────────────────────────
    if not sp_name.startswith("차세대_"):
        _fail("Critical", f"SP명 차세대_ 접두사 없음: {sp_name}")

    # ── Rule 2: right join 금지 ──────────────────────────────────
    if re.search(r"\bright\s+join\b", defn, re.IGNORECASE):
        _fail("Critical", f"[{sp_name}] right join 사용 금지 (테이블 순서 바꿔 left outer join으로)")

    # ── Rule 3: SELECT INTO # 금지 (KI-043) ─────────────────────
    hits3 = re.findall(r"select\b.{1,80}?\binto\s+#\w+", defn, re.IGNORECASE | re.DOTALL)
    if hits3:
        _fail("High", f"[{sp_name}] SELECT INTO # 금지 — CTE/인라인 서브쿼리로 대체 (KI-043)",
              [h.strip()[:80] for h in hits3])
    else:
        _pass(f"[{sp_name}] SELECT INTO # 없음")

    # ── Rule 4: SQL 키워드 소문자 필수 ──────────────────────────
    # Python re는 기본 대소문자 구분 → 대문자 패턴만 탐지
    upper_violations = []
    for pattern, label in [
        (r"\bSELECT\s",       "SELECT"),
        (r"\bINNER\s+JOIN\b",  "INNER JOIN"),
        (r"\bINSERT\s+INTO\b", "INSERT INTO"),
        (r"\bDECLARE\s",       "DECLARE"),
        (r"^\s+IF\s+",         "IF"),
        (r"\bBEGIN\s*[\r\n]",  "BEGIN"),
        (r"\bISNULL\s*\(",     "ISNULL"),
        (r"\bGETDATE\s*\(\)",  "GETDATE"),
    ]:
        if re.search(pattern, defn, re.MULTILINE):
            upper_violations.append(label)
    if upper_violations:
        _fail("High", f"[{sp_name}] SQL 키워드 대문자 금지: {', '.join(upper_violations)}")
    else:
        _pass(f"[{sp_name}] SQL 키워드 소문자 준수")

    # ── Rule 5: 한글 변수명 금지 (@한글) ─────────────────────────
    defn_no_comments = re.sub(r'--[^\r\n]*', '', defn)  # 라인 주석 제거(헤더 이전 프로시저명 오탐 방지)
    kor_vars = list(set(re.findall(r"@[가-힣]\w*", defn_no_comments)))
    if kor_vars:
        _fail("High", f"[{sp_name}] 한글 변수명 금지: {', '.join(kor_vars[:5])}")
    else:
        _pass(f"[{sp_name}] 한글 변수명 없음")

    # ── Rule 6: INSERT INTO 스키마 누락 ─────────────────────────
    # insert into [영문테이블명] 에 스키마 없는 경우 (테이블 변수 @, #임시 제외)
    # 허용: appdb1.  /  appdb2.appdb2.  (cross-server 링크드서버 정규화 — ASIS 동일 테이블)
    # 위반: 스키마 접두사 없는 bare 테이블명 (KI-058)
    bad_inserts = re.findall(
        r"\binsert\s+into\s+(?!appdb1\.)(?!appdb2\.)(?![@#])([a-zA-Z_]\w*)",
        defn, re.IGNORECASE
    )
    if bad_inserts:
        _fail("High", f"[{sp_name}] insert into appdb1. 스키마 누락: {bad_inserts[:3]}")
    else:
        _pass(f"[{sp_name}] INSERT 스키마 준수")

    # ── Rule 7: set nocount on 필수 ─────────────────────────────
    #    GC-026: 재사용 SP 는 고칠 수 없다(ALTER 금지) → 막지 않고 알림(Low)만 남긴다. 신규·미판정 SP 는 그대로 High.
    #    REUSE_NOTICE_MARK 가 든 줄은 export-checklist 가 수령팀 안내 문안에 싣는다.
    if not re.search(r"\bnocount\s+on\b", defn, re.IGNORECASE):
        if reused is True:
            _fail("Low", f"[{sp_name}] set nocount on 누락 — {REUSE_NOTICE_MARK} · 수정하지 않음 · SP 담당자 확인 필요)")
        else:
            _fail("High", f"[{sp_name}] set nocount on 누락")
    else:
        _pass(f"[{sp_name}] set nocount on 존재")

    # ── Rule 8: DELETE FROM without WHERE ───────────────────────
    has_delete = False
    delete_ok  = True
    for m in re.finditer(r"\bdelete\s+from\s+\S+(.{0,400}?)(;|\bend\b|$)", defn, re.IGNORECASE | re.DOTALL):
        has_delete = True
        block = m.group(0)
        if "where" not in block.lower():
            _fail("Critical", f"[{sp_name}] DELETE FROM에 WHERE 절 없음 — 전체 삭제 위험")
            delete_ok = False
            break
    if has_delete and delete_ok:
        _pass(f"[{sp_name}] DELETE FROM WHERE 존재")

    # ── Rule 9: left join 축약 금지 ─────────────────────────────
    has_left_outer = bool(re.search(r"\bleft\s+outer\s+join\b", defn, re.IGNORECASE))
    has_left_abbrev = bool(re.search(r"\bleft\s+join\b", defn, re.IGNORECASE))
    if has_left_abbrev and not has_left_outer:
        cnt = len(re.findall(r"\bleft\s+join\b", defn, re.IGNORECASE))
        _fail("Low", f"[{sp_name}] left join 축약 금지 → left outer join 사용 ({cnt}건)")
    elif has_left_abbrev and has_left_outer:
        cnt = len(re.findall(r"\bleft\s+join\b", defn, re.IGNORECASE))
        _fail("Low", f"[{sp_name}] left join / left outer join 혼용 ({cnt}건 축약)")
    else:
        _pass(f"[{sp_name}] left outer join 표기 준수")

    # ── Rule 10: 감사 컬럼 순서 (iblyeog_id → dt → ip) ──────────
    # @iblyeog_* 파라미터 선언(시그니처)은 제외하고 컬럼 등장 위치만 비교
    # (파라미터명을 @iblyeog_ip 등으로 확정한 SP에서 구조적 FAIL 방지 — 2026-07-28 SOA005 오탐)
    if "_저장" in sp_name:
        def _col_pos(col: str) -> int:
            m = re.search(r"(?<!@)" + col, defn)
            return m.start() if m else -1
        id_p = _col_pos("iblyeog_id")
        dt_p = _col_pos("iblyeog_dt")
        ip_p = _col_pos("iblyeog_ip")
        if id_p > 0 and dt_p > 0 and ip_p > 0:
            if id_p < dt_p < ip_p:
                _pass(f"[{sp_name}] 감사 컬럼 순서 정상")
            else:
                _fail("Low", f"[{sp_name}] 감사 컬럼 순서 오류 → iblyeog_id, iblyeog_dt, iblyeog_ip 순 필요")

    # ── Rule 11: SP 헤더 주석 필수 + create or alter procedure 이후 위치 금지 ───────────
    #    GC-026: 재사용 SP 는 헤더 규칙 미적용 — 지적하면 갭 스캔/자동수정이 "헤더 정비" ALTER 를 하게 된다
    if reused is True:
        _skip(f"[{sp_name}] 재사용 SP — 헤더 규칙(Rule 11/17) 미적용 (GC-026 보호)")
    elif "/*" not in defn:
        _fail("Low", f"[{sp_name}] SP 헤더 주석 없음 (/*---*/ 형식 필수)")
    else:
        proc_pos   = defn.lower().find("procedure")
        header_pos = defn.find("/*")
        if proc_pos >= 0 and header_pos > proc_pos:
            _fail("Low", f"[{sp_name}] SP 헤더가 create or alter procedure 이후에 위치 — 바로 앞에 있어야 함")
        else:
            _pass(f"[{sp_name}] SP 헤더 주석 위치 정상")

    # ── Rule 12: _TEST 접미사 금지 ──────────────────────────────
    if sp_name.endswith("_TEST"):
        _fail("Low", f"[{sp_name}] _TEST 접미사 금지 — 운영 환경에 테스트 SP 배포 불가")

    # ── Rule 13: 허용 기능어 외 suffix 금지 (`_수정본` 접미는 떼고 판정 — GC-063) ─────
    parts  = strip_rev(sp_name).split("_")
    suffix = parts[-1] if parts else ""
    # _01, _02 숫자 인덱스는 그 앞 segment를 suffix로 사용
    if suffix.isdigit() and len(parts) >= 2:
        suffix = parts[-2]
    if suffix and not suffix.isdigit() and suffix not in ALLOWED_SUFFIXES and suffix != "TEST":
        _fail("Low", f"[{sp_name}] 비표준 기능어: _{suffix} (허용: 조회/저장/삭제/엑셀/출력)")

    # ── Rule 14: _조회/_삭제 SP @rowstate 파라미터 — 분기 수 기반 판정 (§3 전략 A) ────
    is_johoe = bool(re.search(r'_조회(_\d+)?$', strip_rev(sp_name)))
    is_sakje = strip_rev(sp_name).endswith('_삭제')
    if is_johoe or is_sakje:
        as_m = re.search(r'\bas\s*[\r\n]', defn, re.IGNORECASE)
        sig  = defn[:as_m.start()] if as_m else defn[:500]
        body = defn[as_m.end():] if as_m else ""
        sig_no_comments = re.sub(r'--[^\r\n]*', '', sig)  # 라인 주석 제거(헤더 이전 프로시저명 오탐 방지)
        if re.search(r'@rowstate\b', sig_no_comments, re.IGNORECASE):
            has_default = bool(re.search(r"@rowstate\s+\w+\s*(?:\(\s*\w+\s*\))?\s*=\s*'[^']+'", sig, re.IGNORECASE))
            # 본문(주석 포함) 내 서로 다른 @rowstate='X' 값 개수로 "의미 있는 분기"를 판단한다(§3).
            # else 분기는 명시적 비교가 없는 경우가 많아, 관례적 주석(예: "else -- @rowstate = 'S'")도 함께 카운트한다.
            branch_values = set(re.findall(r"@rowstate\s*=\s*'([^']+)'", body, re.IGNORECASE))
            branch_count = len(branch_values)
            if branch_count >= 2:
                # 전략 A(신규 표준, sp-content-rules.md §3): 다중분기는 필수 파라미터(기본값 없음)여야 함.
                # 기본값 부여는 KI-007 500 회피용 구식 패턴(4.4%) — 신규/변경 SP는 금지.
                if has_default:
                    _fail("High", f"[{sp_name}] 다중분기(@rowstate {branch_count}개: {sorted(branch_values)})인데 기본값 부여 — 전략 A(§3) 미준수, 필수 파라미터로 변경 필요")
                else:
                    _pass(f"[{sp_name}] @rowstate 필수 파라미터 — 다중분기 {branch_count}개 표준 준수(전략 A)")
            else:
                # 단일분기 이하(가드성 분기 포함): 기존 KI-007 예외 로직 유지
                if has_default:
                    _pass(f"[{sp_name}] @rowstate 선택 파라미터 (KI-007 예외 허용)")
                else:
                    _fail("High", f"[{sp_name}] _조회/_삭제 SP @rowstate 금지 — KI-007 예외(기본값='A')만 허용, SPEC 명시 필요")
        else:
            _pass(f"[{sp_name}] @rowstate 없음 (정상)")

    # ── Rule 15: full join 금지 (§8) ────────────────────────────
    full_join_hits = re.findall(r"\bfull\s+(?:outer\s+)?join\b", defn, re.IGNORECASE)
    if full_join_hits:
        _fail("High", f"[{sp_name}] full join 금지 ({len(full_join_hits)}건) → union all로 대체")
    else:
        _pass(f"[{sp_name}] full join 없음")

    # ── Rule 16: 결과 컬럼 한글 alias 금지 (§5) ─────────────────
    _clean = re.sub(r'--[^\n]*', '', defn)
    _clean = re.sub(r"'[^']*'", "''", _clean)
    kor_alias_hits = re.findall(
        r'\b([a-zA-Z0-9_]+)\s+([가-힣][가-힣_a-zA-Z0-9]*)\s*[,\r\n]',
        _clean,
    )
    if kor_alias_hits:
        _fail("High", f"[{sp_name}] 결과 컬럼 한글 alias 금지 — Dapper null 반환 위험",
              [f"{a} {b}" for a, b in kor_alias_hits[:3]])
    else:
        _pass(f"[{sp_name}] 결과 컬럼 한글 alias 없음")

    # ── Rule 17: SP 헤더 필수 항목 ('이전 프로시저명', '작성일자') — 재사용 SP 제외 (GC-026)
    if reused is not True and "/*" in defn:
        hdr_m = re.search(r'/\*.*?\*/', defn, re.DOTALL)
        if hdr_m:
            hdr     = hdr_m.group(0)
            missing = [f for f in ("이전 프로시저명", "작성일자") if f not in hdr]
            if missing:
                _fail("Low", f"[{sp_name}] SP 헤더 항목 누락: {', '.join(missing)}")
            else:
                _pass(f"[{sp_name}] SP 헤더 필수 항목 존재")

    # ── Rule 18: CASE 단독 줄 금지 (§9) ─────────────────────────
    case_solo = re.findall(r'^\s*case\s*$', defn, re.MULTILINE | re.IGNORECASE)
    if case_solo:
        _fail("Low", f"[{sp_name}] CASE 단독 줄 금지 ({len(case_solo)}건) — 'case when' 같은 줄 시작 필수")
    else:
        _pass(f"[{sp_name}] CASE 포매팅 정상")

    # ── Rule 20 (GC-026 · scan_rule=SP-REUSE-ALTER): 재사용 SP 에 마이그레이션 ALTER 흔적 ─
    #    재사용 SP(다른 화면 Repository 가 호출)의 헤더에 "수 정 자: 마이그레이션(갭 스캔)" / "수정이력: ... 로직 변경 없음"
    #    등 자동수정 흔적이 있으면 High — 사람(SP 소유자)에게 원복/확인을 요청해야 한다. 신규 SP 는 대상 아님.
    if reused is not False:
        hits20 = reuse_alter_hits(defn)
        if hits20:
            who = "재사용 SP" if reused is True else "재사용 여부 미판정 SP"
            _fail("High", f"[{sp_name}] {who}에 마이그레이션 ALTER 흔적 — 원복·소유자 확인 필요 (GC-026 SP-REUSE-ALTER)", hits20)
        elif reused is True:
            _pass(f"[{sp_name}] 재사용 SP — 마이그레이션 ALTER 흔적 없음 (GC-026)")


# ── page_sp_mapping 미생성 SP 검증 ───────────────────────────────
def check_page_sp_mapping(tobe_id: str):
    """migration.db page_sp_mapping에 등록된 SP가 MSSQL에 실제 존재하는지 검증"""
    import sqlite3 as _sqlite3
    from pathlib import Path as _Path

    db_path = _Path(__file__).resolve().parent.parent / "state" / "migration.db"
    if not db_path.exists():
        _skip("page_sp_mapping 미생성 SP 검증 (migration.db 없음)")
        return

    lite = _sqlite3.connect(str(db_path))
    lite.row_factory = _sqlite3.Row
    rows = lite.execute(
        "SELECT tobe_id, sp_role, sp_name FROM page_sp_mapping WHERE tobe_id LIKE ?",
        (f"{tobe_id}%",),
    ).fetchall()
    lite.close()

    if not rows:
        _skip("page_sp_mapping 미생성 SP 검증 (매핑 없음)")
        return

    try:
        conn = pymssql.connect(**DB_CONFIG)
        cur  = conn.cursor()
        cur.execute("SELECT name FROM sys.procedures WHERE name LIKE N'차세대_%'")
        existing = {r[0] for r in cur.fetchall()}
        conn.close()
    except Exception as e:
        _skip(f"page_sp_mapping 미생성 SP 검증 (MSSQL 연결 실패: {e})")
        return

    missing = []
    for row in rows:
        raw       = row["sp_name"]
        proc_name = raw.split(".")[-1].strip("[]")
        if proc_name not in existing:
            missing.append(f"{row['tobe_id']}/{row['sp_role']}: {proc_name}")

    total = len(rows)
    if missing:
        _fail("SP", f"page_sp_mapping 미생성 SP ({len(missing)}/{total}건)", missing)
    else:
        _pass(f"page_sp_mapping 매핑 SP 전체 생성 확인 ({total}건)")


# ── 메인 ─────────────────────────────────────────────────────────
def parse_cli(argv: list[str]) -> tuple[str, str | None, list[str] | None]:
    """(tobe_id, tobe_root, names). `--names SP1 SP2 …` 뒤는 전부 SP 이름 — 없으면 names=None(기존 Repository 추출 모드).

    --names 모드: Repository 가 아직 없는 Phase 2c 직후용(LangGraph sp_check). tobe_root 는 재사용 판정에만 쓴다.
    """
    names = None
    if "--names" in argv:
        k = argv.index("--names")
        names = [n for n in argv[k + 1:] if n.strip()]
        argv = argv[:k]
        if not names:
            raise ValueError("--names 뒤에 SP 이름이 없음")
    if not argv:
        raise ValueError("TOBE_ID 없음")
    return argv[0], (argv[1] if len(argv) > 1 else None), names


def main():
    try:
        tobe_id, tobe_root, names = parse_cli(sys.argv[1:])
    except ValueError as e:
        print(f"인자 오류: {e}")
        print("사용법: python sp-checker.py <TOBE_ID> [TOBE_ROOT] [--names SP1 SP2 ...]")
        print("예시:   python sp-checker.py VJC003 C:\\\\LegacySolution2026")
        sys.exit(1)
    # --names 모드는 Repository 기반 규칙(Rule 31·33·HTML 렌더 판정)을 돌리지 않는다 — 생성 전이라 엉뚱한(이전) 파일을 볼 수 있다
    repo_root = None if names else tobe_root

    print(f"{BOLD}{CYAN}[SP] SP 원문 검증 (MSSQL): {tobe_id}{NC}")
    print()

    # ── SP 목록 수집 ────────────────────────────────────────────
    try:
        if names:
            sp_names = names
            print(f"  --names 로 지정된 SP: {len(sp_names)}개")
            for name in sp_names:
                print(f"    - {name}")
            print()
            sps = fetch_sps_by_names(sp_names)
        elif tobe_root:
            sp_names = extract_sp_names_from_repo(tobe_id, tobe_root)
            if not sp_names:
                print(f"  {YELLOW}SKIP{NC} {tobe_id}Repository.cs에서 SP명을 찾을 수 없음")
                print(f"SP_RESULT: PASS=0 FAIL=0 SKIP=1 CH=0")
                sys.exit(0)
            print(f"  Repository.cs에서 추출한 SP: {len(sp_names)}개")
            for name in sp_names:
                print(f"    - {name}")
            print()
            sps = fetch_sps_by_names(sp_names)
        else:
            # TOBE_ROOT 없음: LIKE fallback
            sps = fetch_sps_by_like(tobe_id)

    except Exception as e:
        print(f"  {YELLOW}SKIP{NC} MSSQL 연결 실패 — {e}")
        print(f"SP_RESULT: PASS=0 FAIL=0 SKIP=1 CH=0")
        sys.exit(0)

    if not sps:
        print(f"  {YELLOW}SKIP{NC} {tobe_id} 관련 SP 없음")
        print(f"SP_RESULT: PASS=0 FAIL=0 SKIP=1 CH=0")
        sys.exit(0)

    author, author_src = expected_author_src(tobe_id)
    funcs_lower, program_nms = fetch_style_context(tobe_id)
    if not funcs_lower:
        _skip("레거시 함수 규칙(Rule 24, GC-039) — 함수 목록 조회 실패, 미판정")
    renders_html = page_renders_html(tobe_id, repo_root)
    _sig_cache: dict = {}

    def sig_same(a: str, b: str):
        """두 함수의 파라미터 타입 목록이 같은가 (GC-039). 조회 실패면 None."""
        key = (a, b)
        if key not in _sig_cache:
            try:
                c = pymssql.connect(**DB_CONFIG); k = c.cursor()
                sigs = []
                for n in (a, b):
                    k.execute("SELECT t.name FROM sys.parameters p JOIN sys.types t ON t.user_type_id = p.user_type_id"
                              " WHERE p.object_id = OBJECT_ID(%s) ORDER BY p.parameter_id", ("appdb1." + n,))
                    sigs.append([r[0] for r in k.fetchall()])
                c.close()
                _sig_cache[key] = sigs[0] == sigs[1]
            except Exception:
                _sig_cache[key] = None
        return _sig_cache[key]
    print(f"  DB 조회 결과: {len(sps)}개 SP  (담당자: {author or '미확인'} · {author_src})")
    if author_src == "no-index" or author_src.startswith("error"):
        print(f"  {YELLOW}WARN{NC} 프로그램 목록 인덱스 없음/오류 — 작성자 규칙(Rule 23) 미판정. /findpage sync 후 재실행 권장")
    print()

    for row in sps:
        sp_name = row["sp_name"]
        defn    = row.get("def") or ""
        if row.get("not_deployed"):
            _skip(f"[{sp_name}] DB에 없음 — 미배포 SP")
        else:
            reused = is_reused_sp(sp_name, tobe_id, tobe_root)
            if reused is True:
                print(f"  {CYAN}[재사용 SP]{NC} {sp_name} — 다른 화면 호출: {', '.join(find_other_callers(sp_name, tobe_id, tobe_root)[:3])} (GC-026 보호)")
            check_sp(sp_name, defn, reused)
            cdt = row.get("create_dt") or ""
            if reused is True:
                pass  # GC-026 보호 — 표기 규칙 미적용
            elif cdt and cdt < GC_STYLE_FROM:
                _skip(f"[{sp_name}] 표기 규칙(Rule 21~28) — {cdt} 생성 SP, 적용일 {GC_STYLE_FROM} 이전 (소급 안 함)")
            else:
                check_style_rules(sp_name, defn, author, funcs_lower, program_nms, renders_html, sig_same)
            if reused is not True and cdt and cdt >= GC_PARAM_FROM:
                check_param_naming(sp_name, defn)   # Rule 29·30 (GC-052)
            if reused is not True and cdt and cdt >= GC_DUP_FROM:
                check_dup_equiv(sp_name, defn, cdt)  # Rule 32 (GC-053)
            if reused is not True and cdt and cdt >= GC_SPFMT_FROM:
                check_sp_format(sp_name, defn)       # Rule 36~38 (GC-084)
            if sp_name.endswith(REV_SUFFIX):
                check_revision_note(sp_name, defn, tobe_id)  # Rule 34 (GC-063)
        print()

    # ── Rule 33: 프로그램 목록 정답지 대조 (GC-054 SP-PL-MISMATCH) ─────
    if repo_root:
        print(f"  {CYAN}[SP-PL-MISMATCH] 프로그램 목록 TO-BE프로시저명 대조{NC}")
        check_pl_mismatch(tobe_id, sp_names, repo_root)
        print()

    # ── Rule 35: Repository isadmin 고정값 (GC-064 ISADMIN-HARDCODED) ─────
    if not names and repo_root:
        print(f"  {CYAN}[ISADMIN-HARDCODED] Repository isadmin 고정값 검사{NC}")
        check_isadmin_hardcoded(tobe_id, repo_root)
        print()

    # ── Rule 31: Repository '' 전달 ↔ SP NULL 분기 (GC-049 · KI-091) ─────
    if not names:
        print(f"  {CYAN}[REPO-EMPTY-VS-NULL] 빈 값 전달 방식 검증{NC}")
        check_empty_vs_null(tobe_id, repo_root, [r for r in sps if not r.get("not_deployed")])
        print()

    # ── page_sp_mapping 미생성 SP 검증 ─────────────────────────
    print(f"  {CYAN}[page_sp_mapping] 미생성 SP 검증{NC}")
    check_page_sp_mapping(tobe_id)
    print()

    print(f"SP 검증 소계: {GREEN}PASS {PASS_CNT}{NC}  {RED}FAIL {FAIL_CNT}{NC}  {YELLOW}SKIP {SKIP_CNT}{NC}")
    print(f"SP_RESULT: PASS={PASS_CNT} FAIL={FAIL_CNT} SKIP={SKIP_CNT} CH={CH_CNT}")

    sys.exit(1 if FAIL_CNT > 0 else 0)


if __name__ == "__main__":
    main()
