#!/usr/bin/env python3
"""tools/tsx-style-checker.py — TOBE TSX 화면 표기 규칙 (수령팀 확인사항 기반, 2026-10-29)

사용법: python tools/tsx-style-checker.py <file.tsx> [file2.tsx ...]
출력 마지막 줄 `TSX_RESULT: PASS=n FAIL=n SKIP=n CH=n` 은 scan.sh 가 파싱한다 (sp-checker.py 와 동일 규약).

규칙 (GC-044~046 은 Low — 화면 동작은 되지만 수령팀이 반복 지적한 표준 이탈. 아래 3개는 VCJ003 LG↔JS 통제 비교 유래):
  SEARCHBOX-MARGIN   (GC-044) search-box 에 mt-N 금지 / 바로 뒤에 헤더(sec-header 또는 gridTitle 있는 GridCtrl)가
                              오는데 mb-N 금지 — 개발자디자인가이드 25번 (헤더 없이 컴포넌트가 올 때만 mb-3)
  REPORT-TITLE       (GC-045) ReportPopup ButtonModal 의 title 이 비었거나 일반 문구("출력"·"인쇄"·getMsg('5')·"출력 타이틀")
  REPORT-REQUIRED    (GC-046) 검색영역에 필수(Required) 컨트롤이 있는데 ReportPopup ButtonModal 에 onClick 검증이 없음
                              — 조회는 form 검증을 타지만 출력 버튼은 우회한다 (SOC003·SOC005·SOC006·SOD003 등 반복 지적)
  GRID-KEYEXPR       (High)   <GridCtrl 태그에 keyExpr 없음 — DxGridProps.keyExpr 필수라 tsc -b TS2741 (빌드 실패)
  UTIL-IMPORT-PATH   (Low)    '@shared/lib/helper/util' — quick-ref 규정은 '@shared/lib' (실측 @shared/lib 1,694 : helper/util 335 → 통일 권고)
  GRID-DEAD-PROP     (Low)    컬럼 객체의 numberFormat — 타입엔 있으나 DefaultColumn 이 읽지 않음(number=fixedPoint 강제, 효과 없음)
  REPORT-ASIS-NAME   (GC-065 High) ReportName 이 TOBE 이름({TOBE_ID}P / P_NN)이 아님 — ASIS명·ASIS명+값 이어붙이기(VFF004 출력 미동작)
  DROPDOWNCTRL-FORBIDDEN (GC-066 High) DropdownCtrl 사용/import (KI-060)
  RANGE-LAYOUT       (GC-067 Low) 범위 구분자 <span>~</span> / 일자 DxDateCtrl dateBoxProps width — row g-1 + col-auto ~ 표준
  TABLE-SM           (GC-069 Low) className 에 table-sm
  BUTTON-DEFAULT-SIZE (GC-070 Low) ButtonCtrl size="md" (기본값)
  ── 수령팀(개발자C 선임) 물품등록 수정요청 2026-11-06 — JSX 태그 트리(Jsx) 기반 ──
  READONLY-TEXTCTRL  (GC-072 Low) 입력이 하나도 없는 form-table 이 전부 disabled/readOnly TextCtrl — 값 직접 바인딩
  NOTICE-CLASS       (GC-073 Low) ※ 안내문이 info-text/message-box01 밖 / info-text 안 여러 줄
  POPUP-TEXT-BUTTON  (GC-074 Low) 팝업 여는 검색 버튼이 입력칸(input-group)과 떨어져 있음 — CommPopCtrl
  FORM-HEADER        (GC-075 Low) 페이지 입력폼 위 sec-header/header-gr/tit-h3 없음 (모달 제외)
  GRID-BUTTON-PLACE  (GC-076 Low) 선택행 삭제·행 추가/삭제/저장 버튼이 GridCtrl 툴바·sec-header 밖
  ── 개발자C 선임 물품마스터등록 확인사항 2026-11-18 ──
  GRID-TITLE         (GC-081 Low) GridCtrl 에 gridTitle 없음
  SEARCH-COL         (GC-082 Low) 메뉴 화면 조회조건 항목이 col-md-6 col-xxl-3 아님 (모달·탭 조각 제외)
  FORM-BUTTON-PLACE  (GC-083 Low) 입력폼의 추가·저장 버튼이 제목 줄(sec-header)에 있음
요약 줄 CH 는 High 위반 건수 (scan.sh 가 CRIT_HIGH 에 가산).
"""
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RED, GREEN, YELLOW, NC = "\033[0;31m", "\033[0;32m", "\033[1;33m", "\033[0m"
CNT = {"PASS": 0, "FAIL": 0, "SKIP": 0, "CH": 0}


def _pass(m):
    print(f"  {GREEN}PASS{NC} {m}"); CNT["PASS"] += 1


def _fail(m, hits=(), sev="Low"):
    print(f"  {RED}FAIL{NC} [{sev}] {m}")
    if sev in ("High", "Critical"):
        CNT["CH"] += 1
    for h in list(hits)[:3]:
        print(f"         {h}")
    CNT["FAIL"] += 1


def strip_comments(s: str) -> str:
    """JSX 주석 {/* */} · 블록 주석 · 라인 주석 제거 (줄 수 보존)."""
    s = re.sub(r"\{\s*/\*.*?\*/\s*\}", lambda m: "\n" * m.group(0).count("\n"), s, flags=re.S)
    s = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), s, flags=re.S)
    return re.sub(r"(?<![:\"'`])//[^\n]*", "", s)


