"""Phase 1 — ASIS 분석·SPEC 생성(LLM) + spec_check(코드, 정규식 재산출 + ASIS 체크리스트 대조) + answer_key(LLM, 실패 시 경고)."""
from __future__ import annotations

import re

from ..errors import FatalNodeError
from ..prompts import render
from ..schemas import load_schema
from .asis_model import missing_items
from .common import llm

# JS 코어 PHASE1 schema 설명·산문 게이트 트리거와 동일 정규식 (grep -lE)
_REUSE = re.compile(r"신규 생성 금지|기존.*SP.*호출|이미 DB에 존재")
_CONFIRM = re.compile(r"확인 필요|추정 금지|재확인")


def _paths(deps, tobe_id: str) -> dict:
    p = deps.config.paths
    return {"spec_path": str(p.specs_root / f"{tobe_id}_SPEC.md"),
            "log_path": str(p.logs_root / f"{tobe_id}_MIGRATE_LOG.md"),
            "commands_root": str(p.commands_root), "tobe_root": str(p.tobe_root),
            "asis_2024_root": str(p.asis_2024_root), "asis_2015_root": str(p.asis_2015_root)}


def _pl_sp(raw) -> dict:
    """StrictUndefined 템플릿이 참조하는 given·names·meta 를 항상 채운다."""
    raw = raw or {}
    return {"given": bool(raw.get("given")), "names": list(raw.get("names") or []), "meta": str(raw.get("meta") or "")}


def _asis_model(raw) -> dict:
    """StrictUndefined 템플릿이 읽는 found·aspx·checklist·summary 를 항상 채운다. summary = buttons/page_load/grid 원시 요약."""
    raw = raw or {}
    cl = [{"id": str(c.get("id", "")), "text": str(c.get("text", "")), "keywords": list(c.get("keywords") or [])}
          for c in raw.get("checklist") or []]
    summary = {k: raw[k] for k in ("buttons", "page_load", "grid") if k in raw}
    return {"found": bool(raw.get("found")), "aspx": str(raw.get("aspx") or ""), "reason": str(raw.get("reason") or ""),
            "checklist": cl, "summary": summary}


def phase1_node(deps):
    def phase1(state):
        a = state["args"]
        prompt = render("phase1", args=a, start_time=state.get("start_time", ""), facts=state.get("facts") or {},
                        pl_sp=_pl_sp(state.get("pl_sp")), asis_model=_asis_model(state.get("asis_model")),
                        **_paths(deps, a["tobe_id"]))
        out, m = llm(deps.runner, "phase1", prompt, model="opus", schema=load_schema("PHASE1"), fatal="PHASE1_FAILED")
        return {"p1": out, "metrics": m}
    return phase1


def spec_check_node(deps):
    """reuseSP·needsConfirm 은 LLM 자기보고 대신 SPEC 파일 정규식으로 재산출(게이트 트리거 결정론화).

    ASIS 체크리스트(asis_model.checklist) 항목의 키워드가 SPEC 에 없으면 p1.checklistMissing 에 남기고 needsConfirm=True
    로 게이트를 승격한다 — gate_route 는 이미 needsConfirm 을 정밀 게이트 트리거로 본다(수정 없이 동작)."""
    def spec_check(state):
        tobe_id = state["args"]["tobe_id"]
        spec = deps.config.paths.specs_root / f"{tobe_id}_SPEC.md"
        if not spec.is_file():
            raise FatalNodeError("SPEC_MISSING", str(spec))
        text = spec.read_text(encoding="utf-8", errors="replace")
        p1 = dict(state["p1"])
        p1["reuseSP"] = bool(_REUSE.search(text))
        p1["needsConfirm"] = bool(_CONFIRM.search(text))
        miss = missing_items(text, (state.get("asis_model") or {}).get("checklist") or [])
        p1["checklistMissing"] = [{"id": c["id"], "text": c["text"], "keywords": c["keywords"]} for c in miss]
        warn = []
        if miss:
            p1["needsConfirm"] = True
            warn.append(f"SPEC 이 ASIS 체크리스트 {len(miss)}건을 다루지 않음({', '.join(c['id'] for c in miss)}) — 정밀 게이트로 승격")
        # 메뉴명: LLM menuName → SPEC 화면명 줄 → H1 순. 'VFI001 SPEC — …' 접두·CP949 불가 문자는
        # 정리/거부한다 (register 노드와 같은 규칙 — tracker 메뉴명과 taa005m program_nm 이 같은 값을 쓰도록)
        from .register import pick_menu_name
        name, why = pick_menu_name(p1.get("menuName") or "", spec, tobe_id)
        p1["menuName"] = name
        if not name:
            warn.append("메뉴명 확정 실패 — " + " / ".join(why) + " (tracker 메뉴명·프로그램 등록 확인)")
        return {"p1": p1, "warnings": warn}
    return spec_check


def answer_key_node(deps):
    def answer_key(state):
        a = state["args"]
        prompt = render("answer_key", args=a, asis_file=state["p1"]["asisFile"], **_paths(deps, a["tobe_id"]))
        out, m = llm(deps.runner, "answer_key", prompt, agent="layout-sample-producer", timeout_s=1500)
        w = [] if out is not None else ["레이아웃 정답지 생성 실패 — 축 C·layout N/A"]
        return {"metrics": m, "warnings": w}
    return answer_key
