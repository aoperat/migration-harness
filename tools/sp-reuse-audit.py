#!/usr/bin/env python3
"""tools/sp-reuse-audit.py — GC-026 소급 감사: 마이그레이션이 ALTER 한 재사용 SP 목록 추출

기존 SP를 재사용한 화면에서 갭 스캔/자동수정이 "헤더 정비·set nocount on (로직 변경 없음)" 등으로
ALTER 한 흔적(수정자·수정이력 란)을 sys.sql_modules 에서 찾아 소유자(수령팀) 원복 목록으로 출력한다.

사용법: python tools/sp-reuse-audit.py [--md]
        --md : Markdown 표로 출력 (수령팀 전달용)
"""
import sys
import io
import re

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
else:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

try:
    import pymssql
except ImportError:
    print("pymssql 미설치 (pip install pymssql)")
    sys.exit(1)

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

# sp-checker.py Rule 20 (SP-REUSE-ALTER) 와 동일 마커
MARKERS = [
    re.compile(r"수\s*정\s*자\s*:\s*[^\r\n]*(마이그레이션|갭\s*스캔|자동\s*수정|Claude|verifier|scan-fix)", re.IGNORECASE),
    re.compile(r"수정이력\s*:\s*[^\r\n]*(로직\s*변경\s*없음|헤더\s*주석|블록형식\s*정비|set\s*nocount\s*on\s*추가|표준화\s*\(sp-content-rules|갭\s*스캔|마이그레이션)", re.IGNORECASE),
    re.compile(r"--[ \t]*\d{4}\.\d{2}\.\d{2}/표준보정/[^\r\n]*"),
]

SQL = """
SELECT p.name,
       CONVERT(varchar(19), p.create_date, 120) AS create_date,
       CONVERT(varchar(19), p.modify_date, 120) AS modify_date,
       m.definition
  FROM sys.procedures p
  JOIN sys.sql_modules m ON m.object_id = p.object_id
 WHERE (m.definition LIKE N'%수 정 자 :%' OR m.definition LIKE N'%수정이력 :%')
   AND (m.definition LIKE N'%마이그레이션%' OR m.definition LIKE N'%갭 스캔%' OR m.definition LIKE N'%로직 변경 없음%'
        OR m.definition LIKE N'%블록형식 정비%' OR m.definition LIKE N'%헤더 주석%' OR m.definition LIKE N'%set nocount on 추가%')
 ORDER BY p.modify_date DESC
"""


def main():
    md = "--md" in sys.argv
    conn = pymssql.connect(**DB_CONFIG)
    cur = conn.cursor(as_dict=True)
    cur.execute(SQL)
    rows = cur.fetchall()
    conn.close()

    found = []
    for r in rows:
        defn = r["definition"] or ""
        hits = [m.group(0).strip()[:100] for m in (rx.search(defn) for rx in MARKERS) if m]
        if not hits:
            continue
        # 생성일과 수정일이 같은 날이면 신규 생성 SP 의 자기 기록일 수 있어 구분 표시
        same_day = r["create_date"][:10] == r["modify_date"][:10]
        found.append((r["name"], r["create_date"], r["modify_date"], "신규(당일)" if same_day else "재사용 의심", " / ".join(hits)))

    if md:
        print("| SP | create_date | modify_date | 구분 | 흔적 |")
        print("|---|---|---|---|---|")
        for n, c, m_, k, h in found:
            print(f"| `{n}` | {c} | {m_} | {k} | {h} |")
    else:
        for n, c, m_, k, h in found:
            print(f"[{k}] {n}\n    create {c} / modify {m_}\n    {h}")
    print(f"\n총 {len(found)}건 (재사용 의심 {sum(1 for f in found if f[3] == '재사용 의심')}건) — GC-026 소급 대상, 소유자 원복·확인 요청")


if __name__ == "__main__":
    main()