def _line(s: str, pos: int) -> int:
    return s.count("\n", 0, pos) + 1


def _after_div(s: str, start: int) -> str:
    """start 위치의 <div ...> 가 닫힌 직후 텍스트 (중첩 div 깊이 추적)."""
    depth = 0
    for m in re.finditer(r"<div\b[^>]*?(/?)>|</div\s*>", s[start:]):
        tok = m.group(0)
        if tok.startswith("</"):
            depth -= 1
        elif not tok.endswith("/>"):
            depth += 1
        if depth == 0:
            return s[start + m.end(): start + m.end() + 600]
    return ""


_SB = re.compile(r"<div\s+className=(?:\"|'|\{\s*[`'\"])([^\"'`}]*\bsearch-box\b[^\"'`}]*)")


def searchbox_margin_hits(src: str) -> list[str]:
    s = strip_comments(src)
    out = []
    for m in _SB.finditer(s):
        cls = m.group(1)
        if re.search(r"\bmt-\d\b", cls):
            out.append(f"L{_line(s, m.start())}: search-box 에 {re.search(r'mt-\d', cls).group(0)} — 금지")
            continue
        mb = re.search(r"\bmb-\d\b", cls)
        if not mb:
            continue
        nxt = re.sub(r"^\s*(?:</form>\s*|</fieldset>\s*)*", "", _after_div(s, m.start()))
        if re.match(r"<div\s+className=[\"'][^\"']*\bsec-header\b", nxt) or \
           (re.match(r"<GridCtrl\b", nxt) and re.search(r"\bgridTitle=", nxt.split("/>")[0].split(">\n")[0] + nxt[:400])):
            out.append(f"L{_line(s, m.start())}: search-box {mb.group(0)} 뒤에 헤더(sec-header/gridTitle)가 옴 — mb 제거 (디자인가이드 25)")
    return out


_BM = re.compile(r"<ButtonModal\b(?:(?!/>).)*?componentCode=[\"']ReportPopup[\"'](?:(?!/>).)*?/>", re.S)
_GENERIC_TITLE = re.compile(r"""^(?:""|''|"\s*(?:출력|인쇄|출력\s*타이틀|타이틀)\s*"|'\s*(?:출력|인쇄|출력\s*타이틀)\s*'|\{\s*getMsg\(\s*['"]5['"]\s*\)\s*\}|\{\s*['"](?:출력|인쇄)['"]\s*\})$""")


def report_buttons(src: str):
    s = strip_comments(src)
    for m in _BM.finditer(s):
        yield _line(s, m.start()), m.group(0)


def report_title_hits(src: str) -> list[str]:
    out = []
    for ln, blk in report_buttons(src):
        t = re.search(r"\btitle=(\"[^\"]*\"|'[^']*'|\{(?:[^{}]|\{[^{}]*\})*\})", blk)
        if not t:
            out.append(f"L{ln}: ReportPopup title 없음 — '{{프로그램명}} 출력' 지정")
        elif _GENERIC_TITLE.match(t.group(1)):
            out.append(f"L{ln}: ReportPopup title={t.group(1)} 일반 문구 — '{{프로그램명}} 출력'(출력구분 있으면 구분별) 지정")
    return out


def report_required_hits(src: str) -> list[str]:
    s = strip_comments(src)
    sb = _SB.search(s)
    if not sb:
        return []
    area = s[sb.start(): sb.start() + len(_after_div(s, sb.start())) * 0 + 1] if False else s[sb.start():]
    # 검색영역 = search-box div 범위
    end_txt = _after_div(s, sb.start())
    area = s[sb.start(): s.find(end_txt, sb.start()) if end_txt else len(s)]
    if not re.search(r"\b[Rr]equired\b(?!\s*=\s*\{\s*false\s*\})", area):
        return []
    out = []
    for ln, blk in report_buttons(src):
        params = re.search(r"\bparams\s*:\s*(.*?)(?=,\s*\w+\s*:|\s*\}\s*\}|\n|$)", blk)
        # 그리드 행 출력(cell.data·row·data.x)은 검색조건과 무관 — 제외 (실측 SIB018·SVC002 오탐)
        if params and re.search(r"\b(?:cell|row|rowData|item|e)\.(?:data\b|\w)|\bdata\??\.\w", params.group(1)):
            continue
        # 로그인 사용자 값만 넘기는 출력(검색조건 미사용) — 제외 (실측 VED008·TEC013)
        if params and re.fullmatch(r"\s*(?:loginSabeon|loginId|userInfo\??\.\w+|user\??\.\w+)\s*,?\s*", params.group(1)):
            continue
        if not re.search(r"\bonClick=", blk):
            out.append(f"L{ln}: 검색영역 필수 컨트롤이 있는데 출력 버튼에 onClick 검증 없음 — 출력이 필수값을 우회 (SOC003 패턴: e.preventDefault()+viewAlert)")
    return out


_GRID_OPEN = re.compile(r"<GridCtrl\b")


