"""게이트 구간 — missing_obj_pre(코드 후보 + LLM 판정), gate_route/gate_lite(코드), spec_gate/autofix/confirm(LLM), interrupt 2개(순수).

판정 규칙의 정본은 .claude/workflows/migrate-asis-core.js(GC-034·GC-024·GC-053·GC-054·강화 #6). interrupt 노드는 순수 노드다 —
detail 파일(MISSINGOBJ.md·SPECGATE.md·PLCONFLICT.md)은 그 앞 노드가 쓰고, interrupt 노드는 decision 수신 + 상태 반환만 한다.
"""
from __future__ import annotations

import re
from pathlib import Path

from langgraph.types import interrupt

from ..prompts import render
from ..schemas import load_schema
from .common import bare_sp, llm, md_cell as _cell, nlit as _nlit

ACTIONS = {"recheck": "재검사 후 계속", "proceed": "사람 판단으로 계속(사유 기록)", "abort": "중단(blocked)"}
TARGET_MISSING = "(호출 대상 — 화면에서 직접 호출)"


# ── 마크다운 detail 파일 ──
def write_missing_md(path: Path, tobe_id: str, missing: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = "\n".join(f"| {_cell(m.get('object'))} | {_cell(m.get('kind'))} | {_cell(m.get('referencedBy'))} | {_cell(m.get('usage'))} |"
                     for m in missing)
    path.write_text(f"# {tobe_id} 미존재 참조 객체 (GC-034)\n\n"
                    "ASIS SP 가 참조하지만 DB 에 없는 객체다. 자동 생성·치환 금지 — PL 확인 후 resume 한다.\n\n"
                    f"| 객체 | 종류 | 참조 SP | 쓰임 |\n|---|---|---|---|\n{rows}\n", encoding="utf-8")


def write_findings_md(path: Path, title: str, findings: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = "\n".join(f"| {_cell(f.get('severity'))} | {_cell(f.get('title'))} | {_cell(f.get('detail'))} | {_cell(f.get('recommendation'))} |"
                     for f in findings)
    path.write_text(f"# {title}\n\n결함 {len(findings)}건\n\n| 심각도 | 제목 | 근거 | 권고 |\n|---|---|---|---|\n{rows}\n",
                    encoding="utf-8")


# ── missing_obj_pre (GC-034) ──
def missing_candidates_sql(sp_names: list[str]) -> str:
    """읽기 전용 SELECT 1문. ① 대상 SP 자체가 없으면 kind='proc' 확정행 ② 대상 SP 의 미해결 참조 후보(kind='')."""
    ph = ", ".join(_nlit(n) for n in sp_names)
    vals = ", ".join(f"({_nlit(n)})" for n in sp_names)
    return ("SELECT N'" + TARGET_MISSING + "' AS referenced_by, v.n AS obj, '' AS sch, '' AS db, 'proc' AS kind "
            f"FROM (VALUES {vals}) AS v(n) WHERE NOT EXISTS (SELECT 1 FROM sys.procedures p WHERE p.name = v.n) "
            "UNION ALL "
            "SELECT OBJECT_NAME(d.referencing_id) AS referenced_by, d.referenced_entity_name AS obj, "
            "ISNULL(d.referenced_schema_name, '') AS sch, ISNULL(d.referenced_database_name, '') AS db, '' AS kind "
            "FROM sys.sql_expression_dependencies d JOIN sys.procedures p ON p.object_id = d.referencing_id "
            f"WHERE p.name IN ({ph}) AND d.referenced_id IS NULL AND d.referenced_server_name IS NULL "
            "AND d.referenced_entity_name NOT LIKE '#%'")


def _empty_missing(db_ok: bool) -> dict:
    return {"dbOk": db_ok, "missing": [], "external": [], "dynamicSqlSps": []}


def missing_obj_pre_node(deps):
    def missing_obj_pre(state: dict) -> dict:
        reset = {"fix_rounds": {"missing_recheck": 0}}
        p1 = state["p1"]
        names = sorted({bare_sp(n) for n in (p1.get("asisSpNames") or []) if n and str(n).strip()})
        if p1.get("backendSkip") or not names:
            return {"missing_pre": _empty_missing(True), **reset}
        try:
            rows = deps.mssql.query(missing_candidates_sql(names))
        except Exception as e:  # noqa: BLE001 — DB 미연결은 미검사로 진행(JS 와 동일)
            return {"missing_pre": _empty_missing(False), "warnings": [f"참조 객체 검사 실패(DB) — {e} (GC-034 미검사로 진행)"], **reset}
        if not rows:
            return {"missing_pre": _empty_missing(True), **reset}

        direct = [{"object": r["obj"], "kind": "proc", "referencedBy": r["referenced_by"], "usage": "대상 SP 자체가 DB 에 없음"}
                  for r in rows if r.get("kind") == "proc"]
        cands = [{"referencedBy": r["referenced_by"], "object": ".".join(x for x in (r.get("db"), r.get("sch"), r["obj"]) if x)}
                 for r in rows if r.get("kind") != "proc"]
        warnings: list[str] = []
        metrics: list[dict] = []
        judged: list[dict] = []
        dyn: list[str] = []
        if cands:
            out, metrics = llm(deps.runner, "missing_judge", render("missing_judge", candidates=cands, sp_names=names),
                               model="sonnet", schema=load_schema("MISSING_JUDGE"), timeout_s=900)
            if out is None:
                judged = [{**c, "kind": "unknown", "usage": "(LLM 판정 실패 — 후보 그대로)"} for c in cands]
                warnings.append(f"참조 객체 판정(LLM) 실패 — 미해결 후보 {len(cands)}건을 미존재로 간주 (GC-034)")
            else:
                judged, dyn = list(out["missing"]), list(out["dynamicSqlSps"])

        allm = direct + judged
        ext = [x for x in allm if x["kind"] == "external-db"]
        real = [x for x in allm if x["kind"] != "external-db"]
        if ext:
            warnings.append(f"외부 DB 참조 {len(ext)}건 — 이 서버에서 확인 불가(차단 안 함): {', '.join(x['object'] for x in ext)}")
        if real:  # interrupt 노드는 순수해야 하므로 detail 파일은 여기서 쓴다
            write_missing_md(deps.config.paths.fix_logs_root / f"{state['args']['tobe_id']}_MISSINGOBJ.md", state["args"]["tobe_id"], real)
        res = {"missing_pre": {"dbOk": True, "missing": real, "external": ext, "dynamicSqlSps": dyn}, "metrics": metrics, **reset}
        if warnings:
            res["warnings"] = warnings
        return res
    return missing_obj_pre


def missing_interrupt_payload(tobe_id: str, missing: list[dict], detail_path: str) -> dict:
    return {"point": "MISSING_OBJECTS", "tobe_id": tobe_id,
            "summary": f"ASIS 참조 객체 {len(missing)}건 DB 미존재 — 자동 생성·치환 금지, PL 확인 필요 (GC-034)",
            "detail_path": detail_path, "missing": missing, "actions": ACTIONS}


def missing_route(state: dict) -> str:
    mp = state.get("missing_pre") or {}
    return "missing_interrupt" if mp.get("missing") and not state.get("missing_ack") else "gate_route"


def missing_interrupt_node(deps):
    def missing_interrupt(state: dict) -> dict:
        tobe_id = state["args"]["tobe_id"]
        path = deps.config.paths.fix_logs_root / f"{tobe_id}_MISSINGOBJ.md"
        decision = interrupt(missing_interrupt_payload(tobe_id, state["missing_pre"]["missing"], str(path)))
        action, _, note = str(decision).partition("|")
        if action == "abort":
            return {"status": "blocked", "block_reason": "MISSING_OBJECTS"}
        if action == "proceed":
            return {"missing_ack": True, "missing_decision": note.strip() or "원문 이름 유지"}
        return {"missing_ack": False, "fix_rounds": {"missing_recheck": 1}}
    return missing_interrupt


# ── gate_route / gate_lite (강화 #6) ──
def gate_route(state: dict) -> str:
    if not (state.get("flags") or {}).get("spec_verify", True):
        return "sp_ownership"
    p1 = state["p1"]
    cnt = p1.get("userCondCount") or 0
    rows = p1.get("userCondRows")
    gap = cnt > 0 and (rows if rows is not None else -1) < cnt
    heavy = ((p1.get("difficulty") or 0) >= 3 or p1.get("reuseSP") or p1.get("needsConfirm") or gap
             or bool((state.get("equiv") or {}).get("same")) or bool((state.get("pl_sp") or {}).get("notInList")))
    return "spec_gate" if heavy else "gate_lite"


_EMPTY = re.compile(r"없음|미사용|불필요|해당없음|해당 없음", re.I)
# 자리표시자 — `Retrieve()` 같은 메서드 호출의 빈 괄호는 제외(식별자 바로 뒤 괄호), 표 칸이 통째로 '미정' 인 경우만
_PLACEHOLDER = re.compile(r"\bTODO\b(?!\s*주석)|\bTBD\b|(?<![\w가-힣])\(\s*\)|\|\s*미정\s*\|")
_DB_META = re.compile(r"^## DB 메타 — SP 명명 고정[^\n]*\n(.*?)(?=^#{1,2} |\Z)", re.S | re.M)


def _section_body(text: str, head: re.Pattern) -> str:
    """head 에 맞는 제목부터 같은 수준 이상의 다음 제목 전까지. `# [SUBPAGE:` 형식은 하위가 `##`, `## [SUBPAGE:` 형식은 `###`."""
    m = head.search(text)
    if not m:
        return ""
    level = len(m.group(1))
    end = re.compile(rf"^#{{1,{level}}} ", re.M).search(text, m.end())
    return text[m.end():end.start() if end else len(text)]


def _subpage_section(text: str, sub: str) -> str:
    """요청 SUBPAGE 상세 섹션 본문. 정확 일치 → (MAIN) 메인/상세 제목 → 첫 SUBPAGE 섹션 → (SUBPAGE 제목 없음) 문서 전체."""
    pats = [rf"^(#{{1,2}}) \[SUBPAGE:\s*{re.escape(sub)}\][^\n]*\n"]
    if sub == "MAIN":
        pats.append(r"^(#{1,2}) [^\n]*(?:MAIN|메인|상세)[^\n]*\n")
    pats.append(r"^(#{1,2}) \[SUBPAGE:[^\n]*\n")
    for pat in pats:
        body = _section_body(text, re.compile(pat, re.M))
        if body.strip():
            return body
    # SUBPAGE 제목 없는 단일 페이지형 SPEC(SQD001·SVC001 등 실재) — 문서 전체가 상세
    return "" if re.search(r"^#{1,2} \[SUBPAGE:", text, re.M) else text


def spec_lite_metrics(text: str, sub: str) -> dict:
    """SPEC 텍스트만으로 GATE_LITE 를 결정론 산출(JS 의 haiku grep 지시와 같은 기준)."""
    empty = len(_EMPTY.findall(text))
    m = _DB_META.search(text)
    body = m.group(1).strip() if m else ""
    db_filled = bool(body) and len(body) > 40 and not _PLACEHOLDER.search(body) and "차세대_" in body
    blen = len(_subpage_section(text, sub).strip().encode("utf-8"))
    reasons = []
    if not db_filled:
        reasons.append("DB 메타 — SP 명명 고정 미충족" if m else "DB 메타 — SP 명명 고정 섹션 없음")
    if blen < 600:
        reasons.append(f"상세 섹션 빈약({blen}B)")
    if empty >= 8 and blen < 2000:
        reasons.append(f"단정 과다({empty}건) + 상세 {blen}B")
    return {"escalate": bool(reasons), "reason": " · ".join(reasons), "emptyAssertions": empty,
            "dbMetaFilled": db_filled, "specByteLen": blen}


def gate_lite_node(deps):
    def gate_lite(state: dict) -> dict:
        spec = deps.config.paths.specs_root / f"{state['args']['tobe_id']}_SPEC.md"
        try:
            text = spec.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        gl = spec_lite_metrics(text, state["args"]["subpage"])
        if not text:
            gl["reason"] = f"SPEC 없음·빈 파일({spec.name}) — " + gl["reason"]
        return {"gate_lite": gl}
    return gate_lite


def gate_lite_route(state: dict) -> str:
    return "spec_gate" if state["gate_lite"]["escalate"] else "sp_ownership"


# ── spec_gate / autofix / confirm ──
def _gate_ctx(deps, state: dict) -> dict:
    a = state["args"]
    p = deps.config.paths
    eq = state.get("equiv") or {}
    pl = state.get("pl_sp") or {}
    p1 = state["p1"]
    # StrictUndefined — spec_gate.md.j2 가 읽는 checklistMissing(asis_model 체크리스트 누락)을 항상 채운다
    p1 = {**p1, "checklistMissing": list(p1.get("checklistMissing") or [])}
    return {"args": a, "p1": p1, "spec_path": str(p.specs_root / f"{a['tobe_id']}_SPEC.md"),
            "commands_root": str(p.commands_root), "db_path": str(p.db_path),
            "equiv": {"same": eq.get("same") or [], "cross": list(eq.get("cross") or [])},
            "pl_sp": {"names": pl.get("names") or [], "notInList": pl.get("notInList") or []},
            "missing_pre": state.get("missing_pre") or {}}


def pl_conflict_findings(gate: dict) -> list[dict]:
    return [f for f in (gate or {}).get("findings", []) if str(f.get("title", "")).startswith("PL_CONFLICT:")]


def _write_gate_logs(deps, state: dict, gate: dict, stage: str) -> None:
    tobe_id = state["args"]["tobe_id"]
    root = deps.config.paths.fix_logs_root
    write_findings_md(root / f"{tobe_id}_SPECGATE.md",
                      f"{tobe_id} SPEC 게이트 ({stage}) — {gate.get('verdict')} · Critical {gate.get('critical')} / High {gate.get('high')} / Low {gate.get('low')}",
                      gate.get("findings") or [])
    pairs = pl_conflict_findings(gate)
    if pairs:
        pl = state.get("pl_sp") or {}
        write_findings_md(root / f"{tobe_id}_PLCONFLICT.md",
                          f"{tobe_id} 정답지 충돌 (GC-054) — 엑셀 {' · '.join(pl.get('names') or []) or '-'} ↔ SPEC {' · '.join(pl.get('notInList') or []) or '-'}",
                          pairs)


def spec_gate_node(deps):
    def spec_gate(state: dict) -> dict:
        out, m = llm(deps.runner, "spec_gate", render("spec_gate", **_gate_ctx(deps, state)),
                     agent="spec-verifier", schema=load_schema("GATE"), timeout_s=1500, fatal="GATE_FAILED")
        _write_gate_logs(deps, state, out, "1차")
        # 재검 플래그는 라우팅 1회 뒤 여기서 0 으로 — pl_recheck 도 함께 내려 facts 재진입 루프를 끊는다
        return {"gate": out, "metrics": m, "fix_rounds": {"gate_recheck": 0, "pl_recheck": 0}}
    return spec_gate


def gate_fix_route(state: dict) -> str:
    g = state["gate"]
    if g["critical"] > 0:
        return "spec_autofix"
    if pl_conflict_findings(g) and not state.get("pl_conflict_override"):
        return "pl_conflict_interrupt"
    return "sp_ownership"


def spec_autofix_node(deps):
    def spec_autofix(state: dict) -> dict:
        out, m = llm(deps.runner, "spec_autofix", render("spec_autofix", findings=state["gate"]["findings"], **_gate_ctx(deps, state)),
                     model="opus", schema=load_schema("AUTOFIX"), timeout_s=1500)
        return {"gate_auto_fixed": True, "gate": {**state["gate"], "fixReport": out}, "metrics": m}
    return spec_autofix


def gate_confirm_node(deps):
    def gate_confirm(state: dict) -> dict:
        first = state["gate"]
        rep = first.get("fixReport")
        first_findings = first.get("findings") or []
        if rep:  # GC-024 — 수정확인형(스코프 한정)
            prompt = render("gate_confirm", findings=first_findings, fix_report=rep, **_gate_ctx(deps, state))
        else:    # 수정보고 회수 실패 → 보수적으로 전수 재검증
            prompt = render("spec_gate", **_gate_ctx(deps, state))
        out, m = llm(deps.runner, "gate_confirm", prompt, agent="spec-verifier", schema=load_schema("GATE"),
                     timeout_s=1500, fatal="GATE_FAILED")
        if rep and out["critical"] == 0:  # 1차 High/Low 유실 방지 병합(Critical 은 수정 완료로 제외)
            titles = {f["title"] for f in out["findings"]}
            out = {**out, "findings": out["findings"] + [f for f in first_findings
                                                         if f["severity"] != "Critical" and f["title"] not in titles]}
        _write_gate_logs(deps, state, out, "수정확인" if rep else "전수 재검증")
        return {"gate": out, "metrics": m}
    return gate_confirm


def gate_after_confirm_route(state: dict) -> str:
    g = state["gate"]
    if g["critical"] > 0:
        return "gate_critical_interrupt"
    if pl_conflict_findings(g) and not state.get("pl_conflict_override"):
        return "pl_conflict_interrupt"
    return "sp_ownership"


# ── interrupt 2개 (순수) ──
def gate_critical_interrupt(state: dict) -> dict:
    tobe_id = state["args"]["tobe_id"]
    decision = interrupt({"point": "GATE_CRITICAL", "tobe_id": tobe_id,
                          "summary": f"SPEC 게이트 Critical {state['gate']['critical']}건 잔존 — SPEC 수정 후 recheck",
                          "detail_path": f"fix-logs/{tobe_id}_SPECGATE.md", "actions": ACTIONS})
    action = str(decision).partition("|")[0].strip()
    if action == "abort":
        return {"status": "blocked", "block_reason": "GATE_CRITICAL"}
    if action == "proceed":
        return {"gate_overridden": True}
    return {"fix_rounds": {"gate_recheck": 1}}


def pl_conflict_interrupt(state: dict) -> dict:
    tobe_id = state["args"]["tobe_id"]
    pairs = pl_conflict_findings(state["gate"])
    decision = interrupt({"point": "PL_CONFLICT", "tobe_id": tobe_id,
                          "summary": f"정답지 충돌 {len(pairs)}건 — 엑셀 오타·오매핑 의심",
                          "detail_path": f"fix-logs/{tobe_id}_PLCONFLICT.md", "pairs": pairs, "actions": ACTIONS})
    action = str(decision).partition("|")[0].strip()
    if action == "abort":
        return {"status": "blocked", "block_reason": "PL_CONFLICT"}
    if action == "proceed":
        return {"pl_conflict_override": True}
    return {"fix_rounds": {"pl_recheck": 1}}


def gate_interrupt_route(state: dict) -> str:
    """interrupt 노드 뒤 라우팅 — abort 면 END, recheck 면 해당 재검 노드, proceed 면 sp_ownership.

    proceed 라도 같은 게이트 결과에 PL_CONFLICT 가 남아 있고 수동승인 전이면 pl_conflict_interrupt (스펙 §6: Critical 이
    '우선'일 뿐 PL_CONFLICT 생략이 아니다). missing_interrupt 의 매핑은 이 키를 게이트 재판정(_gate_route)으로 보낸다.
    """
    if state.get("status") == "blocked":
        return "END"
    fr = state.get("fix_rounds") or {}
    if fr.get("gate_recheck") and not state.get("gate_overridden"):
        return "spec_gate"
    if fr.get("pl_recheck") and not state.get("pl_conflict_override"):
        return "facts"
    if fr.get("missing_recheck") and not state.get("missing_ack"):
        return "missing_obj_pre"
    if pl_conflict_findings(state.get("gate")) and not state.get("pl_conflict_override"):
        return "pl_conflict_interrupt"
    return "sp_ownership"
