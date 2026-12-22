#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cs-catch-checker.py — C# try/catch 작성 규칙 정적 검출 (GC-030, 수령팀 검수 기준)

사용법: python cs-catch-checker.py <file.cs> [file2.cs ...]
        (scan.sh 가 CS_ALL 배열을 넘겨 호출한다. 인자 없으면 SKIP)

검출 규칙 (phase2a/rules/core.md "예외 처리(try/catch) 규칙" 과 1:1):
  CATCH-EMPTY        High  catch 본문이 비어 있음(주석만 있는 경우 포함)
  CATCH-RETURN-ONLY  High  catch 본문이 return 문 하나뿐 (로깅 없이 값만 반환)
  CATCH-NO-FINAL     High  특정 예외 catch 만 있고 마지막 catch (Exception ex) 가 없음
  CATCH-NO-VAR       Low   catch (Exception) / 변수 없는 catch — ex.Message 로깅 불가
  CATCH-SQLEXCEPTION Low   catch (SqlException) — System.Data.Common.DbException 사용 (Repository 는 §17-A High 별도)
  CATCH-GENERIC-ONLY Low   try 본문에 SQL/파일/HTTP 호출이 있는데 catch (Exception) 하나뿐 — 특정 예외 catch 선행 권고

주석(// /* */)·문자열 리터럴은 분석 전에 제거한다 → 주석 처리된 옛 코드는 대상이 아니다.
출력 마지막 줄 `CATCH_RESULT: PASS=n FAIL=n SKIP=n CH=n` 은 scan.sh 가 파싱한다 (sp-checker.py 와 동일 규약).
"""
import re
import sys
import os

GREEN = "\033[0;32m"; RED = "\033[0;31m"; YELLOW = "\033[1;33m"; NC = "\033[0m"

RULES = [
    ("CATCH-EMPTY",        "High", "catch 본문 비어 있음 금지 (최소 Debug.WriteLine($\"… 실패: {ex.Message}\") 로깅)"),
    ("CATCH-RETURN-ONLY",  "High", "catch 본문 return 만 금지 (로깅 후 return)"),
    ("CATCH-NO-FINAL",     "High", "특정 예외 catch 뒤 마지막 catch (Exception ex) 필수"),
    ("CATCH-NO-VAR",       "Low",  "catch 예외 변수 필수 — catch (Exception) / 변수 없는 catch 금지"),
    ("CATCH-SQLEXCEPTION", "Low",  "catch (SqlException) 대신 System.Data.Common.DbException 사용"),
    ("CATCH-GENERIC-ONLY", "Low",  "SQL/파일/HTTP 호출 try 는 특정 예외(DbException/IOException/HttpRequestException/SocketException) catch 선행"),
]

# try 본문에서 특정 예외 catch 를 요구하는 호출 지표 → 기대 예외 타입 키워드
CONTEXT_HINTS = [
    (re.compile(r'\b(QueryAsync|QueryFirst|QuerySingle|ExecuteAsync|ExecuteScalar|GetProc|SqlConnection|SqlCommand|DbConnection|OpenAsync)\b'),
     "DbException", "SQL"),
    (re.compile(r'\b(File\.|Directory\.|FileStream|StreamReader|StreamWriter|Path\.Combine)'),
     "IOException", "파일"),
    (re.compile(r'\b(HttpClient|SendAsync|GetAsync|PostAsync|PutAsync|DeleteAsync|GetStringAsync|HttpWebRequest|WebRequest)\b'),
     "HttpRequestException|SocketException", "HTTP"),
]

FINAL_TYPES = re.compile(r'^(System\.)?Exception\b')


def strip_comments_and_strings(src: str) -> str:
    """주석·문자열을 같은 길이의 공백으로 치환 (줄번호 보존)."""
    out = []
    i = 0
    n = len(src)
    while i < n:
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ''
        if c == '/' and nxt == '/':
            j = src.find('\n', i)
            j = n if j < 0 else j
            out.append(' ' * (j - i)); i = j
        elif c == '/' and nxt == '*':
            j = src.find('*/', i + 2)
            j = n if j < 0 else j + 2
            seg = src[i:j]
            out.append(re.sub(r'[^\n]', ' ', seg)); i = j
        elif c == '@' and nxt == '"':          # verbatim string
            j = i + 2
            while j < n:
                if src[j] == '"' and j + 1 < n and src[j + 1] == '"':
                    j += 2; continue
                if src[j] == '"':
                    j += 1; break
                j += 1
            out.append(re.sub(r'[^\n]', ' ', src[i:j])); i = j
        elif c == '$' and nxt == '"':          # interpolated string — 중괄호 포함 가능
            j = i + 2; depth = 0
            while j < n:
                ch = src[j]
                if ch == '\\': j += 2; continue
                if ch == '{': depth += 1
                elif ch == '}': depth = max(0, depth - 1)
                elif ch == '"' and depth == 0:
                    j += 1; break
                j += 1
            out.append(re.sub(r'[^\n]', ' ', src[i:j])); i = j
        elif c == '"':
            j = i + 1
            while j < n:
                if src[j] == '\\': j += 2; continue
                if src[j] == '"': j += 1; break
                j += 1
            out.append(re.sub(r'[^\n]', ' ', src[i:j])); i = j
        elif c == "'":
            j = i + 1
            while j < n:
                if src[j] == '\\': j += 2; continue
                if src[j] == "'": j += 1; break
                j += 1
            out.append(src[i:j]); i = j
        else:
            out.append(c); i += 1
    return ''.join(out)


def block_after(src: str, pos: int):
    """pos 이후 첫 '{' 로 시작하는 블록의 (body_start, body_end, close_idx) — 없으면 None."""
    j = src.find('{', pos)
    if j < 0:
        return None
    depth = 0; k = j
    while k < len(src):
        if src[k] == '{': depth += 1
        elif src[k] == '}':
            depth -= 1
            if depth == 0:
                return (j + 1, k, k)
        k += 1
    return None


def line_of(src: str, idx: int) -> int:
    return src.count('\n', 0, idx) + 1


CATCH_RE = re.compile(r'\bcatch\b\s*(\(\s*([^)]*?)\s*\))?')
TRY_RE = re.compile(r'\btry\b\s*(?=\{)')


def analyze_file(path: str):
    """반환: [(rule_id, line, detail)]"""
    try:
        raw = open(path, encoding='utf-8-sig').read()
    except Exception as e:  # 읽기 실패는 SKIP 취급
        return None
    src = strip_comments_and_strings(raw)
    findings = []

    # ── 개별 catch 검사 ─────────────────────────────────────
    for m in CATCH_RE.finditer(src):
        # 'catch' 가 식별자 일부인 경우 배제 (예: catchAll) — \b 로 이미 처리
        blk = block_after(src, m.end())
        if not blk:
            continue
        body = src[blk[0]:blk[1]].strip()
        line = line_of(src, m.start())
        decl = (m.group(2) or '').strip()
        # 타입 / 변수 분리
        parts = decl.split()
        ctype = parts[0] if parts else ''
        cvar = parts[1] if len(parts) > 1 else ''

        if body == '':
            findings.append(("CATCH-EMPTY", line, f"catch ({decl}) {{ }}"))
        elif re.fullmatch(r'return\b[^;]*;', body, flags=re.S):
            findings.append(("CATCH-RETURN-ONLY", line, f"catch ({decl}) {{ {body[:60]} }}"))

        if decl == '' or (ctype and not cvar):
            findings.append(("CATCH-NO-VAR", line, f"catch ({decl})" if decl else "catch { … }"))

        if re.match(r'^(System\.Data\.SqlClient\.|Microsoft\.Data\.SqlClient\.)?SqlException$', ctype):
            findings.append(("CATCH-SQLEXCEPTION", line, f"catch ({decl})"))

    # ── try 단위 검사 (catch 절 집합) ─────────────────────────
    for t in TRY_RE.finditer(src):
        tb = block_after(src, t.end())
        if not tb:
            continue
        try_body = src[tb[0]:tb[1]]
        pos = tb[2] + 1
        types = []
        first_catch_line = None
        while True:
            mm = re.match(r'\s*catch\b\s*(\(\s*([^)]*?)\s*\))?', src[pos:])
            if not mm:
                break
            decl = (mm.group(2) or '').strip()
            ctype = decl.split()[0] if decl else ''
            if first_catch_line is None:
                first_catch_line = line_of(src, pos + mm.start())
            types.append(ctype)
            cb = block_after(src, pos + mm.end())
            if not cb:
                break
            pos = cb[2] + 1
        if not types:
            continue  # try/finally 만 — 대상 아님
        try_line = line_of(src, t.start())
        has_final = any(tp == '' or FINAL_TYPES.match(tp) for tp in types)
        if not has_final:
            findings.append(("CATCH-NO-FINAL", try_line, f"catch 목록: {types} — catch (Exception ex) 없음"))
        # 특정 예외 선행 권고: catch 가 Exception 하나뿐이고 try 본문에 컨텍스트 지표가 있을 때
        specific = [tp for tp in types if tp and not FINAL_TYPES.match(tp)]
        if not specific:
            for rx, expect, label in CONTEXT_HINTS:
                if rx.search(try_body):
                    findings.append(("CATCH-GENERIC-ONLY", try_line,
                                     f"{label} 호출 try 인데 catch (Exception) 만 — {expect} 선행 권고"))
                    break
    return findings


def main(argv):
    files = [a for a in argv if a and os.path.isfile(a)]
    if not files:
        print(f"  {YELLOW}SKIP{NC} C# try/catch 규칙 (대상 .cs 없음)")
        print("CATCH_RESULT: PASS=0 FAIL=0 SKIP=1 CH=0")
        return 0

    by_rule = {r[0]: [] for r in RULES}
    for f in files:
        res = analyze_file(f)
        if res is None:
            continue
        for rid, line, detail in res:
            by_rule[rid].append((f, line, detail))

    PASS = FAIL = CH = 0
    for rid, sev, label in RULES:
        hits = by_rule[rid]
        if hits:
            print(f"  {RED}FAIL{NC} [{sev}] C# {rid}: {label}")
            for f, line, detail in hits[:3]:
                print(f"         {os.path.basename(f)}:{line}: {detail}")
            if len(hits) > 3:
                print(f"         … 외 {len(hits) - 3}건")
            FAIL += 1
            if sev in ("Critical", "High"):
                CH += 1
        else:
            print(f"  {GREEN}PASS{NC} C# {rid}: {label}")
            PASS += 1
    print(f"CATCH_RESULT: PASS={PASS} FAIL={FAIL} SKIP=0 CH={CH}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