def _gridctrl_tags(s: str, opener: "re.Pattern" = _GRID_OPEN):
    """<GridCtrl 여는 태그 전문(여러 줄)을 (시작pos, 태그문자열) 로 산출.
    중괄호 깊이·따옴표를 추적해 속성 안의 `=>`·`>` 비교연산자에 속지 않고, 깊이 0 의 `>` 또는 `/>` 에서 끊는다."""
    for m in opener.finditer(s):
        i, n, depth, q = m.end(), len(s), 0, None
        if i < n and s[i] == "<":  # 제네릭 <GridCtrl<T> ...>
            g = 0
            while i < n:
                g += (s[i] == "<") - (s[i] == ">")
                i += 1
                if g == 0:
                    break
        while i < n:
            c = s[i]
            if q:
                if c == "\\":
                    i += 1
                elif c == q:
                    q = None
            elif c in "\"'`":
                q = c
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            elif c == ">" and depth <= 0:
                break
            i += 1
        yield m.start(), s[m.start(): i + 1]


def grid_keyexpr_hits(src: str) -> list[str]:
    s = strip_comments(src)
    return [f"L{_line(s, pos)}: <GridCtrl> 에 keyExpr 없음 — DxGridProps.keyExpr 필수 (tsc -b TS2741)"
            for pos, tag in _gridctrl_tags(s) if not re.search(r"\bkeyExpr\s*=", tag)]


_UTIL_IMP = re.compile(r"""from\s+['"]@shared/lib/helper/util['"]""")


def util_import_hits(src: str) -> list[str]:
    s = strip_comments(src)
    return [f"L{_line(s, m.start())}: '@shared/lib/helper/util' — 규정 경로 @shared/lib (실측 혼용 — 통일 권고)"
            for m in _UTIL_IMP.finditer(s)]


_STR = re.compile(r'"(?:[^"\\\n]|\\.)*"|' + r"'(?:[^'\\\n]|\\.)*'" + r'|`(?:[^`\\]|\\.)*`')


def grid_dead_prop_hits(src: str) -> list[str]:
    s = strip_comments(src)
    s = _STR.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), s)  # 문자열 내용 마스킹(줄 수 보존)
    return [f"L{_line(s, m.start())}: 컬럼에 numberFormat — DefaultColumn 이 읽지 않음(number 는 fixedPoint+decimalDigits 강제), 제거 또는 decimalDigits 사용"
            for m in re.finditer(r"(?<![\w.])numberFormat\s*:", s)]


# ── GC-065 REPORT-ASIS-NAME (High) ─────────────────────────────────────────
# ReportName 은 TOBE 이름({TOBE_ID}P / P_NN, 다른 TOBE 페이지 공유 시 그 TOBE 이름). ASIS 명(KEF04S_01·BGB02P)은
# 리포트 서버에 없어 출력이 열리지 않는다(VFF004 11종 실사고). 값이 식별자·매핑이면 그 선언의 문자열까지 본다.
_TOBE_RPT = re.compile(r"^[A-Z]{3}\d{3}(?:_\d{2})?P(?:_\d{1,2})?$")
_TOBE_RPT_PREFIX = re.compile(r"^[A-Z]{3}\d{3}(?:_\d{2})?P(?:_|$)")
_RPT_LIKE = re.compile(r"^[A-Z][A-Za-z]{2,}\d")   # 리포트 이름처럼 생긴 문자열만 판정('1'·'' 등 제외)
_RPT_KEY = re.compile(r"\bReportName\s*:\s*")
_LIT = re.compile(r"""'([^'\\\n]*)'|"([^"\\\n]*)"|`([^`]*)`""")


def _expr_after(s: str, i: int) -> str:
    """i 부터 깊이 0 의 , 또는 닫는 괄호 전까지의 식 (따옴표·괄호 추적)."""
    depth, q, j, n = 0, None, i, len(s)
    while j < n:
        c = s[j]
        if q:
            if c == "\\":
                j += 1
            elif c == q:
                q = None
        elif c in "\"'`":
            q = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif c in ",;" and depth == 0:
            break
        j += 1
    return s[i:j]


def _decl_body(s: str, name: str) -> str:
    m = re.search(r"\b(?:const|let|var)\s+" + re.escape(name) + r"\b[^=;\n]*=\s*", s)
    return _expr_after(s, m.end()) if m else ""


def report_asis_name_hits(src: str) -> list[str]:
    s = strip_comments(src)
    out = []
    for m in _RPT_KEY.finditer(s):
        expr = _expr_after(s, m.end())
        pool = expr + "".join("\n" + _decl_body(s, ident) for ident in set(re.findall(r"\b[A-Za-z_]\w*\b", expr)))
        for lm in _LIT.finditer(pool):
            if lm.group(3) is not None:  # 템플릿 리터럴 — 첫 정적 조각만 판정
                head = lm.group(3).split("${")[0]
                if head and _RPT_LIKE.match(head) and not _TOBE_RPT_PREFIX.match(head):
                    out.append(f"L{_line(s, m.start())}: ReportName {lm.group(0)[:40]} — ASIS 이름에 값 이어붙이기. TOBE 이름 매핑({{TOBE_ID}}P / P_01…)으로")
            else:
                val = lm.group(1) if lm.group(1) is not None else lm.group(2)
                if val and _RPT_LIKE.match(val) and not _TOBE_RPT.match(val):
                    out.append(f"L{_line(s, m.start())}: ReportName '{val}' — ASIS/비 TOBE 이름. {{TOBE_ID}}P / P_NN 사용(ASIS명은 주석)")
    return list(dict.fromkeys(out))


