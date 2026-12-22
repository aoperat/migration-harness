#!/usr/bin/env python3
"""tools/facts-pack.py — Phase 1 앞에 결정론 조회를 전부 코드로 (GC-055 "정답지 선입력")

Phase 1 LLM 이 MCP 로 하던 조회(프로그램 목록·taa005m 명명 메타·같은 가족 SP·등가 SP 헤더·담당자)를
한 번에 JSON 으로 만든다. LLM 은 ASIS 읽기 + 이 파일만으로 SPEC 을 쓴다 — "AI 가 없다고 판단"류 오류의 원천 제거.

사용: python tools/facts-pack.py <TOBE_ID> <ASIS_ID> [--out path] [--json]
출력 요약줄: FACTS_RESULT: pl=exact|none|no-index taa005m=n family=n equiv=n pl_sp_exists=n/m
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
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
# 시스템명(약칭) 공식 매핑 (phase1/quick-ref — 폐기 접두사 일반행정/연구/학사행정 금지)
SYSTEM_ABBR = {"일반": "일반", "일반행정": "일반", "산학": "산학", "연구": "산학", "부속": "부속", "공통": "공통",
               "학사": "학사", "학사행정": "학사", "공학": "공학", "입학": "입학",
               "원스탑": "원스탑"}   # 차세대 원스탑(ONCE) — 엑셀 정답지 차세대_원스탑_일반행정_… (WAB 계열, 2026-11-04)
_PREV = re.compile(r"이전\s*프로시저명\s*[:：]\s*(.+)", re.I)


def load_pl():
    spec = importlib.util.spec_from_file_location("pl", HERE / "program-list" / "pl.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def header_prev(defn: str) -> str | None:
    head = "\n".join((defn or "").splitlines()[:80])
    m = _PREV.search(head)
    if not m:
        return None
    v = m.group(1).strip()
    v = re.split(r"\s*\(", v, maxsplit=1)[0]
    return re.sub(r"^\[?appdb1\]?\.", "", v).strip("[] ")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("tobe_id"); ap.add_argument("asis_id")
    ap.add_argument("--out", default=None); ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    tobe_id = a.tobe_id.strip().upper()
    asis_id = a.asis_id.strip()
    asis_base = re.sub(r"(_\d+)+$", "", asis_id)
    tobe_base = re.sub(r"(_\d+)+$", "", tobe_id)
    facts: dict = {"tobe_id": tobe_id, "asis_id": asis_id, "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
                   "program_list": None, "owner": "", "taa005m": [], "naming": None, "family_sps": [], "equiv": [],
                   "pl_sp_exists": [], "warnings": []}

    # ── 프로그램 목록 (엑셀) ──
    pl = load_pl()
    sp = pl.find_sp_names(tobe_id)
    rows = pl.load_json(pl.INDEX, {}).get("rows", []) if pl.INDEX.exists() else []
    mine = [r for r in rows if (r.get("tobe_id") or "").strip().upper() == tobe_id]
    facts["program_list"] = {
        "src": sp["src"], "excel_modified": sp["excel_modified"], "synced_at": sp["synced_at"],
        "tobe_sp": sp["names"], "asis_sp": sp["asis_names"],
        "rows": [{k: r.get(k) for k in ("sheet", "row", "mid", "sub", "name", "new_name", "asis_id", "asis_path",
                                        "tobe_path", "tables", "param", "report", "report_id", "tobe_report_id",
                                        "check", "fix", "note", "level", "crud") if r.get(k)} for r in mine],
    }
    facts["owner"] = pl.find_owner(tobe_id, rows)[0] if rows else ""
    if sp["src"] == "no-index":
        facts["warnings"].append("프로그램 목록 인덱스 없음 — pl.py download 필요")
    elif sp["synced_at"]:
        try:
            age = (dt.datetime.now() - dt.datetime.fromisoformat(sp["synced_at"])).days
            if age >= 7:
                facts["warnings"].append(f"프로그램 목록 동기화 {age}일 경과 ({sp['synced_at']})")
        except ValueError:
            pass

    # ── DB 메타 (taa005m → taa003m → taa004m → taa002m) · 가족 SP · 등가 헤더 ──
    try:
        import pymssql
        con = pymssql.connect(**DB_CONFIG); cur = con.cursor()
        ids = list(dict.fromkeys([asis_base, asis_id, tobe_base, tobe_id]))
        cur.execute("SELECT p.program_id, convert(nvarchar(200), p.program_nm), p.system_cd, p.subsystem_cd, p.eobmu_cd, "
                    "convert(nvarchar(200), s.system_nm), convert(nvarchar(200), b.subsystem_nm), convert(nvarchar(200), e.eobmu_nm), "
                    "p.parameter, p.url, p.sayong_yn, p.seq "
                    "FROM appdb1.taa005m p "
                    "LEFT JOIN appdb1.taa002m s ON s.system_cd=p.system_cd "
                    "LEFT JOIN appdb1.taa003m b ON b.system_cd=p.system_cd AND b.subsystem_cd=p.subsystem_cd "
                    "LEFT JOIN appdb1.taa004m e ON e.system_cd=p.system_cd AND e.subsystem_cd=p.subsystem_cd AND e.eobmu_cd=p.eobmu_cd "
                    f"WHERE p.program_id IN ({','.join('%s' for _ in ids)}) ORDER BY p.program_id, p.seq", tuple(ids))
        for r in cur.fetchall():
            facts["taa005m"].append({"program_id": r[0], "program_nm": r[1], "system_cd": r[2], "subsystem_cd": r[3],
                                     "eobmu_cd": r[4], "system_nm": r[5], "subsystem_nm": r[6], "eobmu_nm": r[7],
                                     "parameter": r[8], "url": r[9], "sayong_yn": r[10], "seq": r[11]})
        # TOBE 등록 행 우선 — ASIS 행은 구 체계(예: CEB01S 가 '안전관리' 아래)라 접두가 달라질 수 있다(TEC003 실측).
        # 서브페이지는 자기 행 → 부모 행 → ASIS 행 순.
        base_row = next((t for t in facts["taa005m"] if t["program_id"] == tobe_id), None) or \
            next((t for t in facts["taa005m"] if t["program_id"] == tobe_base), None) or \
            next((t for t in facts["taa005m"] if t["program_id"] == asis_base), None)
        facts["naming_source"] = base_row["program_id"] if base_row else None
        if base_row:
            sysnm = (base_row["system_nm"] or "").strip()
            # taa002m 의 TOBE 시스템명은 "차세대 일반행정" 처럼 접두가 붙는다(TEH002 실측) — 접두·공백 제거 후 매핑
            sys_core = re.sub(r"^차세대\s*", "", sysnm).replace(" ", "")
            abbr = next((v for k, v in sorted(SYSTEM_ABBR.items(), key=lambda kv: -len(kv[0])) if sys_core.startswith(k)), None)
            prog_nm = (base_row["program_nm"] or "").strip()
            facts["naming"] = {
                "system_nm": sysnm, "system_abbr": abbr, "subsystem_nm": base_row["subsystem_nm"],
                "eobmu_nm": base_row["eobmu_nm"], "program_nm": prog_nm,
                "prefix": f"차세대_{abbr}_{base_row['subsystem_nm']}_{base_row['eobmu_nm']}_{prog_nm}_" if abbr else None,
                "note": "6세그먼트 = 차세대_{시스템약칭}_{subsystem_nm}_{eobmu_nm}_{program_nm}_{기능어}. 괄호·(신) 원문 보존(GC-040·KI-073). "
                        "프로그램 목록 tobe_sp 가 있으면 그것이 우선(GC-054).",
            }
            if not abbr:
                facts["warnings"].append(f"시스템명 '{sysnm}' 약칭 매핑 없음 — 사용자 확인")
            # 같은 프로그램명을 가진 차세대_ SP 전부 (형제·가족 실측) + 헤더 이전 프로시저명
            if prog_nm:
                cur.execute("SELECT p.name, CONVERT(varchar(10),p.create_date,23), CONVERT(varchar(10),p.modify_date,23), "
                            "SUBSTRING(m.definition, 1, 4000) FROM sys.procedures p JOIN sys.sql_modules m ON m.object_id=p.object_id "
                            "WHERE p.name LIKE N'차세대[_]%' AND p.name LIKE %s ORDER BY p.name",
                            (f"%{prog_nm.replace('_', '[_]').replace('%', '[%]')}%",))
                for n, c, md, head in cur.fetchall():
                    facts["family_sps"].append({"name": n, "create_date": c, "modify_date": md, "asis_prev": header_prev(head)})
        else:
            facts["warnings"].append(f"taa005m 에 {asis_base}/{tobe_base} 행 없음 — 미등록·확인 필요 (추정 금지)")
        # 엑셀 정답지 SP 실재 + 헤더
        if sp["names"]:
            cur.execute("SELECT p.name, CONVERT(varchar(10),p.create_date,23), SUBSTRING(m.definition,1,4000) FROM sys.procedures p "
                        f"JOIN sys.sql_modules m ON m.object_id=p.object_id WHERE p.name IN ({','.join('%s' for _ in sp['names'])})",
                        tuple(sp["names"]))
            found = {r[0]: (r[1], header_prev(r[2])) for r in cur.fetchall()}
            facts["pl_sp_exists"] = [{"name": n, "exists": n in found, "create_date": found.get(n, (None,))[0],
                                      "asis_prev": found.get(n, (None, None))[1]} for n in sp["names"]]
        # 등가 SP (GC-053): 엑셀 ASIS SP 를 이미 이관한 차세대_ SP (헤더 이전 프로시저명)
        for asis_sp in sp["asis_names"]:
            core = re.sub(r"\(.*?\)", "", asis_sp).strip()
            if not core:
                continue
            like = "%" + core.replace("_", "[_]").replace("%", "[%]") + "%"
            cur.execute("SELECT p.name, CONVERT(varchar(10),p.create_date,23) FROM sys.procedures p JOIN sys.sql_modules m ON m.object_id=p.object_id "
                        "WHERE p.name LIKE N'차세대[_]%' AND CHARINDEX(N'이전 프로시저명', m.definition) > 0 "
                        "AND SUBSTRING(m.definition, CHARINDEX(N'이전 프로시저명', m.definition), 400) LIKE %s", (like,))
            for n, c in cur.fetchall():
                facts["equiv"].append({"asis_sp": asis_sp, "tobe_sp": n, "create_date": c})
        con.close()
        facts["db_ok"] = True
    except ImportError:
        facts["db_ok"] = False; facts["warnings"].append("pymssql 미설치 — DB 메타 미조회")
    except Exception as e:  # noqa: BLE001
        facts["db_ok"] = False; facts["warnings"].append(f"DB 조회 실패: {e}")

    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(facts, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.json:
        print(json.dumps(facts, ensure_ascii=False))
    else:
        plr = facts["program_list"]
        print(f"[facts] {tobe_id} ← {asis_id}  담당 {facts['owner'] or '-'}  엑셀 {plr['excel_modified'] or '-'} (동기화 {plr['synced_at'] or '-'})")
        print(f"  프로그램 목록 TOBE SP {len(plr['tobe_sp'])}건 / ASIS SP {len(plr['asis_sp'])}건 / 명명 접두 {facts['naming']['prefix'] if facts['naming'] else '-'}")
        print(f"  가족 SP {len(facts['family_sps'])}건 / 등가 {len(facts['equiv'])}건 / 정답지 실재 {sum(1 for x in facts['pl_sp_exists'] if x['exists'])}/{len(facts['pl_sp_exists'])}")
        for w in facts["warnings"]:
            print(f"  ⚠ {w}")
    ex = facts["pl_sp_exists"]
    print(f"FACTS_RESULT: pl={facts['program_list']['src']} taa005m={len(facts['taa005m'])} family={len(facts['family_sps'])} "
          f"equiv={len(facts['equiv'])} pl_sp_exists={sum(1 for x in ex if x['exists'])}/{len(ex)}" + (f" OUT={a.out}" if a.out else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
