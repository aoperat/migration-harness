#!/usr/bin/env python3
"""tools/sp-signature.py — TOBE SP 실측 시그니처 추출 (GC-055 — 생성 순서 역전의 단일 원천)

2c(SP) 가 끝난 뒤 DB 에서 **파라미터·결과 컬럼·타입·@rowstate 분기** 를 실측해 JSON 으로 남긴다.
2a(백엔드)·2b(프론트) 는 SPEC 산문이 아니라 이 파일로 익명객체·DTO·TS interface 를 맞추고,
sig-compare.py 가 생성 결과를 같은 파일과 대조한다 (작업자 수정 1~4위 = SP↔코드 불일치 원천 제거).

사용:
  python tools/sp-signature.py --names SP1 SP2 ... [--out path] [--json]
  python tools/sp-signature.py <TOBE_ID> <TOBE_ROOT> [--out path] [--json]   # Repository 호출 SP 자동 수집
출력 요약줄: SPSIG_RESULT: SP=n OK=n MISSING=n UNCERTAIN=n MULTI=n
exit 0 (DB 연결 실패·pymssql 없음은 exit 0 + SKIP — 생성 흐름을 막지 않는다)
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
else:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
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

_BARE = re.compile(r"^\[?appdb1\]?\.(\[?(appdb1|dbo)\]?\.)?|^\[?dbo\]?\.", re.I)
_SIG_DEFAULT = re.compile(r"@(\w+)\s+[\w\(\), ]+?\s*=\s*", re.I)
_ROWSTATE_LIT = re.compile(r"@rowstate\s*(?:=|in)\s*\(?\s*N?'([A-Za-z0-9,\s]+)'", re.I)
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)


def bare(n: str) -> str:
    n = n.strip()
    n = _BARE.sub("", n)
    return n.strip("[]")


def repo_sp_names(tobe_id: str, tobe_root: str) -> list[str]:
    """{TOBE_ID}Repository*.cs 정확 파일만 (접두 매칭 함정 회피)."""
    import glob
    root = tobe_root.replace("\\", "/")
    rx = re.compile(r'"(?:\[appdb1\]\.\[|appdb1\.)(차세대_[^"\]]+)[\]"]', re.I)
    out: list[str] = []
    for f in glob.glob(f"{root}/**/{tobe_id}Repository*.cs", recursive=True):
        try:
            for m in rx.finditer(open(f, encoding="utf-8", errors="replace").read()):
                n = m.group(1).strip()
                if n not in out:
                    out.append(n)
        except OSError:
            pass
    return out


def code_only(defn: str) -> str:
    """블록 주석 제거 + 줄 주석 제거 (본문 휴리스틱용)."""
    s = _BLOCK_COMMENT.sub("", defn)
    return "\n".join(ln.split("--", 1)[0] for ln in s.splitlines())


def signature_text(defn: str) -> str:
    """CREATE … AS 사이(파라미터 선언부)."""
    s = code_only(defn)
    m = re.search(r"\bproc(?:edure)?\b.*?\bas\b", s, re.I | re.S)
    return m.group(0) if m else ""


def select_count(defn: str, has_rowstate: bool) -> tuple[int, bool]:
    """최상위 SELECT 문 개수 휴리스틱 — insert…select·서브쿼리·변수 대입(select @x=)·select into 제외.
    파라미터로 분기하는 SP(@rowstate 뿐 아니라 `if @type = …` 류 — SIB010 @type 10분기·VCB005 @gubun 6분기 실측)는
    분기마다 SELECT 가 있으므로 다중 결과셋으로 보지 않는다."""
    s = code_only(defn)
    lines = s.splitlines()
    cnt = 0
    prev = ""
    for ln in lines:
        t = ln.strip()
        if not t:
            continue
        # union/except/intersect 로 이어지는 SELECT 는 같은 결과셋 (VCJ003 조회 SP: 서브쿼리 안 `union all` 다음 줄 — 다중 결과셋 오탐 실증)
        joined = bool(re.search(r"\b(union(\s+all)?|except|intersect)\s*$", prev, re.I))
        if re.match(r"select\b", t, re.I) and not re.match(r"select\s+@", t, re.I) \
                and not re.search(r"\binto\s+#", t, re.I) and not joined \
                and not prev.rstrip().endswith("(") and not re.match(r"insert\b", prev, re.I):
            cnt += 1
        prev = t
    param_branch = has_rowstate or bool(re.search(r"\bif\s*\(?\s*@\w+\s*(=|in\b|<>|!=)", s, re.I))
    return cnt, (cnt > 1 and not param_branch)


def regex_columns(defn: str) -> list[dict]:
    """describe 실패 시 폴백 — 첫 SELECT 목록의 alias (`as x` / `x =`) 만 긁는다. 타입 불명."""
    s = code_only(defn)
    m = re.search(r"\bselect\b(.*?)\bfrom\b", s, re.I | re.S)
    if not m:
        return []
    body = m.group(1)
    cols: list[dict] = []
    for part in re.split(r",(?![^()]*\))", body):
        part = part.strip()
        if not part or part.startswith("@"):
            continue
        a = re.search(r"\bas\s+\[?(\w+)\]?\s*$", part, re.I)
        if a:
            name = a.group(1)
        elif re.match(r"^\[?(\w+)\]?\s*=", part):
            name = re.match(r"^\[?(\w+)\]?\s*=", part).group(1)
        else:
            name = part.split(".")[-1].strip("[] ")
            if not re.fullmatch(r"\w+", name):
                continue
        cols.append({"name": name, "type": None, "nullable": None})
    return cols


# ── SP smell (실데이터·보안 확인 항목 — 코드가 매번 뽑아 LLM 편차를 없앤다) ──
_IDENT = r"[\w.\[\]]+"
_CONV_SHORT = re.compile(rf"convert\s*\(\s*n?(?:var)?char\s*\(\s*0*(\d+)\s*\)\s*,\s*({_IDENT})\s*[,)]", re.I)
_DECRYPT_FN = re.compile(r"(?:\w+\.)?(sf_차세대_공통_암호화관리_복호화|fn_차세대_공통_decrypt\w*|decrypt_siv\w*|siv_decrypt\w*)\s*\(", re.I)
_CMP_BEFORE = re.compile(r"\b(?:on|and|or|where|when|if)\b\s*\(*\s*[\w.\[\]@]+\s*(?:=|<>|!=)\s*$", re.I)
_CMP_AFTER = re.compile(r"^\s*(?:=|<>|!=|like\b)", re.I)
_FOUR_PART = re.compile(r"\b(?:from|join)\s+(\[?\w+\]?\.\[?\w+\]?\.\[?\w+\]?\.\[?\w+\]?)", re.I)


def _call_end(s: str, open_idx: int) -> int:
    """open_idx 위치 '(' 의 짝 ')' 다음 인덱스 (못 찾으면 -1)."""
    depth = 0
    for i in range(open_idx, len(s)):
        if s[i] == "(":
            depth += 1
        elif s[i] == ")":
            depth -= 1
            if depth == 0:
                return i + 1
    return -1


def detect_smells(defn: str) -> list[dict]:
    """SP 본문 휴리스틱 smell — 확정 결함이 아니라 '실데이터·보안 확인 필요' 항목 (severity=check)."""
    s = code_only(defn or "")
    smells: list[dict] = []

    def add(kind: str, where: str, detail: str) -> None:
        if not any(x["kind"] == kind and x["where"] == where for x in smells):
            smells.append({"kind": kind, "where": where, "detail": detail, "severity": "check"})

    # date-truncate — 같은 식별자: SELECT 는 convert(char(≤8), X), WHERE/JOIN 은 replace(X,'-','')
    for m in _CONV_SHORT.finditer(s):
        n, x = int(m.group(1)), m.group(2)
        if n > 8 or x.lower() in ("replace", "getdate"):
            continue
        if re.search(rf"replace\s*\(\s*{re.escape(x)}\s*,\s*'-'\s*,\s*''\s*\)", s, re.I):
            add("date-truncate", x, f"{x}: 표시는 convert(char({n}), {x}), 조건은 replace({x},'-','') — 원본이 구분자 포함(yyyy-MM-dd) 형식이면 "
                                    "표시가 잘릴 수 있음. 실데이터 형식 확인")

    # decrypt-join — 복호화 함수 호출 결과를 비교식에 사용
    calls, cmp_calls = [], []
    for m in _DECRYPT_FN.finditer(s):
        end = _call_end(s, m.end() - 1)
        if end < 0:
            continue
        calls.append((m.start(), end))
        if _CMP_AFTER.match(s[end:end + 12]) or _CMP_BEFORE.search(s[max(0, m.start() - 80):m.start()]):
            cmp_calls.append((m.start(), end))
            add("decrypt-join", m.group(1), f"{m.group(1)} 결과를 비교식에 사용 — 복호화 결과 형식(하이픈·길이)이 상대 컬럼 형식과 같은지 실데이터 1건 확인 필요; "
                                          "@isadmin 의존 시 비관리자 0건 가능")

    # isadmin-gate — @isadmin 이 복호화 함수 인자로만 쓰이고 복호화 값이 결과 컬럼에 없음
    if calls and len(cmp_calls) == len(calls):
        rest, last = [], 0
        for st, en in calls:
            rest.append(s[last:st])
            last = en
        rest.append(s[last:])
        body_wo_calls = "".join(rest)
        in_args = any(re.search(r"@isadmin\b", s[st:en], re.I) for st, en in calls)
        sig_end = re.search(r"\bas\b", body_wo_calls, re.I)
        after_sig = body_wo_calls[sig_end.end():] if sig_end else body_wo_calls
        if in_args and not re.search(r"@isadmin\b", after_sig, re.I):
            add("isadmin-gate", "@isadmin", "@isadmin 을 복호화 함수 인자로만 쓰고 결과 컬럼엔 복호화 값이 없음 — Repository 가 isadmin 을 상수 true 로 "
                                          "고정하는지 확인(관리자 플래그 우회 여부 보안 검토)")

    # linked-server — 4부 이름
    for m in _FOUR_PART.finditer(s):
        name = m.group(1).replace("[", "").replace("]", "")
        add("linked-server", name, f"{name}: 링크드 서버 의존 — 운영/개발 환경 차이·권한 확인")
    return smells


def fetch(cur, name: str) -> dict:
    out = {"name": name, "exists": False, "params": [], "columns": [], "columns_source": "none",
           "uncertain": False, "describe_error": None, "selectCount": 0, "multiResult": False,
           "rowstates": [], "smells": [], "create_date": None, "modify_date": None}
    cur.execute("SELECT p.object_id, CONVERT(varchar(10),p.create_date,23), CONVERT(varchar(10),p.modify_date,23), m.definition "
                "FROM sys.procedures p JOIN sys.sql_modules m ON m.object_id=p.object_id WHERE p.name=%s", (name,))
    row = cur.fetchone()
    if not row:
        return out
    oid, cdt, mdt, defn = row
    out.update(exists=True, create_date=cdt, modify_date=mdt)
    # 파라미터 — 기본값 유무는 T-SQL 이라 sys.parameters 에 안 실려 선언부에서 파싱
    sig = signature_text(defn or "")
    defaults = {m.group(1).lower() for m in _SIG_DEFAULT.finditer(sig)}
    cur.execute("SELECT p.name, t.name, p.max_length, p.is_output FROM sys.parameters p "
                "JOIN sys.types t ON t.user_type_id=p.user_type_id WHERE p.object_id=%s ORDER BY p.parameter_id", (oid,))
    body = code_only(defn or "")
    for pn, tn, ml, isout in cur.fetchall():
        nm = pn.lstrip("@")
        # NULL 가드: 프레임워크(DapperRepository.GetFilteredParametersAsync)는 Repository 가 안 넘긴 파라미터에 NULL 을 넣는다.
        # 본문이 isnull/is null/nullif/coalesce/='' 로 받아 주면 미전달이 치명적이지 않다 → sig-compare 가 Low 로 낮춘다.
        guarded = bool(re.search(rf"(isnull|nullif|coalesce)\s*\(\s*@{re.escape(nm)}\b|@{re.escape(nm)}\s+is\s+(not\s+)?null|@{re.escape(nm)}\s*(=|<>)\s*''", body, re.I))
        out["params"].append({"name": nm, "type": tn, "max_length": ml, "output": bool(isout),
                              "has_default": nm.lower() in defaults, "null_guarded": guarded})
    # 결과 컬럼 — describe 우선, 실패 시 본문 alias 폴백
    try:
        cur.execute("SELECT name, system_type_name, is_nullable, error_message "
                    "FROM sys.dm_exec_describe_first_result_set_for_object(%s, 0)", (oid,))
        rows = cur.fetchall()
        err = next((r[3] for r in rows if r[3]), None)
        if err or not rows or all(r[0] is None for r in rows):
            out["describe_error"] = err or "no-result-set"
            cols = regex_columns(defn or "")
            out["columns"], out["columns_source"], out["uncertain"] = cols, ("regex" if cols else "none"), bool(cols)
        else:
            out["columns"] = [{"name": r[0], "type": r[1], "nullable": bool(r[2])} for r in rows if r[0]]
            out["columns_source"] = "describe"
    except Exception as e:  # noqa: BLE001 — describe 권한·버전 문제도 폴백
        out["describe_error"] = f"{type(e).__name__}: {e}"
        cols = regex_columns(defn or "")
        out["columns"], out["columns_source"], out["uncertain"] = cols, ("regex" if cols else "none"), bool(cols)
    has_rs = any(p["name"].lower() == "rowstate" for p in out["params"])
    out["selectCount"], out["multiResult"] = select_count(defn or "", has_rs)
    lits: list[str] = []
    for m in _ROWSTATE_LIT.finditer(code_only(defn or "")):
        for v in m.group(1).split(","):
            v = v.strip()
            if v and v not in lits:
                lits.append(v)
    out["rowstates"] = lits
    out["smells"] = detect_smells(defn or "")
    return out


def compact(sig: dict) -> str:
    """프롬프트 주입용 한 줄 요약 — SP: @p1(type) … → col1(type), col2 …"""
    lines = []
    for s in sig["sps"]:
        if not s["exists"]:
            lines.append(f"- {s['name']}: (DB 에 없음)")
            continue
        ps = ", ".join(f"@{p['name']}:{p['type']}{'=def' if p['has_default'] else ''}" for p in s["params"]) or "(없음)"
        cs = ", ".join(f"{c['name']}:{c['type'] or '?'}" for c in s["columns"]) or "(결과셋 없음)"
        tag = []
        if s["rowstates"]:
            tag.append(f"rowstate 분기 {'/'.join(s['rowstates'])}")
        if s["multiResult"]:
            tag.append(f"다중 결과셋 {s['selectCount']}개(GetProcMultiTable)")
        if s["uncertain"]:
            tag.append("컬럼 타입 불명(본문 alias 폴백)")
        for sm in s.get("smells") or []:
            tag.append(f"smell:{sm['kind']}({sm['where']})")
        lines.append(f"- {s['name']}\n    params: {ps}\n    columns: {cs}" + (f"\n    note: {'; '.join(tag)}" if tag else ""))
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pos", nargs="*", help="<TOBE_ID> <TOBE_ROOT>  (--names 미사용 시)")
    ap.add_argument("--names", nargs="*", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true", help="JSON 전체를 stdout 에")
    a = ap.parse_args()

    tobe_id = a.pos[0] if a.pos else ""
    if a.names:
        names = [bare(n) for n in a.names if n.strip()]
    elif len(a.pos) >= 2:
        names = repo_sp_names(a.pos[0], a.pos[1])
    else:
        print("사용법: sp-signature.py --names SP... | <TOBE_ID> <TOBE_ROOT>", file=sys.stderr)
        return 2
    result = {"tobe_id": tobe_id, "generated_at": dt.datetime.now().isoformat(timespec="seconds"), "sps": []}
    try:
        import pymssql  # noqa: F401
    except ImportError:
        print("  SKIP SP 시그니처 — pymssql 미설치")
        print("SPSIG_RESULT: SP=0 OK=0 MISSING=0 UNCERTAIN=0 MULTI=0 SKIP=1")
        return 0
    try:
        import pymssql
        con = pymssql.connect(**DB_CONFIG)
        cur = con.cursor()
        for n in dict.fromkeys(names):
            result["sps"].append(fetch(cur, n))
        con.close()
    except Exception as e:  # noqa: BLE001
        print(f"  SKIP SP 시그니처 — DB 연결 실패: {e}")
        print("SPSIG_RESULT: SP=0 OK=0 MISSING=0 UNCERTAIN=0 MULTI=0 SKIP=1")
        return 0
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(1 for s in result["sps"] if s["exists"])
    miss = [s["name"] for s in result["sps"] if not s["exists"]]
    unc = [s["name"] for s in result["sps"] if s["uncertain"]]
    multi = [s["name"] for s in result["sps"] if s["multiResult"]]
    smell_n = sum(len(s.get("smells") or []) for s in result["sps"])
    if a.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(compact(result))
        if miss:
            print(f"  MISSING: {', '.join(miss)}")
    print(f"SPSIG_RESULT: SP={len(result['sps'])} OK={ok} MISSING={len(miss)} UNCERTAIN={len(unc)} MULTI={len(multi)} SMELL={smell_n}"
          + (f" OUT={a.out}" if a.out else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