# ── GC-066 DROPDOWNCTRL-FORBIDDEN (High) — KI-060 ──────────────────────────
def dropdownctrl_hits(src: str) -> list[str]:
    s = strip_comments(src)
    return [f"L{_line(s, m.start())}: DropdownCtrl 금지 — 정적 목록은 SelectCtrl, 공통코드는 DDLCommCdCtrl (KI-060)"
            for m in re.finditer(r"<DropdownCtrl\b|\bimport\s*\{[^}]*\bDropdownCtrl\b", s)]


# ── GC-067 RANGE-LAYOUT (Low) ──────────────────────────────────────────────
# 범위는 row g-1 align-items-center > col / col-auto ~ / col. <span>~</span>·일자 DxDateCtrl width 지정 금지.
_DXDATE_OPEN = re.compile(r"<DxDateCtrl\b")


def range_layout_hits(src: str) -> list[str]:
    s = strip_comments(src)
    out = [f"L{_line(s, m.start())}: 범위 구분자 <span>~</span> — row g-1 + <div className=\"col-auto\">~</div> 로"
           for m in re.finditer(r"<span\b[^>]*>\s*~\s*</span>", s)]
    for pos, tag in _gridctrl_tags(s, _DXDATE_OPEN):
        fmt = re.search(r"""displayFormat=\{?["']([^"']+)""", tag)
        if fmt and "MM" in fmt.group(1) and re.search(r"dateBoxProps=\{\{[^}]*\bwidth\s*:", tag):
            out.append(f"L{_line(s, pos)}: 일자 DxDateCtrl 에 dateBoxProps width — 범위는 col 이 폭을 정한다(지정 금지)")
    return out


# ── GC-069 TABLE-SM (Low) ──────────────────────────────────────────────────
def table_sm_hits(src: str) -> list[str]:
    s = strip_comments(src)
    return [f"L{_line(s, m.start())}: table-sm — 작업자가 반복 삭제(45건). `table table-bordered` 로"
            for m in re.finditer(r"""className=\{?["'`][^"'`]*\btable-sm\b""", s)]


# ── GC-070 BUTTON-DEFAULT-SIZE (Low) ───────────────────────────────────────
_BTN_OPEN = re.compile(r"<ButtonCtrl\b")


def button_default_size_hits(src: str) -> list[str]:
    s = strip_comments(src)
    return [f"L{_line(s, pos)}: ButtonCtrl size=\"md\" — 기본값과 같아 불필요(작업자 반복 삭제 80건)"
            for pos, tag in _gridctrl_tags(s, _BTN_OPEN)
            if re.search(r"""\bsize=(?:["']md["']|\{\s*["']md["']\s*\})""", tag)]


# ── JSX 태그 트리 (GC-072~075 공용) ────────────────────────────────────────
# 정규식으로 여는/닫는 태그를 훑어 위치별 조상 스택과 요소 범위를 얻는다. 완전한 파서는 아니지만
# 태그 안의 {…}·따옴표·제네릭(<GridCtrl<T>)을 추적하므로 화살표 함수·비교연산자에 속지 않는다.
# 앞 글자 제외는 ASCII 식별자만 — `useState<T>` 제네릭은 거르되 `<div>년</div>` 처럼 한글 뒤 닫는 태그는 잡는다
# (파이썬 \w 는 한글을 포함해 닫는 태그를 놓치고 조상 범위가 파일 끝까지 번졌다 — TAB001_12 실측).
_TAG = re.compile(r"(?<![A-Za-z0-9_$)\]])<(/?)([A-Za-z][\w.]*)")


def _tag_end(s: str, i: int) -> int:
    n, depth, q = len(s), 0, None
    if i < n and s[i] == "<":  # 제네릭
        g = 0
        while i < n:
            g += (s[i] == "<") - (s[i] == ">")
            i += 1
            if g == 0:
                break
    while i < n:
        c = s[i]
        if q:
            if c == "\\":
                i += 1
            elif c == q:
                q = None
        elif c in "\"'`":
            q = c
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == ">" and depth <= 0:
            return i
        i += 1
    return n - 1


class Jsx:
    """el = {name, attrs, start, end(여는 태그 끝), close(닫는 태그 끝 — 자기닫힘이면 end), parent(index)}"""

    def __init__(self, src: str):
        self.s = s = strip_comments(src)
        self.els: list[dict] = []
        stack: list[int] = []
        for m in _TAG.finditer(s):
            closing, name = m.group(1) == "/", m.group(2)
            end = _tag_end(s, m.end())
            if closing:
                for k in range(len(stack) - 1, -1, -1):
                    if self.els[stack[k]]["name"] == name:
                        for j in stack[k:]:
                            self.els[j]["close"] = end
                        del stack[k:]
                        break
                continue
            el = {"name": name, "attrs": s[m.end():end], "start": m.start(), "end": end,
                  "close": end, "parent": stack[-1] if stack else None}
            self.els.append(el)
            if s[end - 1] != "/":
                stack.append(len(self.els) - 1)
        for k in stack:  # 닫히지 않은 요소는 파일 끝까지
            self.els[k]["close"] = len(s)

    def cls(self, el) -> str:
        m = re.search(r"""className=(?:"([^"]*)"|'([^']*)'|\{\s*[`'"]([^`'"]*)[`'"]\s*\})""", el["attrs"])
        return next((g for g in m.groups() if g is not None), "") if m else ""

    def has_cls(self, el, c: str) -> bool:
        return re.search(rf"(?<![\w-]){re.escape(c)}(?![\w-])", self.cls(el)) is not None

    def ancestors(self, idx: int):
        p = self.els[idx]["parent"]
        while p is not None:
            yield self.els[p]
            p = self.els[p]["parent"]

    def inside(self, idx: int) -> list[int]:
        el = self.els[idx]
        return [k for k in range(idx + 1, len(self.els)) if self.els[k]["start"] < el["close"]]

    def line(self, pos: int) -> int:
        return _line(self.s, pos)


