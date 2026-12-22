#!/usr/bin/env python3
"""tools/sp-retrofit.py — 이미 넘긴 마이그레이션 SP 표기 소급 보정 (GC-037·038·036·039·041·042, 2026-10-29)

사용법:
  python tools/sp-retrofit.py <TOBE_ROOT> --dry-run [--out DIR]   # 변경 diff 만 생성
  python tools/sp-retrofit.py <TOBE_ROOT> --apply   [--out DIR]   # 원본 백업 후 create or alter 실행

대상: tracker 페이지 소스(.cs 전체 — Repository·Service 등)가 호출하는 차세대_ SP 중
  - 다른(트래커 밖) 화면도 호출하는 SP 제외 (GC-026 재사용 SP 불가침)
  - 마이그레이션 전부터 있던 SP 제외 (GC-026) — 생성일이 가장 먼저 완료된 호출 페이지의 완료일보다
    PREEXIST_DAYS 일 넘게 앞서거나, 그 페이지 SPEC 이 "이미 DB에 존재/기존 재사용" 으로 적은 SP
  - 오늘 수정된 SP 제외 (누군가 작업 중 — 충돌 방지)
  - 머리 주석에 수정이력을 남길 자리가 없는 SP 제외 (흔적 없는 ALTER 금지)
보정(의미 불변 텍스트 변환만):
  R37 appdb1.appdb1. → appdb1.            R38 alias 주석 간격 한 칸
  R36 작성자 공란 → 프로그램 목록 담당자       R39 레거시 함수 → 차세대판(시그니처 동일만)
  R41 raiserror/throw 메시지의 <br> 제거       R42 단순 CASE → case when X = v
로직 변경이 필요한 HTML 데이터 태그·동적 SQL·SP 이름 변경은 하지 않는다.
"""
import argparse, datetime as dt, difflib, glob, importlib.util, json, os, re, sqlite3, sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
spec = importlib.util.spec_from_file_location("spc", HERE / "sp-checker.py")
spc = importlib.util.module_from_spec(spec); spec.loader.exec_module(spc)
spec2 = importlib.util.spec_from_file_location("pl", HERE / "program-list" / "pl.py")
pl = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(pl)
TODAY = dt.date.today()
PREEXIST_DAYS = 1
# TOBE 소스의 SP 호출 문자열: "차세대_X" / "appdb1.차세대_X" / "appdb1.[차세대_X]" / "[appdb1].[차세대_X]" / "[dbo].차세대_X"
_SP_REF = re.compile(r'"(?:\[?(?:appdb1|dbo)\]?\.)?\[?(차세대_[^"\[\]\r\n]+?)\]?"')
# SPEC 에서 "이미 있는 SP" 를 뜻하는 표현 (해당 SP 이름이 있는 줄 기준)
_SPEC_EXISTING = re.compile(r"이미\s*(?:DB에\s*)?존재|기존\s*(?:배포\s*)?(?:SP\s*)?재사용|기존\s*SP\s*호출|신규\s*생성\s*(?:금지|불필요)|재사용\s*확정")
# SPEC 에서 "이 마이그레이션이 만든 SP" 를 뜻하는 표현 (형제 페이지가 만든 SP 를 다른 형제가 "기존" 이라 적는 경우 구분)
_SPEC_NEW = re.compile(r"신규\s*\(?\s*Phase\s*2c|\*\*신규\s*(?:\(|\*\*)|\|\s*\**신규\**\s*\|")
_SPEC_NEW_NEG = re.compile(r"신규\s*(?:SP\s*는?\s*)?(?:생성\s*)?(?:금지|불필요|만들지)")
# 수령팀 소급 감사(sp-reuse-audit.py, sp-checker Rule 20)가 인식하는 이력 표지
HISTORY_TAG = "/표준보정/"


# ── 같은 길이 마스킹: 주석·문자열을 공백/x 로 덮어 위치 보존 ─────────────────
def mask(sql: str) -> str:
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


def fix_double_schema(sql):
    m = mask(sql); out = sql; edits = []
    for mt in re.finditer(r"(\[appdb1\]|\bappdb1)\s*\.\s*(\[appdb1\]|appdb1)\s*\.", m, re.I):
        edits.append((mt.start(), mt.end(), mt.group(1) + "."))
    for s, e, r in reversed(edits): out = out[:s] + r + out[e:]
    return out, len(edits)


