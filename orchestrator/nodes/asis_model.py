"""asis_model — ASIS .aspx(+.aspx.cs) 구조를 코드(정규식)로 추출해 Phase 1 에 "반드시 다룰 항목" 체크리스트로 주입한다(⑤-lite).

배경(VCJ003 LG↔JS 통제 비교): 조회버튼 OnClick 미배선·CompareValues 공란 보정·무페이징 스크롤·시간 리터럴을 한쪽 SPEC 만
운 좋게 잡았다 — LLM 편차. 매번 같은 추출을 프롬프트에 넣고, spec_check 가 SPEC 에 체크리스트 키워드가 없으면
needsConfirm 으로 게이트를 승격한다(gate_route 수정 없이).

키워드 규약: `keywords` 의 각 원소는 SPEC 에 **모두** 있어야 하는 조건이고, 원소 안의 `|` 는 대안(하나만 있으면 됨)이다.
비교는 공백만 무시하고 **대소문자는 구분**하는 부분일치(`covered`) — 대소문자 무시면 React `onClick` 이 ASIS
`OnClick` 을 덮어 미배선 항목이 커버로 오판된다(VCJ003 LG SPEC 실측). 대소문자 변형이 필요하면 대안으로 나열한다.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

_SKIP_DIRS = {"bin", "obj", "node_modules", ".git", ".vs", "packages"}

# phase1/quick-ref.md "권한·사용자조건 분기표" 수집 grep 과 동일 정규식 (GC-033)
_USER_COND = re.compile(
    r"if\s*\(.*(COMMCookies\.APP_|IsAdmin|IsYesanAdmin|APP_RoleCd)"
    r"|(COMMCookies\.APP_|IsAdmin|IsYesanAdmin)[^;]*\?"
    r"|switch\s*\(.*(COMMCookies\.APP_|IsAdmin)"
    r"|\.(Visible|Enabled|ClientEnabled|ReadOnly|[A-Za-z0-9]*Visible)\s*=\s*[^;=]*(COMMCookies\.APP_|IsAdmin|IsYesanAdmin)")
_COMMENT_LINE = re.compile(r"^\s*//")

_BUTTON = re.compile(r"<(asp:(?:Button|LinkButton|ImageButton)|\w+:Ex\w*Button)\b([^>]*)>", re.I | re.S)
_ATTR = r'\b{0}\s*=\s*"([^"]*)"'
_GRID_TAG = re.compile(r"<(asp:GridView|asp:DataGrid|\w+:ASPxGridView)\b([^>]*)>", re.I | re.S)
_SCROLL = re.compile(r"<\w+:ComDivScroll\b([^>]*)>", re.I | re.S)
_HEADER = re.compile(r'\bHeaderText\s*=\s*"([^"]*)"', re.I)
_SET_PARAM = re.compile(r'\.SetParam(\()\s*"([^"]+)"\s*,')
_COMPARE = re.compile(r"\b((?:\w+\.)?CompareValues)\s*\(")
_DECL_PREFIX = re.compile(r"\s*(?:public|private|protected|internal|static)\b")
_POPUP = re.compile(r"\b(PopUp\w*|window\.open|showModalDialog)\s*\(", re.I)
_COOKIE = re.compile(r"COMMCookies\.(APP_\w+)")
_NOT_POSTBACK = re.compile(r"if\s*\(\s*(?:!\s*(?:this\.|Page\.)?IsPostBack|(?:this\.|Page\.)?IsPostBack\s*==\s*false)\s*\)")
_POSTBACK = re.compile(r"if\s*\(\s*(?:this\.|Page\.)?IsPostBack\s*(?:==\s*true\s*)?\)")
_STMT_CALL = re.compile(r"^\s*(?:this\.|base\.)?([A-Za-z_]\w*)\s*\(", re.M)
_METHOD_DEF = re.compile(r"\b(?:private|protected|public|internal)\s+(?:static\s+|override\s+|virtual\s+|async\s+)*[\w<>\[\],]+\s+(\w+)\s*\([^)]*\)\s*\{")
_RETRIEVE_LIKE = re.compile(r"retrieve|search|select|bind|조회|loaddata|getdata|getlist", re.I)
_CS_KEYWORDS = {"if", "for", "foreach", "while", "switch", "using", "return", "catch", "lock", "new", "base", "this", "else"}
_TIME_DISPLAY = re.compile(r"(?<![\w:])(?:\d{1,2})?:\d{2}(?::\d{2})?(?![\w:])")
_CS_TIME_SUFFIX = re.compile(r'\+\s*"(00|24|0000|2400|000000|235959|2359)"')


# ───────────────────────── 파일 탐색 ─────────────────────────

def find_asis_aspx(args: dict, roots: list[Path]) -> tuple[Path | None, str]:
    """(aspx 경로, 출처). args.asis_path(있고 실재) → roots 순서(2024→2015)로 `**/{asis_id}.aspx`(대소문자 무시) 첫 매치."""
    given = str(args.get("asis_path") or "").strip()
    if given:
        g = Path(given)
        if g.suffix.lower() != ".aspx":
            g = g.with_name(g.name + ".aspx")
        if g.is_file():
            return g, "args"
    target = f"{args['asis_id']}.aspx".lower()
    for root in roots:
        if not root or not Path(root).is_dir():
            continue
        hits: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(str(root)):
            dirnames[:] = [d for d in dirnames if d.lower() not in _SKIP_DIRS]
            hits.extend(Path(dirpath) / f for f in filenames if f.lower() == target)
        if hits:
            return sorted(hits, key=lambda p: (len(p.parts), str(p)))[0], str(root)
    return None, ""


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


def _paren_args(text: str, open_idx: int) -> str:
    """text[open_idx] == '(' 의 짝 ')' 까지 안쪽 문자열."""
    depth = 0
    for i in range(open_idx, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return text[open_idx + 1:i]
    return text[open_idx + 1:]


def _line_of(text: str, idx: int) -> int:
    return text.count("\n", 0, idx) + 1


# ───────────────────────── C# 블록 ─────────────────────────

def _match_brace(text: str, open_idx: int) -> int:
    """text[open_idx] == '{' 의 짝 '}' 인덱스(없으면 len). 문자열·문자·주석을 건너뛴다."""
    depth, i, n = 0, open_idx, len(text)
    while i < n:
        c = text[i]
        if text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if c == '"':
            verbatim = i > 0 and text[i - 1] == "@"
            i += 1
            while i < n:
                if verbatim:
                    if text[i] == '"' and text[i + 1:i + 2] == '"':
                        i += 2
                        continue
                    if text[i] == '"':
                        break
                else:
                    if text[i] == "\\":
                        i += 2
                        continue
                    if text[i] in '"\n':
                        break
                i += 1
            i += 1
            continue
        if c == "'":
            j = text.find("'", i + 1 + (1 if text[i + 1:i + 2] == "\\" else 0))
            i = n if j < 0 else j + 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return n


def _block_after(text: str, end_of_cond: int) -> tuple[str, int]:
    """if 조건 뒤 본문(중괄호 블록 또는 단일 문장)과 그 끝 인덱스."""
    m = re.compile(r"\s*").match(text, end_of_cond)
    i = m.end() if m else end_of_cond
    if text[i:i + 1] == "{":
        j = _match_brace(text, i)
        return text[i + 1:j], j + 1
    j = text.find(";", i)
    j = len(text) if j < 0 else j + 1
    return text[i:j], j


def _methods(cs: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in _METHOD_DEF.finditer(cs):
        open_idx = m.end() - 1
        out.setdefault(m.group(1), cs[open_idx + 1:_match_brace(cs, open_idx)])
    return out


def _calls(body: str) -> list[str]:
    seen: list[str] = []
    for c in _STMT_CALL.findall(body):
        if c not in _CS_KEYWORDS and c not in seen:
            seen.append(c)
    return seen


# ───────────────────────── 추출 ─────────────────────────

def _buttons(aspx: str, cs: str) -> list[dict]:
    out = []
    for m in _BUTTON.finditer(aspx):
        attrs = m.group(2)
        bid = re.search(_ATTR.format("id"), attrs, re.I)
        if not bid:
            continue
        bid = bid.group(1)
        onclick = re.search(_ATTR.format("OnClick"), attrs, re.I)
        text = re.search(_ATTR.format("Text"), attrs, re.I)
        handler = bool(re.search(rf"\bvoid\s+{re.escape(bid)}_Click\s*\(", cs))
        wired_code = bool(re.search(rf"\b{re.escape(bid)}\s*\.\s*Click\s*\+=", cs))
        out.append({"id": bid, "tag": m.group(1), "text": text.group(1) if text else "",
                    "onclick": onclick.group(1) if onclick else "", "handler": handler, "wired_in_code": wired_code,
                    "unwired": (not onclick) and handler and not wired_code, "line": _line_of(aspx, m.start())})
    return out


def _page_load(cs: str) -> dict:
    res = {"found": False, "not_postback_calls": [], "postback_branch": False, "auto_retrieve": False, "via": ""}
    m = re.search(r"\bvoid\s+Page_Load\s*\([^)]*\)\s*\{", cs)
    if not m:
        return res
    open_idx = m.end() - 1
    body = cs[open_idx + 1:_match_brace(cs, open_idx)]
    res["found"] = True
    nb = _NOT_POSTBACK.search(body)
    methods = _methods(cs)
    if nb:
        block, end = _block_after(body, nb.end())
        calls = _calls(block)
        res["not_postback_calls"] = calls
        rest = body[end:].lstrip()
        res["postback_branch"] = rest.startswith("else") or bool(_POSTBACK.search(body))
        for c in calls:                          # 직접 또는 1단계 간접(InitControls 가 Retrieve 를 부르는 경우)
            if _RETRIEVE_LIKE.search(c):
                res["auto_retrieve"], res["via"] = True, c
                break
            inner = next((x for x in _calls(methods.get(c, "")) if _RETRIEVE_LIKE.search(x)), "")
            if inner:
                res["auto_retrieve"], res["via"] = True, f"{c}→{inner}"
                break
    else:
        res["postback_branch"] = bool(_POSTBACK.search(body))
        res["not_postback_calls"] = []
    return res


def _grid(aspx: str) -> dict:
    tags = list(_GRID_TAG.finditer(aspx))
    paging = [v for t in tags for v in re.findall(_ATTR.format("AllowPaging"), t.group(2), re.I)]
    size = [v for t in tags for v in re.findall(_ATTR.format("PageSize"), t.group(2), re.I)]
    scroll = [h for s in _SCROLL.finditer(aspx) for h in re.findall(_ATTR.format("Height"), s.group(1), re.I)]
    return {"count": len(tags), "kinds": [t.group(1) for t in tags], "allow_paging": paging, "page_size": size,
            "scroll_heights": scroll, "no_paging": bool(tags) and not any(v.lower() == "true" for v in paging),
            "headers": _HEADER.findall(aspx)}


def _visible_text(aspx: str) -> list[str]:
    """태그·서버주석·스크립트 블록을 지운 화면 텍스트 조각(줄 단위)."""
    t = re.sub(r"<%--.*?--%>", "", aspx, flags=re.S)
    t = re.sub(r"<(script|style)\b.*?</\1>", "", t, flags=re.S | re.I)
    t = re.sub(r"<%.*?%>", "", t, flags=re.S)
    t = re.sub(r"<[^>]+>", "\n", t)
    return [s.strip() for s in t.splitlines() if s.strip()]


def _literals(aspx: str, cs: str) -> dict:
    texts = _visible_text(aspx)
    times: list[str] = []
    for s in texts:
        for x in _TIME_DISPLAY.findall(s.replace("&nbsp;", " ").replace("&nbsp", " ")):
            if x not in times:
                times.append(x)
    nbsp = [s for s in texts if "&nbsp" in s and re.sub(r"&nbsp;?|\s", "", s)]
    suffix = []
    for x in _CS_TIME_SUFFIX.findall(cs):
        if x not in suffix:
            suffix.append(x)
    return {"time_display": times, "nbsp_texts": nbsp, "cs_time_suffix": suffix}


def _lines(text: str, pat: re.Pattern, skip_comment: bool = True) -> list[dict]:
    out = []
    for i, ln in enumerate(text.splitlines(), 1):
        if skip_comment and _COMMENT_LINE.match(ln):
            continue
        if pat.search(ln):
            out.append({"line": i, "text": ln.strip()[:200]})
    return out


def extract(aspx_path: Path) -> dict:
    """ASIS .aspx(+.aspx.cs) → 구조 모델(JSON 직렬화 가능). checklist 포함."""
    aspx = _read(aspx_path)
    cs_path = aspx_path.with_name(aspx_path.name + ".cs")
    cs = _read(cs_path) if cs_path.is_file() else ""
    # // 주석 줄은 빈 줄로(줄 번호 보존)
    cs_code = "\n".join("" if _COMMENT_LINE.match(ln) else ln for ln in cs.splitlines())
    params = []
    for m in _SET_PARAM.finditer(cs_code):                 # 괄호 균형 — 한 줄에 여러 SetParam 이 있어도 분리
        inner = _paren_args(cs_code, m.start(1))
        expr = inner.split(",", 1)[1] if "," in inner else ""
        params.append({"name": m.group(2), "expr": " ".join(expr.split()), "line": _line_of(cs_code, m.start())})
    compare = [{"call": m.group(1), "args": " ".join(_paren_args(cs_code, m.end() - 1).split()),
                "line": _line_of(cs_code, m.start())}
               for m in _COMPARE.finditer(cs_code)
               if not _DECL_PREFIX.match(cs_code[cs_code.rfind("\n", 0, m.start()) + 1:m.start()])]  # 메서드 정의 제외
    cond = _lines(cs, _USER_COND) + [{**x, "file": "aspx"} for x in _lines(aspx, _USER_COND)]
    popups = [{"call": m.group(1), "file": f, "line": _line_of(src, m.start())}
              for f, src in (("cs", cs_code), ("aspx", aspx)) for m in _POPUP.finditer(src)]
    cookies = sorted(set(_COOKIE.findall(cs_code)))
    # 감사 전용 = 쓰인 모든 줄이 공통 감사·인프라 인자 SetParam(@iblyeog_id 등) — 페이지 SPEC 이 다룰 대상 아님
    audit_only = []
    for c in cookies:
        pat = re.compile(rf"COMMCookies\.{c}\b")
        total = len(pat.findall(cs_code))
        in_infra = sum(len(pat.findall(p["expr"])) for p in params if _INFRA_PARAM.match(p["name"].lstrip("@")))
        if total and in_infra == total:
            audit_only.append(c)
    model = {"found": True, "aspx": str(aspx_path), "cs": str(cs_path) if cs else "",
             "buttons": _buttons(aspx, cs_code), "page_load": _page_load(cs_code),
             "set_params": params, "compare_values": {"present": bool(compare), "calls": compare},
             "grid": _grid(aspx), "literals": _literals(aspx, cs_code),
             "user_cond_count": len(cond), "user_cond": cond, "cookies": cookies, "cookies_audit_only": audit_only,
             "popups": popups}
    model["checklist"] = build_checklist(model)
    return model


# ───────────────────────── 체크리스트 ─────────────────────────

# GC-033 쿠키 키 → TOBE 필드명 (phase1/quick-ref.md 매핑). SPEC 이 TOBE 필드명으로만 써도 커버로 본다.
_COOKIE_TOBE = {"APP_GaeinNo": "sabeon|사번", "APP_EobmuCheoCd": "daehag2", "APP_EobmuBuCd": "hagbu2",
                "APP_EobmuSosogCd": "sosog2", "APP_EobmuSosogNm": "sosogNm2", "APP_InsaSosogCd": "sosogCd",
                "APP_InsaSosogNm": "sosogNm", "APP_UserNm": "userNm|성명|사용자명", "APP_ID": "userId|사용자ID|사용자 ID"}
# TOBE 공통 주입(감사·IP) — 페이지 SPEC 이 다룰 대상이 아니다(실측: SPEC 447건 중 APP_UserIP 미언급 48건 전부 감사 인자)
_COOKIE_SKIP = {"APP_UserIP"}
# SP 인자 중 프레임워크·감사 공통 인자 — 키워드에서 제외(본문에는 남긴다). 실측 오탐 상위: app_table_pk*·form_id/key·arg_name·*_IP
_INFRA_PARAM = re.compile(r"(?i)^(app_table_\w*|form_(id|key)|arg_name|rowstate|\w*_ip|ip\w*|(sujeong|iblyeog|deunglog)_id)$")


def _header_clean(h: str) -> str:
    h = re.sub(r"\{[^}]*\}", "", h)                 # {chk01:} 템플릿 토큰
    h = re.sub(r"<[^>]+>|&nbsp;?", "", h)           # <br/>·&nbsp
    return h.strip()


def build_checklist(m: dict) -> list[dict]:
    """SPEC 이 반드시 언급해야 할 항목. keywords: 원소 전부 필요, 원소 안 `|` 는 대안(대소문자 구분)."""
    out: list[dict] = []

    def add(cid: str, text: str, keywords: list[str]):
        out.append({"id": cid, "text": text, "keywords": [k for k in keywords if k]})

    for b in m.get("buttons") or []:
        if b.get("unwired"):
            add(f"btn-unwired-{b['id']}",
                f"{b['id']}('{b.get('text', '')}') 는 OnClick 미배선 — {b['id']}_Click 핸들러는 있으나 이벤트 연결이 없다"
                f"(.aspx:{b.get('line')}). 실서버 동작 확인 필요 — TOBE 버튼 동작의 근거를 SPEC 에 명시",
                [b["id"], "OnClick|미배선|미연결"])

    pl = m.get("page_load") or {}
    if pl.get("auto_retrieve"):
        add("pageload-auto-retrieve",
            f"첫 진입 자동조회 — Page_Load `!IsPostBack` 블록이 {pl.get('via')} 를 호출한다. TOBE 진입 시 자동조회 여부·초기 조건값 명시",
            ["자동조회|자동 조회|최초 조회|최초조회|초기 조회|초기조회|첫 진입|진입 시|Page_Load"])
    elif pl.get("found") and pl.get("postback_branch"):
        add("pageload-postback-only",
            "Page_Load 의 조회 호출은 postback 분기 전용 — 첫 진입 자동조회 아님(`!IsPostBack` 블록: "
            f"{', '.join(pl.get('not_postback_calls') or []) or '없음'}). TOBE 자동조회 여부 명시",
            ["postback|PostBack|Postback|포스트백", "자동조회|자동 조회|최초 조회|최초조회|초기 조회|초기조회"])

    g = m.get("grid") or {}
    if g.get("count") and g.get("no_paging"):
        sh = ", ".join(g.get("scroll_heights") or []) or "없음"
        add("grid-no-paging",
            f"그리드 무페이징(AllowPaging 미지정·ComDivScroll Height={sh}) — TOBE 페이징 채택 시 사유 명시",
            # 높이(ComDivScroll)만 옮겨 적고 페이징 결정을 안 다룬 SPEC 을 걸러야 한다(VCJ003 LG SPEC 실측) — 결정 어휘만
            ["페이징|paging|Paging|pageSize|PageSize|AllowPaging|scrollingType"])
    hdr = list(dict.fromkeys(h for h in (_header_clean(x) for x in g.get("headers") or []) if h))
    if hdr:
        add("grid-columns", f"그리드 컬럼 {len(hdr)}개 — 헤더: {', '.join(hdr)}. 전부 TOBE 컬럼에 대응(누락·추가 시 사유)",
            hdr)

    cv = m.get("compare_values") or {}
    if cv.get("present"):
        a = (cv.get("calls") or [{}])[0]
        add("compare-values",
            f"{a.get('call', 'CompareValues')}({a.get('args', '')}) — 기간 역순 swap·한쪽 공란 보정 규약. TOBE 기간 검증에 반영 여부 명시",
            ["CompareValues"])

    sp = m.get("set_params") or []
    if sp:
        names = list(dict.fromkeys(p["name"].lstrip("@") for p in sp))
        add("set-params",
            f"SP 파라미터 {len(sp)}개 — " + ", ".join(f"{p['name']}={p['expr']}" for p in sp)
            + ". 각 값의 출처(식)를 SPEC 파라미터 매핑에 기재(공통 감사·인프라 인자는 키워드 제외)",
            # SQL 파라미터는 대소문자 무관 — 원형·소문자·대문자 변형을 대안으로
            ["|".join(dict.fromkeys((n, n.lower(), n.upper()))) for n in names if not _INFRA_PARAM.match(n)])

    lit = m.get("literals") or {}
    if lit.get("time_display"):
        add("time-literal-display",
            f"화면 시간 리터럴 {' ~ '.join(lit['time_display'])} 표시"
            + (f" (라벨: {' / '.join(lit.get('nbsp_texts') or [])})" if lit.get("nbsp_texts") else "")
            + " — TOBE 표시 여부·생략 사유 명시",
            [t.lstrip(":") for t in lit["time_display"]])
    if lit.get("cs_time_suffix"):
        sx = lit["cs_time_suffix"]
        add("time-suffix-param",
            f"날짜 뒤 시간 접미 {', '.join(repr(s) for s in sx)} 를 붙여 SP 에 전달 — TOBE 인자 형식(자릿수) 동일 여부 명시",
            ["|".join([f'"{s}"' for s in sx] + [f"'{s}'" for s in sx] + ["접미", "suffix"])])

    for c in m.get("cookies") or []:
        if c in _COOKIE_SKIP or c in (m.get("cookies_audit_only") or []):
            continue
        alt = _COOKIE_TOBE.get(c, "")
        add(f"cookie-{c}", f"COMMCookies.{c} 사용 — TOBE 사용자 정보(/auth/user·서버 DTO) 출처 명시(GC-033 매핑"
                           + (f": {alt.split('|')[0]}" if alt else "") + ")",
            ["|".join(x for x in (c, c.replace("APP_", ""), alt) if x)])
    if m.get("user_cond_count"):
        add("user-cond", f"권한·사용자조건 분기 {m['user_cond_count']}건(quick-ref grep) — '### 권한·사용자조건 분기표' 에 한 분기 = 한 행",
            ["권한·사용자조건|사용자조건 분기|권한 분기|사용자 조건"])
    pops = m.get("popups") or []
    if pops:
        add("popups", f"팝업·새 창 호출 {len(pops)}건 — " + ", ".join(f"{p['call']}({p['file']}:{p['line']})" for p in pops)
            + ". TOBE 팝업 컴포넌트 매핑 명시",
            ["팝업|popup|Popup|PopUp|window.open|새 창|새창|리포트|Report"])
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s)


def covered(spec_text: str, item: dict) -> bool:
    t = _norm(spec_text)
    return all(any(_norm(alt) in t for alt in str(k).split("|") if alt.strip()) for k in item.get("keywords") or [])


def missing_items(spec_text: str, checklist: list[dict]) -> list[dict]:
    return [c for c in checklist or [] if c.get("keywords") and not covered(spec_text, c)]


# ───────────────────────── 노드 ─────────────────────────

def asis_model_node(deps):
    def asis_model(state: dict) -> dict:
        a = state["args"]
        p = deps.config.paths
        roots = [getattr(p, "asis_2024_root", None), getattr(p, "asis_2015_root", None)]
        path, src = find_asis_aspx(a, [Path(r) for r in roots if r])
        if not path:
            return {"asis_model": {"found": False, "reason": f"{a['asis_id']}.aspx 를 ASIS 2024·2015 루트에서 찾지 못함",
                                   "checklist": []},
                    "warnings": [f"ASIS 구조 추출 생략 — {a['asis_id']}.aspx 미발견 (체크리스트 없이 Phase 1 진행)"]}
        try:
            model = extract(path)
        except Exception as e:  # noqa: BLE001 — 추출 실패는 Phase 1 을 막지 않는다
            return {"asis_model": {"found": False, "reason": f"추출 실패: {e}", "checklist": []},
                    "warnings": [f"ASIS 구조 추출 실패 — {e} (체크리스트 없이 Phase 1 진행)"]}
        model["source"] = src
        return {"asis_model": model}
    return asis_model