_INPUT_CTRL = re.compile(r"^(?!Button|Grid|Excel|Report|Modal|PageHeader|Tab)\w*Ctrl$")
_READONLY = re.compile(r"(?<![\w-])(?:disabled|readOnly)(?:\s*=\s*\{\s*true\s*\})?(?![\w=-])")


def _is_readonly(attrs: str) -> bool:
    return _READONLY.search(attrs) is not None


def _in_cls(j: Jsx, idx: int, c: str) -> bool:
    return any(j.has_cls(a, c) for a in j.ancestors(idx))


# ── GC-072 READONLY-TEXTCTRL (Low) — 조회 전용 영역은 TextCtrl 없이 값 직접 바인딩 ──
# 개발자C 선임 물품등록 수정요청 #1 (2026-11-06). 입력 컨트롤이 전부 disabled/readOnly TextCtrl 인 form-table 은
# 조회 전용 표다 → <div>{값}</div> 로 바인딩 (VFB004_03 물품명·총수량·물품규격). 일부만 disabled 인 입력폼은 정상.
def readonly_textctrl_hits(src: str) -> list[str]:
    j = Jsx(src)
    out = []
    for i, el in enumerate(j.els):
        if el["name"] != "div" or not j.has_cls(el, "form-table") or _in_cls(j, i, "search-box"):
            continue
        ctrls = [j.els[k] for k in j.inside(i) if _INPUT_CTRL.match(j.els[k]["name"])]
        if len(ctrls) >= 2 and all(c["name"] == "TextCtrl" and _is_readonly(c["attrs"]) for c in ctrls):
            out.append(f"L{j.line(el['start'])}: 조회 전용 영역에 disabled TextCtrl {len(ctrls)}개 — "
                       f"<div>{{값}}</div> 로 직접 바인딩 (VFB004_03 기본정보 패턴)")
    return out


# ── GC-073 NOTICE-CLASS (Low) — 안내문은 한 줄 info-text, 두 줄 이상 message-box01 ──
# 개발자C 선임 수정요청 #2. ※ 안내문을 일반 <p>/<span> 에 두거나, info-text 안에 여러 줄(<br>·li 2개+)을 넣는 경우.
def notice_class_hits(src: str) -> list[str]:
    j = Jsx(src)
    out = []
    masked = _STR.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), j.s)  # 문자열 속 HTML(템플릿) 제외 — VAE012_01 실측
    for m in re.finditer(r">([^<>{}]*※[^<>{}]*)<", masked):
        pos = m.start(1)
        host = max((k for k, e in enumerate(j.els) if e["end"] < pos < e["close"]),
                   key=lambda k: j.els[k]["start"], default=None)
        chain = ([j.els[host]] + list(j.ancestors(host))) if host is not None else []
        if any(j.has_cls(e, "item-cont") for e in chain):
            continue  # 입력칸 옆 짧은 주석("※ 부가세 제외 금액")은 안내 박스가 아니다 — VAC008 실측
        if not any(j.has_cls(e, "info-text") or j.has_cls(e, "message-box01") for e in chain):
            out.append(f"L{j.line(pos)}: ※ 안내문이 info-text/message-box01 밖 — 한 줄이면 info-text, 두 줄 이상이면 message-box01")
    for i, el in enumerate(j.els):
        if j.has_cls(el, "info-text"):
            body = j.s[el["end"]:el["close"]]
            if re.search(r"<br\b", body) or len(re.findall(r"<li\b", body)) >= 2:
                out.append(f"L{j.line(el['start'])}: info-text 안에 여러 줄 — 두 줄 이상은 message-box01")
    return out


# ── GC-074 POPUP-TEXT-BUTTON (Low) — 팝업 조회는 CommPopCtrl(코드+버튼) ──
# 개발자C 선임 수정요청 #3 (TEST11.tsx 예제). 조회 버튼은 코드 입력칸에 붙은 조합(CommPopCtrl, 또는 같은 input-group 의
# TextCtrl+아이콘 버튼 — VFB004·VFB004_01 작업자 코드)이어야 한다. 한 칸(item-cont)에서 버튼이 입력칸과 떨어져
# 따로 놓인 구성만 잡는다.
_OPENS_MODAL = re.compile(r"\bopenModal\w*\s*\(|\bset\w*Modal\w*(?:Open|Show|Visible)\w*\s*\(\s*true|\bPopup\w*\s*\(")
_SEARCH_TEXT = re.compile(r"""^\s*(?:["'](?:검색|조회|찾기)?["']|getMsg\(\s*["']1["']\s*\))\s*$""")