def fix_alias_comment(sql):
    lines = sql.split("\n"); ml = mask(sql).split("\n"); cnt = 0
    for i, (raw, mk) in enumerate(zip(lines, ml)):
        if raw.lstrip().startswith("--"): continue
        # 주석 시작 위치는 원문 기준(마스크는 주석도 지움) → 코드부 마스크로 alias 찾고, 원문에서 그 뒤 '--' 위치 사용
        for mt in re.finditer(r"\bas[ \t]+(\[?[A-Za-z_]\w*\]?)((?:[ \t]*,)?)", mk, re.I):
            if spc._TABLE_ALIAS_CTX.search(mk[:mt.start()]): continue
            rest = raw[mt.end():]
            g = re.match(r"([ \t]*)--", rest)
            if not g: continue          # cast(x as int) 처럼 앞쪽 as — 실제 alias 는 뒤에 있음
            if g.group(1) != " ":
                lines[i] = raw[:mt.end()] + " " + rest[len(g.group(1)):]
                cnt += 1
            break
    return "\n".join(lines), cnt


def header_span(sql):
    """create procedure 앞 머리 주석 영역 (블록 /* */ 이든 -- 줄 주석이든)."""
    mt = re.search(r"\bcreate\s+(?:or\s+alter\s+)?proc(?:edure)?\b", mask(sql), re.I)
    return (0, mt.start()) if mt else (0, 0)


def fix_author(sql, owner):
    if not owner: return sql, 0
    s, e = header_span(sql); hdr = sql[s:e]
    new = re.sub(r"(작[ \t]*성[ \t]*자\]?[ \t]*:?)[ \t]*(?=\r?\n)", lambda g: g.group(1) + " " + owner, hdr, count=1)
    return (sql[:s] + new + sql[e:], 1) if new != hdr else (sql, 0)


def fix_legacy_func(sql, funcs_lower, sig_same):
    m = mask(sql); edits = []; names = []
    for mt in spc._FUNC_CALL.finditer(m):
        fn = mt.group(1)
        if re.match(r"(?:sf|fn)_차세대_", fn, re.I): continue
        cand = funcs_lower.get(f"{fn[:3]}차세대_{fn[3:]}".lower())
        if cand and sig_same(fn, cand) is True:
            edits.append((mt.start(1), mt.end(1), cand)); names.append(f"{fn}→{cand}")
    out = sql
    for s, e, r in reversed(edits): out = out[:s] + r + out[e:]
    return out, len(edits), sorted(set(names))


def fix_raiserror_br(sql):
    """raiserror(N'..') / throw n, N'..', s 메시지 리터럴의 <br> 제거. 주석 속 문장은 건드리지 않는다."""
    m = mask(sql); edits = []
    # 마스크본에서 문장을 찾고(주석은 공백이라 안 걸림), 리터럴 끝은 마스크본의 닫는 따옴표로 판정
    for mt in re.finditer(r"(?i)\b(?:raiserror\s*\(\s*|throw\s+[^,;'\n]+,\s*)N?'", m):
        q = mt.end() - 1; j = q + 1
        while j < len(m) and m[j] != "'": j += 1
        lit = sql[q:j + 1]
        new = re.sub(r"\s*<\s*br\s*/?\s*>\s*", " ", lit, flags=re.I)
        if new != lit: edits.append((q, j + 1, new))
    out = sql
    for s, e, r in reversed(edits): out = out[:s] + r + out[e:]
    return out, len(edits)


def fix_simple_case(sql):
    total = 0
    for _ in range(50):
        m = mask(sql)
        mt = re.search(r"\bcase\s+(?!when\b)(@\w+|\[?[A-Za-z_]\w*\]?(?:\.\[?\w+\]?)?)\s+when\b", m, re.I)
        if not mt: break
        subj = sql[mt.start(1):mt.end(1)]
        edits = [(mt.start(), mt.end(), f"case when {subj} =")]
        depth = 0
        for tk in re.finditer(r"\b(case|when|end)\b", m[mt.end():], re.I):
            w = tk.group(1).lower(); pos = mt.end() + tk.start()
            if w == "case": depth += 1
            elif w == "end":
                if depth == 0: break
                depth -= 1
            elif w == "when" and depth == 0:
                edits.append((pos, pos + 4, f"when {subj} ="))
        for s, e, r in reversed(edits): sql = sql[:s] + r + sql[e:]
        total += 1
    return sql, total


