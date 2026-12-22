"""프로그램 등록 노드 (GC-061) — migrate-asis Step 6 (step6-register.md) 의 코드 이식.

형식 A·MAIN 만. 기등록이면 등록 SP 재호출 없이 EE001U 권한 행만 보강(url 불일치는 경고).
신규면 형제 행의 단글자 코드·SPEC 화면명·pii-check(W 는 보수적으로 Y) 로 등록 SP 를 부른다.
쓰기는 MssqlWriter(허용 목록 2개) 로만, 조회는 MssqlReader 로. 실패는 warnings 로만(생성 결과를 지우지 않음).
verifier pipelineInputs 의 등록·url 권고는 자동 적용하지 않고 '등록 전 확인' 경고로만 띄운다 — LLM 산문을 코드가
해석해 DB 에 쓰면 조용히 틀린다(SOA004 실증: taa004m FK 가 양쪽 다 유효해 틀려도 오류가 안 남).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..adapters.tools import run_tool

PROC_REGISTER = "appdb1.차세대_부속_시스템관리_프로그램등록_프로그램등록_저장"
PROC_ROLE = "appdb1.차세대_부속_시스템관리_권한관리_Role별프로그램등록_저장"
ALLOWED_PROCS = (PROC_REGISTER, PROC_ROLE)
ROLE_ID = "EE001U"
SYSTEM_ID, SYSTEM_IP = "SYSTEM", "127.0.0.1"

_TRAIL = re.compile(r"^(.*?)(\d+)$")
_PII = re.compile(r"PII_RESULT\s+excel=(\S+)\s+print=(\S+)")
_PI_KEYS = re.compile(r"등록|url|taa005m|코드체계|메뉴", re.I)

# MssqlReader 는 SELECT 전용(';'·INTO 금지)
SQL_EXISTS = ("SELECT program_id, url, convert(nvarchar(200), program_nm) AS program_nm, system_cd, subsystem_cd, eobmu_cd "
              "FROM appdb1.taa005m WHERE program_id = ?")
SQL_SIBLING = ("SELECT TOP 1 system_cd, subsystem_cd, eobmu_cd FROM appdb1.taa005m WHERE program_id LIKE ? "
               "ORDER BY program_id")
SQL_ROLE = ("SELECT COUNT(*) AS cnt FROM appdb1.taa009m WHERE role_id = ? AND program_id = ? "
            "AND app_cd = 'H' AND seq = 1")


def reg_url(args: dict) -> str:
    seg = [s for s in (args.get("tobe_path") or "").split("/") if s]
    return "/" + "/".join(seg) + "/" if seg else ""


def eobmu_prefix(tobe_id: str) -> str:
    m = _TRAIL.match(tobe_id)
    return m.group(1) if m else tobe_id


def sort_seq(tobe_id: str) -> int:
    m = _TRAIL.match(tobe_id)
    return int(m.group(2)) if m else 999


def guess_codes(tobe_id: str) -> dict:
    """형제 행이 없을 때의 폴백 — taa005m 코드는 단글자(VJD025 → V/J/D)."""
    t = (tobe_id + "???")[:3]
    return {"system_cd": t[0], "subsystem_cd": t[1], "eobmu_cd": t[2]}


def skip_reason(args: dict, flags: dict, writer) -> str | None:
    if not flags.get("step6_register", True):
        return "플래그"
    if args.get("form") != "A":
        return "형식 B"
    if args.get("subpage", "MAIN") != "MAIN":
        return "서브페이지"
    if writer is None:
        return "쓰기 어댑터 없음"
    return None


# SPEC 화면명 줄 — `- **화면명**: X` / `- 화면명: X` / `화면명: X (설명)` / `| 화면명 | X (설명) |` 모두 인식
_SCREEN_NM = re.compile(r"^\s*(?:[-*]\s*)?\|?\s*\**화면명\**\s*(?:[:：]|\|)\s*(.+?)\s*\|?\s*$", re.M)
PROGRAM_NM_MAX_BYTES = 100  # taa005m.program_nm varchar(100) — CP949


def program_name(spec_path: Path) -> str:
    """SPEC 에서 화면명 원문 후보(정리 전). 화면명 줄이 없으면 H1 제목 — clean_menu_name 으로 정리·검증한다."""
    if not spec_path.is_file():
        return ""
    text = spec_path.read_text(encoding="utf-8", errors="replace")
    m = _SCREEN_NM.search(text)
    if m:
        return m.group(1).strip()
    m = re.search(r"^#\s+(.+)$", text, re.M)
    return m.group(1).strip() if m else ""


def clean_menu_name(raw: str, tobe_id: str) -> tuple[str, str]:
    """(정리된 메뉴명, 거부 사유). 사유가 비어 있지 않으면 등록에 쓰면 안 된다.

    VFI001 실사고(2026-11-12): SPEC 화면명 줄이 `- 화면명:`(굵게 없음)이라 못 찾고 H1
    `VFI001 SPEC — 장비심의위원회목록및현황` 전체가 program_nm 이 됐고, `—` 는 varchar(CP949)에서 `?` 로 깨졌다.
    """
    s = (raw or "").replace("**", "").replace("`", "").strip().strip("|").strip()
    # 끝 괄호 '설명'만 제거 — 공백 뒤 괄호 + SPEC 주석 표지(taa0·ASIS·URL·program_nm) 가 있을 때만.
    # '급여지급조회(대학)'·'교원자격증(나이스)' 같은 메뉴명 자체의 괄호는 보존 (실 tracker 31건 실측)
    s = re.sub(r"\s+[(（](?=[^()（）]*(?:taa0|ASIS|URL|program_nm))[^()（）]*[)）]\s*$", "", s).strip()
    # 접두 'VFI001 SPEC — ' 제거. '?' 는 이미 CP949 에서 깨진 구분자(— → ?) — 끝의 '이란?' 같은 정상 '?' 는 건드리지 않음
    s = re.sub(rf"^{re.escape(tobe_id)}(?:[_\s]*SPEC)?\s*[—–\-:：?]?\s*", "", s, flags=re.I).strip()
    if not s:
        return "", f"메뉴명 비어 있음(원문 {raw!r})"
    if s[0] in "?—–-:：|#*":
        return "", f"메뉴명이 기호로 시작: {s!r}"
    if re.search(r"SPEC", s, re.I) or tobe_id.lower() in s.lower():
        return "", f"메뉴명에 SPEC·페이지 ID 가 섞임: {s!r}"
    try:
        size = len(s.encode("cp949"))
    except UnicodeEncodeError:
        return "", f"메뉴명에 varchar(CP949) 로 저장 못 하는 문자(— 등): {s!r}"
    if size > PROGRAM_NM_MAX_BYTES:
        return "", f"메뉴명 {size}바이트 > {PROGRAM_NM_MAX_BYTES}: {s!r}"
    return s, ""


def pick_menu_name(p1_name: str, spec_path: Path, tobe_id: str) -> tuple[str, list[str]]:
    """Phase 1 menuName(구조화 출력) 우선, 없거나 부적합하면 SPEC 화면명. 둘 다 부적합이면 ('', 사유들)."""
    reasons: list[str] = []
    for src, raw in (("Phase1 menuName", p1_name), ("SPEC 화면명", program_name(spec_path))):
        if not raw:
            continue
        name, why = clean_menu_name(raw, tobe_id)
        if name:
            return name, []
        reasons.append(f"{src}: {why}")
    return "", reasons or ["Phase1 menuName·SPEC 화면명 모두 없음"]


def pii_flags(stdout: str) -> tuple[dict, list[str]]:
    m = _PII.search(stdout or "")
    if not m:
        return {"excel": False, "print": False}, ["개인정보 여부 미판정(pii-check 실패) — 등록은 N 으로 진행"]
    warns: list[str] = []
    out: dict = {}
    for key, val in (("excel", m.group(1)), ("print", m.group(2))):
        if val == "W":
            out[key] = True
            warns.append(f"개인정보 {key}=W(연락처·생년월일 등) — 보수적으로 Y 등록, 사람 대상 화면이 아니면 N 으로 수정")
        else:
            out[key] = val == "Y"
    return out, warns


def register_json(tobe_id: str, program_nm: str, codes: dict, url: str, seq: int, pii: dict, today: str) -> str:
    row = {"AppCd": "H", "SystemCd": codes["system_cd"], "SubsystemCd": codes["subsystem_cd"], "EobmuCd": codes["eobmu_cd"],
           "ProgramId": tobe_id, "ProgramNm": program_nm, "Url": url, "Seq": 1, "SortSeq": seq,
           "DispYn": True, "SayongYn": True, "MobileYn": True, "KorYn": False, "Bigo1Yn": True, "Bigo2Yn": True,
           "GaeinPrintYn": bool(pii.get("print")), "GaeinExcelYn": bool(pii.get("excel")),
           "LogYeoeYn": False, "GroupwareYn": False,
           "ProgramFrDt": f"{today}T00:00:00", "ProgramToDt": "2099-12-31T00:00:00", "Id": SYSTEM_ID, "Ip": SYSTEM_IP}
    return json.dumps([row], ensure_ascii=False)


def pipeline_warnings(verifier: dict | None) -> list[str]:
    out = []
    for p in (verifier or {}).get("pipelineInputs") or []:
        title = str(p.get("title") or "")
        detail = str(p.get("detail") or "")
        if _PI_KEYS.search(title) or _PI_KEYS.search(detail):
            out.append(f"등록 전 확인: {title}" + (f" — {detail}" if detail else ""))
    return out


def register_node(deps):
    def register(state: dict) -> dict:
        from ..graphs.main import status_log  # 순환 import 회피
        a = state["args"]
        tid = a["tobe_id"]
        p = deps.config.paths
        log = status_log(deps, tid)
        why = skip_reason(a, state.get("flags") or {}, getattr(deps, "writer", None))
        if why:
            log.append("⏭", f"등록 — {why}")
            return {"register": {"ran": False, "status": f"⏭ ({why})"}}
        warns = pipeline_warnings(state.get("verifier"))
        info: dict = {"ran": True, "url": reg_url(a)}
        try:
            rows = deps.mssql.query(SQL_EXISTS, (tid,))
            created = False
            if rows:
                info["existing"] = rows[0]
                db_url = (rows[0].get("url") or "").strip()
                if db_url.upper() != info["url"].upper():
                    warns.append(f"등록 url 불일치: DB {db_url!r} ↔ 생성 {info['url']!r} (메뉴 경로 확인)")
                codes = {k: rows[0].get(k) for k in ("system_cd", "subsystem_cd", "eobmu_cd")}
            else:
                sib = deps.mssql.query(SQL_SIBLING, (eobmu_prefix(tid) + "%",))
                if sib:
                    codes = {k: sib[0][k] for k in ("system_cd", "subsystem_cd", "eobmu_cd")}
                else:
                    codes = guess_codes(tid)
                    warns.append(f"형제 프로그램 없음 — 단글자 코드를 {codes} 로 추정 등록 (taa004m FK 는 통과해도 트리 위치 확인)")
                name, why = pick_menu_name((state.get("p1") or {}).get("menuName") or "",
                                           p.specs_root / f"{tid}_SPEC.md", tid)
                if not name:
                    raise RuntimeError("메뉴명 확정 실패 — 등록 생략, 수동 등록 필요 (" + " / ".join(why) + ")")
                r = run_tool([str(p.workspace_root / "tools" / "pii-check.py"), tid, str(p.tobe_root)],
                             cwd=p.workspace_root, summary_key=None, timeout_s=120)
                pii, pw = pii_flags(r.stdout if r.ran else "")
                warns += pw
                today = f"{deps.clock():%Y-%m-%d}"
                deps.writer.exec_proc(PROC_REGISTER, {
                    "json": register_json(tid, name, codes, info["url"], sort_seq(tid), pii, today),
                    "rowstate": "C", "id": SYSTEM_ID, "ip": SYSTEM_IP})
                created = True
                info.update(program_nm=name, pii=pii)
            info["codes"] = codes
            role_added = False
            if int(deps.mssql.query(SQL_ROLE, (ROLE_ID, tid))[0]["cnt"]) == 0:
                deps.writer.exec_proc(PROC_ROLE, {"role_id": ROLE_ID, "program_id": tid, "app_cd": "H", "seq": 1,
                                                  "ip": SYSTEM_IP, "id": SYSTEM_ID})
                role_added = True
            if not deps.mssql.query(SQL_EXISTS, (tid,)):
                raise RuntimeError("등록 SP 실행 후에도 taa005m 에 행이 없음")
            info["status"] = "✅ 신규+EE001U" if created else ("✅ 기등록+EE001U" if role_added else "✅ 기등록")
            info["created"], info["role_added"] = created, role_added
        except Exception as e:  # noqa: BLE001 — 등록 실패는 경고로만
            info["status"] = f"❌ ({type(e).__name__}: {str(e)[:120]})"
            warns.append(f"프로그램 등록 실패 — {e}")
        log.append("✔" if info["status"].startswith("✅") else "⚠", f"등록 — {info['status']}")
        out: dict = {"register": info}
        if warns:
            out["warnings"] = warns
        return out
    return register