def _is_lookup_button(j: "Jsx", el: dict, bodies: dict) -> bool:
    """검색·조회 모양(텍스트 없음·'검색'·'조회'·getMsg('1')·bi-search) 이면서 onClick 이 팝업을 여는 버튼."""
    a = el["attrs"]
    txt = re.search(r"""\btext=(?:("[^"]*"|'[^']*')|\{([^{}]*)\})""", a)
    looks = (txt is None or _SEARCH_TEXT.match(txt.group(1) or txt.group(2) or "")) or "bi-search" in a
    oc = re.search(r"\bonClick=\{", a)
    if not looks or not oc:
        return False
    expr = _block(a, oc.end() - 1)
    called = re.findall(r"\b(\w+)\s*\(", expr) + re.findall(r"onClick=\{\s*(\w+)\s*\}", a)
    return bool(_OPENS_MODAL.search(expr)) or any(_OPENS_MODAL.search(bodies.get(c, "")) for c in called)


def _fn_bodies(s: str) -> dict:
    return {m.group(1) or m.group(2): _block(s, m.end() - 1) for m in _FN_DECL.finditer(s)}


def popup_text_button_hits(src: str) -> list[str]:
    j = Jsx(src)
    bodies = _fn_bodies(j.s)
    out = []
    for i, el in enumerate(j.els):
        if el["name"] != "div" or not j.has_cls(el, "item-cont"):
            continue
        kids = j.inside(i)
        if not any(j.els[k]["name"] == "TextCtrl" for k in kids):
            continue
        for k in kids:
            if j.els[k]["name"] != "ButtonCtrl" or not _is_lookup_button(j, j.els[k], bodies):
                continue
            grp = next((a for a in j.ancestors(k) if j.has_cls(a, "input-group")), None)
            attached = grp is not None and "<TextCtrl" in j.s[grp["start"]:grp["close"]]
            if not attached:
                out.append(f"L{j.line(j.els[k]['start'])}: 조회 버튼이 입력칸과 떨어져 있음 — CommPopCtrl(코드+버튼) "
                           f"또는 같은 input-group 에 붙인 아이콘 버튼으로 (TEST11 예제)")
                break
    return out


# ── GC-075 FORM-HEADER (Low) — 페이지 입력폼 위에 sec-header 제목 ──
# 개발자C 선임 수정요청 #4. 모달(onClose prop)은 창 제목이 헤더 역할이라 제외(모달 입력폼 1,125개 중 헤더 26%, 2026-11-10 실측).
_MODAL = re.compile(r"\bonClose\s*[?:]|\{[^}]*\bonClose\b[^}]*\}\s*:\s*\w*Props|function\s+\w+\s*\(\s*\{[^)]*\bonClose\b")


def form_header_hits(src: str) -> list[str]:
    j = Jsx(src)
    if _MODAL.search(j.s):
        return []
    out = []
    anchors = []  # (start, kind)
    for i, el in enumerate(j.els):
        # sec-header 감싸개 없이 header-gr / tit-h3 만 둔 제목도 헤더로 인정 (TAB001_06·VHC002 실측)
        if (el["name"] == "div" and (j.has_cls(el, "sec-header") or j.has_cls(el, "header-gr"))) or j.has_cls(el, "tit-h3"):
            anchors.append((el["start"], "header"))
        elif el["name"] == "div" and j.has_cls(el, "search-box"):
            anchors.append((el["start"], "block"))
        elif el["name"] == "GridCtrl" or (el["name"] == "div" and j.has_cls(el, "tab-content")):
            anchors.append((el["close"], "block"))
    for i, el in enumerate(j.els):
        if el["name"] != "div" or not j.has_cls(el, "form-table") or _in_cls(j, i, "search-box"):
            continue
        if any("Modal" in a["name"] for a in j.ancestors(i)):
            continue  # 화면 안에 띄운 모달(ModalBase 등) 속 폼 — 모달 제목이 헤더 (STC002 실측)
        ctrls = [j.els[k] for k in j.inside(i) if _INPUT_CTRL.match(j.els[k]["name"])]
        if not ctrls or all(_is_readonly(c["attrs"]) for c in ctrls):
            continue  # 조회 전용 표는 GC-072 담당
        prev = [a for a in anchors if a[0] < el["start"]]
        if not prev or max(prev)[1] != "header":
            out.append(f"L{j.line(el['start'])}: 입력폼 위에 헤더 없음 — <div className=\"sec-header\"><div className=\"header-gr\">"
                       f"<h3 className=\"tit-h3\">○○ 등록</h3></div></div>")
    return out


# ── GC-076 GRID-BUTTON-PLACE (Low) — 그리드 행 작업 버튼은 그리드 상단 우측 ──
# 개발자C 선임 수정요청 #6·#7. 선택행 삭제·행 추가·행 저장 버튼은 GridCtrl renderBefore/AfterButtons(툴바 우측)
# 또는 그리드 위 sec-header 에. 그리드 아래·폼 하단 btn-gr 금지.
_GRID_SEL = re.compile(r"Ref\.current\??\.(?:getSelectedRows|getSelectedKeys|getSelectedRowsSnapshot)\b")
_GRID_EDIT = re.compile(r"Ref\.current\??\.(?:addRow|save|getChangedRowsSnapshot)\b")
_FN_DECL = re.compile(r"\b(?:const|let)\s+(\w+)\s*=\s*(?:useCallback\(\s*)?(?:async\s*)?(?:\([^()]*\)|\w+)\s*(?::\s*[^=]+?)?=>\s*\{"
                      r"|\b(?:async\s+)?function\s+(\w+)\s*\([^()]*\)[^{]*\{")