def to_alter(sql):
    m = mask(sql)
    mt = re.search(r"\bcreate\s+(?:or\s+alter\s+)?proc(?:edure)?\b", m, re.I)
    if not mt: raise ValueError("create procedure 문 없음")
    return sql[:mt.start()] + "create or alter procedure" + sql[mt.end():]


def add_history(sql, desc):
    """머리 주석에 이력 한 줄 추가. 넣을 자리가 없으면 None (호출부가 그 SP 를 건너뜀)."""
    s, e = header_span(sql); hdr = sql[s:e]
    eol = "\r\n" if "\r\n" in hdr else "\n"
    line = f"-- {TODAY:%Y.%m.%d}{HISTORY_TAG}{desc}"
    if re.search(r"--\s*이전\s*프로시저명", hdr):
        new = re.sub(r"(\r?\n)([ \t]*--\s*이전\s*프로시저명)", lambda g: eol + line + g.group(1) + g.group(2), hdr, count=1)
    elif re.search(r"수정이력\s*:", hdr):
        # 라벨 줄 + 뒤따르는 날짜 이력 줄들의 맨 끝에 붙여 날짜 순서를 지킨다
        mt = re.search(r"[^\r\n]*수정이력\s*:[^\r\n]*(?:\r?\n[ \t]*--[ \t]*\d{4}[./-][^\r\n]*)*", hdr)
        new = hdr[:mt.end()] + eol + line + hdr[mt.end():]
    else:
        return None
    return sql[:s] + new + sql[e:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tobe_root"); g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true"); g.add_argument("--apply", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "fix-logs" / f"retrofit-{TODAY:%Y%m%d}"))
    a = ap.parse_args()
    out = Path(a.out); (out / "backup").mkdir(parents=True, exist_ok=True); (out / "diff").mkdir(exist_ok=True)

    pages = {r[0] for r in sqlite3.connect(ROOT / "state" / "migration.db").execute("select tobe_id from tracker")}
    callers = {}
    for f in glob.glob(a.tobe_root.replace("\\", "/") + "/**/*.cs", recursive=True):
        if re.search(r"[\\/](?:bin|obj)[\\/]", f): continue
        try: s = open(f, encoding="utf-8", errors="replace").read()
        except OSError: continue
        b = os.path.basename(f); pid = re.match(r"([A-Za-z]+\d{3}(?:_\d{2})?)", b)
        for mt in _SP_REF.finditer(s):
            callers.setdefault(mt.group(1), set()).add(pid.group(1) if pid else b)
    targets = {sp: ps for sp, ps in callers.items() if ps & pages}
    idx = json.load(open(pl.INDEX, encoding="utf-8"))["rows"]
    completed = {r[0]: r[1] for r in sqlite3.connect(ROOT / "state" / "migration.db")
                 .execute("select tobe_id, completed_at from tracker where completed_at is not null")}
    spec_cache = {}
    def spec_lines(page, sp):
        if page not in spec_cache:
            f = ROOT / "specs" / f"{page}_SPEC.md"
            spec_cache[page] = f.read_text(encoding="utf-8", errors="replace").splitlines() if f.exists() else []
        exact = re.compile(re.escape(sp) + r"(?![\w가-힣])")     # _조회 가 _조회_02 줄에 걸리지 않게
        return [ln for ln in spec_cache[page] if exact.search(ln)]
    def spec_says(pages_, sp, rx):
        return any(rx.search(ln) and not (rx is _SPEC_NEW and _SPEC_NEW_NEG.search(ln))
                   for p in pages_ for ln in spec_lines(p, sp))

    conn = spc.pymssql.connect(**spc.DB_CONFIG); cur = conn.cursor()
    cur.execute("SELECT name, object_id FROM sys.objects WHERE type IN ('FN','IF','TF','FS','FT')")
    fobj = {}
    for nm, oid in cur.fetchall(): fobj.setdefault(nm.lower(), []).append((nm, oid))
    funcs = {k: v[0][0] for k, v in fobj.items()}
    sig_cache = {}
    def sig_same(x, y):
        """두 함수의 파라미터 타입 목록이 같은지. 스키마와 무관하게 이름으로 찾고, 없거나 여러 개면 False."""
        if (x, y) not in sig_cache:
            sigs = []
            for n in (x, y):
                objs = fobj.get(n.lower(), [])
                if len(objs) != 1: sigs = None; break
                cur.execute("SELECT t.name FROM sys.parameters p JOIN sys.types t ON t.user_type_id=p.user_type_id "
                            "WHERE p.object_id=%s ORDER BY p.parameter_id", (objs[0][1],))
                sigs.append([r[0] for r in cur.fetchall()])
            sig_cache[(x, y)] = sigs is not None and sigs[0] == sigs[1]
        return sig_cache[(x, y)]

    report = {"changed": [], "skip_reused": [], "skip_preexisting": [], "skip_today": [], "skip_missing": [],
              "skip_no_history": [], "errors": []}
    for sp in sorted(targets):
        ps = targets[sp]
        if ps - pages:
            report["skip_reused"].append((sp, sorted(ps - pages))); continue
        cur.execute("SELECT m.definition, CONVERT(varchar(10), o.modify_date, 23), CONVERT(varchar(10), o.create_date, 23) "
                    "FROM sys.sql_modules m JOIN sys.objects o ON o.object_id=m.object_id WHERE o.type='P' AND o.name=%s", (sp,))
        r = cur.fetchone()
        if not r: report["skip_missing"].append(sp); continue
        defn, mdt, cdt = r
        # GC-026: 마이그레이션 전부터 있던 SP 제외. 호출 페이지 SPEC 중 하나라도 "신규" 라 적었으면 마이그레이션 소유.
        # 아니면 생성일이 가장 먼저 완료된 호출 페이지보다 PREEXIST_DAYS 일 넘게 앞서거나 SPEC 이 "기존" 이라 적은 SP 는 제외.
        done = sorted((completed[p][:10], p) for p in ps if p in completed)
        if done and not spec_says(ps, sp, _SPEC_NEW):
            first_done, first_page = done[0]
            gap = (dt.date.fromisoformat(first_done) - dt.date.fromisoformat(cdt)).days
            if gap > PREEXIST_DAYS or spec_says(ps, sp, _SPEC_EXISTING):
                report["skip_preexisting"].append((sp, cdt, first_page, first_done)); continue
        if mdt >= f"{TODAY:%Y-%m-%d}":
            report["skip_today"].append(sp); continue
        owner = ""
        for p in sorted(ps):
            owner = pl.find_owner(p, idx)[0]
            if owner: break
        new = defn; what = []
        new, n = fix_double_schema(new);            what += [f"스키마 단일화 {n}"] if n else []
        new, n = fix_alias_comment(new);            what += [f"alias 주석 간격 {n}"] if n else []
        new, n, fl = fix_legacy_func(new, funcs, sig_same); what += [f"차세대 함수 전환({', '.join(fl)})"] if n else []
        new, n = fix_raiserror_br(new);             what += [f"오류메시지 <br> 제거 {n}"] if n else []
        new, n = fix_simple_case(new);              what += [f"case when 형식 {n}"] if n else []
        new, n = fix_author(new, owner);            what += ["작성자 기입"] if n else []
        if new == defn: continue
        hist = add_history(new, ", ".join(w for w in what if w != "작성자 기입") or "작성자 기입")
        if hist is None:
            report["skip_no_history"].append(sp); continue
        new = to_alter(hist)
        safe = re.sub(r'[\\/:*?"<>|]', "_", sp)
        diff = "".join(difflib.unified_diff(defn.splitlines(True), new.splitlines(True), "before", "after"))
        (out / "diff" / f"{safe}.diff").write_text(diff, encoding="utf-8")
        report["changed"].append({"sp": sp, "pages": sorted(ps), "what": what})
        if a.apply:
            (out / "backup" / f"{safe}.sql").write_text(defn, encoding="utf-8")
            try:
                cur.execute(new); conn.commit()
            except Exception as e:
                conn.rollback(); report["errors"].append((sp, str(e)[:200]))
    conn.close()
    (out / ("applied.json" if a.apply else "dryrun.json")).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    c = {k: len(v) for k, v in report.items()}
    print(f"RETROFIT {'APPLY' if a.apply else 'DRYRUN'} targets={len(targets)} " + " ".join(f"{k}={v}" for k, v in c.items()))
    agg = {}
    for ch in report["changed"]:
        for w in ch["what"]:
            k = re.sub(r"[ (].*", "", w); agg[k] = agg.get(k, 0) + 1
    print("by_kind", agg); print("out", out)
    for e in report["errors"]: print("ERROR", e)


if __name__ == "__main__":
    main()
