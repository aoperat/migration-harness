#!/usr/bin/env python3
"""tools/sig-compare.py — SP 실측 시그니처 ↔ 생성 코드 기계 대조 (GC-055 · scan SIG-MISMATCH)

sp-signature.py 가 남긴 {TOBE_ID}_SPSIG.json 과 Repository / DTO / TS interface 를 대조한다.
작업자 수정 1~4위(SP명·파라미터·rowstate·반환컬럼↔속성·타입)를 생성 직후 기계적으로 잡는다.

사용: python tools/sig-compare.py <TOBE_ID> <TOBE_ROOT> <SPSIG.json> [--json] [--out findings.json]
판정:
  High — 익명객체 키 ∉ SP 파라미터 / 기본값 없는 파라미터 누락 / rowstate 리터럴이 SP 분기에 없음
         / SP 결과 컬럼에 대응 DTO·TS 속성 없음 / varchar 컬럼을 숫자 속성으로 받음 / 다중 결과셋인데 GetProc 단일
  Low  — 기본값 있는 파라미터 미전달 / DTO·TS 속성이 결과 컬럼에 없음(입력 겸용일 수 있음) / 숫자 컬럼을 string 으로 받음
출력 요약줄: SIG_RESULT: PASS=n FAIL=n CH=n   (CH = High 건수)   exit 1 = High 있음
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
else:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

SKIP_DIRS = ("node_modules", f"{os.sep}bin{os.sep}", f"{os.sep}obj{os.sep}", ".git", "dist")
NUMERIC_SQL = {"int", "bigint", "smallint", "tinyint", "decimal", "numeric", "money", "smallmoney", "float", "real"}
NUMERIC_CS = {"int", "long", "short", "byte", "decimal", "double", "float"}
# 프레임워크(DapperRepository)가 페이징용으로 소비하고 SP 에 넘기지 않는 익명객체 키 — 파라미터 초과로 보지 않는다 (SIB010 실측)
FRAMEWORK_KEYS = {"current_page", "page_size", "currentpage", "pagesize", "page_no", "page_index", "sort_col", "sort_dir"}
_CALL = re.compile(r"\b(\w+)\s*(?:<([\w, ]+)>)?\s*\(([^;]*?\"(?:\[appdb1\]\.\[|appdb1\.)(차세대_[^\"\]]+)[\]\"][^;]*?)\)\s*;", re.S)
_METHOD = re.compile(r"^\s*(?:public|private|protected|internal)\s[^;{]*?\(.*?\)\s*(?:\n\s*)?\{", re.M | re.S)


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def walk_files(root: str, pred) -> list[str]:
    out = []
    for d, _, fs in os.walk(root):
        if any(x in d + os.sep for x in SKIP_DIRS):
            continue
        for f in fs:
            if pred(f):
                out.append(os.path.join(d, f))
    return out


def balanced(text: str, start: int) -> str:
    """text[start] == '{' 에서 짝 맞는 '}' 까지."""
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return text[start:]


def mask_cs(text: str) -> tuple[str, str]:
    """C# 조각을 같은 길이의 (주석 제거본, 구조 판독용 마스크본) 으로 — 길이를 지켜 위치가 그대로 대응한다.
    주석 제거본: `//`·`/* */` 주석을 공백으로. 마스크본: 거기에 더해 문자열·문자 리터럴 속을 `_` 로
    (문자열 안의 `//`·쉼표·중괄호를 주석·구분자로 오인하지 않기 위함 — THD023_01 gyejwa_no 오탐, 2026-11-21)."""
    plain, mask = list(text), list(text)
    i, n = 0, len(text)

    def blank(a: int, b: int, comment: bool) -> None:
        for k in range(a, b):
            if text[k] not in "\r\n":
                if comment:
                    plain[k] = mask[k] = " "
                else:
                    mask[k] = "_"

    while i < n:
        c, d = text[i], text[i + 1] if i + 1 < n else ""
        if c == "/" and d == "/":
            j = text.find("\n", i)
            j = n if j < 0 else j
            blank(i, j, True)
            i = j
        elif c == "/" and d == "*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            blank(i, j, True)
            i = j
        elif c == '"':
            k = i - 1
            while k >= 0 and text[k] in "$@":
                k -= 1
            verbatim = "@" in text[k + 1:i]
            j = i + 1
            while j < n:
                if verbatim:
                    if text[j] == '"':
                        if j + 1 < n and text[j + 1] == '"':
                            j += 2
                            continue
                        break
                elif text[j] == "\\":
                    j += 2
                    continue
                elif text[j] in '"\n':
                    break
                j += 1
            j = min(j, n)
            blank(i + 1, j, False)
            i = j + 1
        elif c == "'":
            j = i + 1
            while j < n and j - i <= 8 and text[j] not in "'\n":
                j += 2 if text[j] == "\\" else 1
            if j < n and text[j] == "'":
                blank(i + 1, j, False)
                i = j + 1
            else:
                i += 1
        else:
            i += 1
    return "".join(plain), "".join(mask)


def anon_objects(body: str) -> dict[str, dict]:
    """메서드 본문 안의 `X = new { k = v, ... }` → {X: {k: v}} (dto.Select(d => new {...}) 도 X 로).
    주석과 문자열 리터럴 속은 구조로 읽지 않는다(mask_cs) — 값은 주석만 뺀 원문 그대로 돌려준다."""
    plain, mask = mask_cs(body)
    out: dict[str, dict] = {}
    for m in re.finditer(r"(\w+)\s*=\s*(?:[\w.]+\s*\(\s*\w+\s*=>\s*)?new\s*\{", mask):
        var = m.group(1)
        lit = balanced(mask, m.end() - 1)
        a = m.end()
        b = a - 1 + len(lit) - (1 if lit.endswith("}") else 0)
        keys: dict[str, str] = {}
        pos = a
        for cut in [a + c.start() for c in re.finditer(r",(?![^(){}]*[)}])", mask[a:b])] + [b]:
            part = plain[pos:cut].strip()
            pos = cut + 1
            km = re.match(r"^(\w+)\s*=\s*(.+)$", part, re.S)
            if km:
                keys[km.group(1)] = km.group(2).strip()
        out[var] = keys
    return out


def repo_calls(path: str) -> list[dict]:
    src = open(path, encoding="utf-8", errors="replace").read()
    # 메서드 단위로 자른다 — 익명객체 변수는 같은 메서드 안에 있다
    spans = [m.start() for m in _METHOD.finditer(src)] + [len(src)]
    calls = []
    for i in range(len(spans) - 1):
        body = src[spans[i]:spans[i + 1]]
        objs = anon_objects(body)
        for c in _CALL.finditer(body):
            method, generic, args, sp = c.group(1), c.group(2), c.group(3), c.group(4).strip()
            arg_ids = re.findall(r"\b([A-Za-z_]\w*)\b", args)
            param_var = next((v for v in arg_ids if v in objs), None)
            keys = objs.get(param_var, {}) if param_var else {}
            line = src.count("\n", 0, spans[i] + c.start()) + 1
            calls.append({"file": path, "line": line, "method": method, "dto": (generic or "").split(",")[0].strip() or None,
                          "sp": sp, "param_var": param_var, "keys": keys, "multi": "MultiTable" in method})
    return calls


def dto_classes(files: list[str]) -> dict[str, dict]:
    """class 이름 → {file, props:{name:type}} (partial/상속 무시 — 자기 선언만)."""
    out: dict[str, dict] = {}
    for f in files:
        src = open(f, encoding="utf-8", errors="replace").read()
        for m in re.finditer(r"\bclass\s+(\w+)[^{]*\{", src):
            body = balanced(src, m.end() - 1)
            props = {}
            for p in re.finditer(r"public\s+([\w<>\[\]?]+)\s+(\w+)\s*\{\s*get;", body):
                props[p.group(2)] = p.group(1)
            if m.group(1) not in out:
                out[m.group(1)] = {"file": f, "props": props}
    return out


def ts_interfaces(files: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for f in files:
        src = open(f, encoding="utf-8", errors="replace").read()
        for m in re.finditer(r"export\s+interface\s+(\w+)[^{]*\{", src):
            body = balanced(src, m.end() - 1)
            props = {}
            for p in re.finditer(r"^\s*(\w+)\??\s*:\s*([^;\n]+);", body, re.M):
                props[p.group(1)] = p.group(2).strip()
            out.setdefault(m.group(1), {"file": f, "props": props})
    return out


def sql_base(t: str | None) -> str:
    return (t or "").split("(")[0].strip().lower()


def cs_base(t: str) -> str:
    return t.replace("?", "").strip().lower()


def compare(tobe_id: str, tobe_root: str, sig: dict) -> list[dict]:
    root = tobe_root.replace("\\", "/")
    sps = {s["name"]: s for s in sig.get("sps", [])}
    repo_files = walk_files(root, lambda f: f.startswith(f"{tobe_id}Repository") and f.endswith(".cs"))
    dto_files = walk_files(root, lambda f: f.endswith(".cs") and "Dto" in f and f"{os.sep}Dtos{os.sep}" in f) or \
        walk_files(root, lambda f: f.endswith("Dto.cs"))
    ts_files = walk_files(root, lambda f: f == f"{tobe_id}.ts")
    classes = dto_classes([f for f in dto_files if os.path.basename(f).startswith(tobe_id.split("_")[0])] or dto_files)
    ifaces = ts_interfaces(ts_files)
    findings: list[dict] = []
    F = lambda sev, kind, sp, where, detail: findings.append({"severity": sev, "kind": kind, "sp": sp, "where": where, "detail": detail})

    for rf in repo_files:
        for c in repo_calls(rf):
            s = sps.get(c["sp"])
            where = f"{os.path.basename(rf)}:{c['line']}"
            if not s:
                F("Low", "sig-missing", c["sp"], where, "시그니처 파일에 없는 SP 호출 — sp-signature.py 재실행")
                continue
            if not s["exists"]:
                F("High", "sp-missing", c["sp"], where, "DB 에 없는 SP 호출")
                continue
            # 프레임워크(DapperRepository.GetFilteredParametersAsync) 실측: sys.parameters 기준으로 익명객체를 거른다 —
            # 키 매칭은 PascalCase→snake_case·소문자, 초과 키는 무시, 없는 파라미터는 NULL 주입. 그래서
            #   초과 키 = 런타임 오류 아님(정리 권장 Low) / 미전달 = NULL 전달 → 본문 NULL 가드·기본값 없으면 High
            params = {norm(p["name"]): p for p in s["params"] if not p["output"]}
            keys = {norm(k): (k, v) for k, v in c["keys"].items()}
            if c["param_var"] is None and params:
                F("Low", "param-unparsed", c["sp"], where, "익명객체를 찾지 못해 파라미터 대조 생략")
            else:
                for kn, (k, v) in keys.items():
                    if kn not in params and k.lower() not in FRAMEWORK_KEYS:
                        F("Low", "param-extra", c["sp"], where, f"익명객체 키 `{k}` 가 SP 파라미터에 없음 — 프레임워크가 무시하지만 정리 (SP: {', '.join('@'+p['name'] for p in params.values())})")
                for pn, p in params.items():
                    if pn not in keys:
                        soft = p["has_default"] or p.get("null_guarded")
                        why = "기본값 있음" if p["has_default"] else ("본문 NULL 가드 있음" if p.get("null_guarded") else "기본값·NULL 가드 없음 → NULL 로 실행")
                        F("Low" if soft else "High", "param-missing", c["sp"], where, f"SP 파라미터 @{p['name']}({p['type']}) 를 전달하지 않음 — {why}")
                rs = keys.get("rowstate", (None, None))[1]
                if rs is not None and s["rowstates"]:
                    lit = re.fullmatch(r'"([^"]*)"', rs.strip())
                    if lit and lit.group(1) not in s["rowstates"]:
                        F("High", "rowstate", c["sp"], where, f"rowstate=\"{lit.group(1)}\" 가 SP 분기({'/'.join(s['rowstates'])})에 없음")
            if s["multiResult"] and not c["multi"]:
                F("High", "multi-result", c["sp"], where, f"SP 가 결과셋 {s['selectCount']}개를 반환하는데 {c['method']} 단일 호출 — GetProcMultiTable 필요")
            # 결과 컬럼 ↔ DTO / TS
            # describe 실패(임시테이블·동적SQL)로 본문 첫 SELECT alias 를 긁은 경우(uncertain)는 그 SELECT 가 결과셋이 아닐 수
            # 있어(select into #tmp 등) 누락·타입은 Low 로만 낸다 (SIB010·TJA011 실측 오탐).
            cols = s["columns"]
            MISS = "Low" if s.get("uncertain") else "High"
            unc_tag = " [타입 불명·본문 폴백]" if s.get("uncertain") else ""
            if cols and c["dto"]:
                cls = classes.get(c["dto"])
                if not cls:
                    F("Low", "dto-unparsed", c["sp"], where, f"DTO {c['dto']} 선언을 찾지 못함")
                else:
                    pnorm = {norm(k): (k, t) for k, t in cls["props"].items()}
                    cnorm = {norm(col["name"]): col for col in cols}
                    param_norm = set(params)
                    for cn, col in cnorm.items():
                        if cn not in pnorm:
                            F(MISS, "dto-prop-missing", c["sp"], f"{os.path.basename(cls['file'])}:{c['dto']}",
                              f"결과 컬럼 `{col['name']}`({col['type'] or '?'}) 에 대응 속성 없음 (snake→Pascal){unc_tag}")
                        else:
                            pname, ptype = pnorm[cn]
                            sb, cb = sql_base(col["type"]), cs_base(ptype)
                            if sb in ("varchar", "nvarchar", "char", "nchar") and cb in NUMERIC_CS:
                                F(MISS, "dto-type", c["sp"], f"{os.path.basename(cls['file'])}:{c['dto']}.{pname}",
                                  f"SP 컬럼 `{col['name']}` 은 {col['type']} 인데 속성 타입 {ptype} — string 으로")
                            elif sb in NUMERIC_SQL and cb == "string":
                                F("Low", "dto-type", c["sp"], f"{os.path.basename(cls['file'])}:{c['dto']}.{pname}",
                                  f"SP 컬럼 `{col['name']}` 은 {col['type']} 인데 속성 타입 string")
                    for pn_, (pname, _) in pnorm.items():
                        if pn_ not in cnorm and pn_ not in param_norm:
                            F("Low", "dto-prop-extra", c["sp"], f"{os.path.basename(cls['file'])}:{c['dto']}.{pname}",
                              "결과 컬럼·파라미터 어디에도 없는 속성 — 채워지지 않음(입력 겸용이면 무시)")
                    iface = ifaces.get("I" + c["dto"])
                    if iface:
                        inorm = {norm(k): k for k in iface["props"]}
                        for cn, col in cnorm.items():
                            if cn not in inorm:
                                F(MISS, "ts-prop-missing", c["sp"], f"{os.path.basename(iface['file'])}:I{c['dto']}",
                                  f"결과 컬럼 `{col['name']}` 에 대응 TS 속성 없음 (camelCase){unc_tag}")
                        for in_, k in inorm.items():
                            if in_ not in cnorm and in_ not in param_norm:
                                F("Low", "ts-prop-extra", c["sp"], f"{os.path.basename(iface['file'])}:I{c['dto']}.{k}",
                                  "결과 컬럼·파라미터에 없는 TS 속성")
    return findings


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("tobe_id"); ap.add_argument("tobe_root"); ap.add_argument("spsig")
    ap.add_argument("--json", action="store_true"); ap.add_argument("--out", default=None)
    a = ap.parse_args()
    try:
        sig = json.loads(Path(a.spsig).read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print(f"  SKIP 시그니처 대조 — SPSIG 읽기 실패: {e}")
        print("SIG_RESULT: PASS=0 FAIL=0 CH=0 SKIP=1")
        return 0
    findings = compare(a.tobe_id, a.tobe_root, sig)
    high = [f for f in findings if f["severity"] == "High"]
    low = [f for f in findings if f["severity"] == "Low"]
    # 코드 노드(LangGraph adapters/tools.py)·파일 출력용 구조 — where "Name.cs:12" / "Name.cs:Class.Prop" 를 file·line 으로도 분해
    def _hit(f: dict) -> dict:
        where = f.get("where") or ""
        fname, _, rest = where.partition(":")
        line = int(rest) if rest.isdigit() else None
        return {**f, "file": fname, "line": line}
    report = {"pass": not high, "fail": len(findings), "ch": len(high), "low": len(low), "hits": [_hit(f) for f in findings]}
    if a.out:
        Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        for f in findings:
            print(f"  {'FAIL' if f['severity']=='High' else 'LOW '} [{f['kind']}] {f['sp'].split('_')[-1] if f['sp'] else ''} @ {f['where']} — {f['detail']}")
        if not findings:
            print(f"  PASS [{a.tobe_id}] SP 시그니처 ↔ Repository/DTO/TS 불일치 없음")
    print(f"SIG_RESULT: PASS={1 if not high else 0} FAIL={len(high) + (1 if low else 0)} CH={len(high)} LOW={len(low)}")
    return 1 if high else 0


if __name__ == "__main__":
    sys.exit(main())