def _block(s: str, open_brace: int) -> str:
    depth, q, i = 0, None, open_brace
    while i < len(s):
        c = s[i]
        if q:
            if c == "\\":
                i += 1
            elif c == q:
                q = None
        elif c in "\"'`":
            q = c
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return s[open_brace:i + 1]
        i += 1
    return s[open_brace:]


def grid_button_place_hits(src: str) -> list[str]:
    j = Jsx(src)
    s = j.s
    bodies = _fn_bodies(s)
    kind = {n: ("선택행" if _GRID_SEL.search(b) else "행 편집" if _GRID_EDIT.search(b) else "") for n, b in bodies.items()}
    for _ in range(2):  # 한 단계 위 래퍼(handleX → doDelete) 까지
        for n, b in bodies.items():
            if not kind[n]:
                called = [c for c in re.findall(r"\b(\w+)\s*\(", b) if kind.get(c)]
                if called:
                    kind[n] = kind[called[0]]
    # 그리드 툴바 영역 — render(Before|After)Buttons={[…]} 와 거기서 참조하는 상수 선언
    spans = []
    for m in re.finditer(r"render(?:Before|After)Buttons=\{", s):
        blk = _block(s, m.end() - 1)
        spans.append((m.start(), m.start() + len(blk) + len(m.group(0))))
        for ident in set(re.findall(r"\b([A-Za-z_]\w*)\b", blk)):
            d = re.search(r"\b(?:const|let)\s+" + re.escape(ident) + r"\b[^=;\n]*=\s*", s)
            if d:
                spans.append((d.start(), d.end() + len(_expr_after(s, d.end()))))
    out = []
    for i, el in enumerate(j.els):
        if el["name"] != "ButtonCtrl" or any(a <= el["start"] < b for a, b in spans) or _in_cls(j, i, "sec-header"):
            continue
        oc = re.search(r"\bonClick=\{", el["attrs"])
        if not oc:
            continue
        expr = _block(el["attrs"], oc.end() - 1)
        hit = next((kind[n] for n in re.findall(r"\b(\w+)\b", expr) if kind.get(n)), "")
        txt = re.search(r"""\btext=(?:"([^"]*)"|'([^']*)'|\{([^}]*)\})""", el["attrs"])
        label = next((g for g in txt.groups() if g), "") if txt else ""
        gid = (re.search(r"""\bgroupId=["']([A-Z]+)""", el["attrs"]) or [None, ""])[1]
        is_del = gid == "DELETE" or "삭제" in label or re.search(r"getMsg\(\s*['\"]4['\"]", label)
        is_add = gid in ("INSERT", "ADD") or re.search(r"추가|신규", label) or re.search(r"getMsg\(\s*['\"]2['\"]", label)
        is_save = gid == "SAVE" or "저장" in label or re.search(r"getMsg\(\s*['\"]3['\"]", label)
        # 원문 #6 = 선택행 '삭제', #7 = 행 '추가·삭제·저장' 만. 선택 팝업 확인·결재·복사 같은 동작 버튼은 대상 아님
        # (VFPOPMulpumSeontag 저장·VGC008 결재올림취소·TCA006_03 복사 실측 오탐)
        if (hit == "선택행" and is_del) or (hit == "행 편집" and (is_add or is_del or is_save)):
            out.append(f"L{j.line(el['start'])}: {hit} 버튼({label.strip()}) 이 그리드 툴바 밖 — "
                       f"GridCtrl renderBefore/AfterButtons(그리드 상단 우측)로")
    return out


# ── GC-081~083 — 개발자C 선임 물품마스터등록 확인사항 (2026-11-18) ──
def grid_title_hits(src: str) -> list[str]:
    """GC-081 GRID-TITLE — 모든 GridCtrl 에 gridTitle. 스프레드 props 는 값을 알 수 없어 제외."""
    s = strip_comments(src)
    return [f"L{_line(s, pos)}: <GridCtrl> 에 gridTitle 없음 — SPEC·ASIS 제목 또는 '{{업무명}} 목록'"
            for pos, tag in _gridctrl_tags(s)
            if not re.search(r"\bgridTitle\s*=", tag) and "{..." not in tag]


def search_col_hits(src: str) -> list[str]:
    """GC-082 SEARCH-COL — 메뉴 화면 조회조건 항목은 col-md-6 col-xxl-3.
    모달·탭 조각은 폭이 달라 제외(THD023_02 800px 모달은 25% 가 약 190px)."""
    j = Jsx(src)
    if _MODAL.search(j.s) or "<PageHeader" not in j.s:
        return []
    out = []
    for i, el in enumerate(j.els):
        if el["name"] != "div" or not j.has_cls(el, "item-tit") or not _in_cls(j, i, "search-box"):
            continue
        p = el["parent"]
        cls = j.cls(j.els[p]).split() if p is not None else []
        if any(c.startswith("col") for c in cls) and not {"col-md-6", "col-xxl-3"} <= set(cls):
            out.append(f"L{j.line(j.els[p]['start'])}: 조회조건 항목 '{' '.join(cls)}' — col-md-6 col-xxl-3 고정 "
                       f"(복합 컨트롤·형제 화면 관행도 예외 아님)")
    return out


def form_button_place_hits(src: str) -> list[str]:
    """GC-083 FORM-BUTTON-PLACE — 제목 줄(sec-header)의 추가·저장 버튼 바로 다음 영역이 입력폼이면 위반.
    다음 영역이 GridCtrl 이면 그리드 행 작업(GC-076)이라 제외."""
    j = Jsx(src)
    out = []
    for i, el in enumerate(j.els):
        if el["name"] != "ButtonCtrl" or not re.search(r"""\bgroupId=["'](?:SAVE|INSERT)\b""", el["attrs"]):
            continue
        head = next((a for a in j.ancestors(i) if j.has_cls(a, "sec-header")), None)
        if head is None:
            continue
        for nxt in j.els:
            if nxt["start"] < head["close"]:
                continue
            if nxt["name"] == "GridCtrl" or j.has_cls(nxt, "search-box"):
                break
            if nxt["name"] == "div" and j.has_cls(nxt, "form-table"):
                out.append(f"L{j.line(el['start'])}: 입력폼 추가·저장 버튼이 제목 줄(sec-header)에 있음 — "
                           f"입력폼 바로 아래 btn-gr text-end 로")
                break
    return out


RULES = [
    ("SEARCHBOX-MARGIN", "GC-044", searchbox_margin_hits, "search-box 여백(mb/mt) 표준 준수"),
    ("REPORT-TITLE", "GC-045", report_title_hits, "출력 title 지정"),
    ("REPORT-REQUIRED", "GC-046", report_required_hits, "출력 시 필수 검색조건 검증"),
    ("GRID-KEYEXPR", "GC-056", grid_keyexpr_hits, "GridCtrl keyExpr 지정", "High"),
    ("UTIL-IMPORT-PATH", "GC-057", util_import_hits, "util import 경로 @shared/lib", "Low"),
    ("GRID-DEAD-PROP", "GC-057", grid_dead_prop_hits, "컬럼 미사용 prop(numberFormat) 없음", "Low"),
    ("REPORT-ASIS-NAME", "GC-065", report_asis_name_hits, "ReportName TOBE 이름({TOBE_ID}P)", "High"),
    ("DROPDOWNCTRL-FORBIDDEN", "GC-066", dropdownctrl_hits, "DropdownCtrl 미사용(KI-060)", "High"),
    ("RANGE-LAYOUT", "GC-067", range_layout_hits, "범위 배치 row g-1 + col-auto ~", "Low"),
    ("TABLE-SM", "GC-069", table_sm_hits, "table-sm 미사용", "Low"),
    ("BUTTON-DEFAULT-SIZE", "GC-070", button_default_size_hits, "ButtonCtrl size=\"md\" 생략", "Low"),
    ("READONLY-TEXTCTRL", "GC-072", readonly_textctrl_hits, "조회 전용 영역 값 직접 바인딩", "Low"),
    ("NOTICE-CLASS", "GC-073", notice_class_hits, "안내문 info-text/message-box01", "Low"),
    ("POPUP-TEXT-BUTTON", "GC-074", popup_text_button_hits, "팝업 조회 CommPopCtrl", "Low"),
    ("FORM-HEADER", "GC-075", form_header_hits, "입력폼 sec-header 제목", "Low"),
    ("GRID-BUTTON-PLACE", "GC-076", grid_button_place_hits, "그리드 행 작업 버튼 그리드 상단 우측", "Low"),
    ("GRID-TITLE", "GC-081", grid_title_hits, "GridCtrl gridTitle 지정", "Low"),
    ("SEARCH-COL", "GC-082", search_col_hits, "조회조건 col-md-6 col-xxl-3", "Low"),
    ("FORM-BUTTON-PLACE", "GC-083", form_button_place_hits, "입력폼 추가·저장 버튼 폼 하단", "Low"),
]


def main():
    files = sys.argv[1:]
    if not files:
        print("사용법: python tools/tsx-style-checker.py <file.tsx> ...")
        sys.exit(1)
    for f in files:
        try:
            src = open(f, encoding="utf-8", errors="replace").read()
        except OSError:
            print(f"  {YELLOW}SKIP{NC} {f} 읽기 실패"); CNT["SKIP"] += 1
            continue
        name = re.split(r"[\\/]", f)[-1]
        for rule in RULES:
            label, gc, fn, ok = rule[:4]
            sev = rule[4] if len(rule) > 4 else "Low"
            hits = fn(src)
            if hits:
                _fail(f"[{name}] {ok} 위반 ({gc} {label}, {len(hits)}건)", hits, sev)
            else:
                _pass(f"[{name}] {ok} ({label})")
    print(f"TSX_RESULT: PASS={CNT['PASS']} FAIL={CNT['FAIL']} SKIP={CNT['SKIP']} CH={CNT['CH']}")
    sys.exit(1 if CNT["FAIL"] else 0)


if __name__ == "__main__":
    main()
