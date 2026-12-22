"""프로그램 목록 조회 (공개판 최소 구현).

원래는 사내 문서 저장소의 엑셀 프로그램 목록을 내려받아 색인하던 도구였다. 공개 저장소에서는 그 연동을 빼고,
로컬 색인 파일 `state/program-lists/index.json` 만 읽는 최소 구현을 둔다. 색인이 없으면 "no-index" 로 답하고
호출하는 쪽(facts-pack · sp-checker · 오케스트레이터)은 정답지 없이 진행한다.

색인 형식:
    {"synced_at": "2026-01-01T09:00", "excel_modified": "2026-01-01",
     "rows": [{"tobe_id": "LNB001", "asis_id": "LNB01S", "owner": "홍길동",
               "tobe_sp": "차세대_샘플_도서관리_대출내역_조회", "asis_sp": "샘플_도서관리_대출관리_대출내역_개인별조회"}]}

사용:
    python tools/program-list/pl.py owner <TOBE_ID> [--plain]
    python tools/program-list/pl.py sp <TOBE_ID> --json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

INDEX = Path(__file__).resolve().parents[2] / "state" / "program-lists" / "index.json"
_SPLIT = re.compile(r"\n|\||;|,(?![^()]*\))")   # 괄호 안 쉼표는 구분자가 아니다


def load_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _names(value) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [s.strip() for s in _SPLIT.split(str(value or "")) if s.strip()]


def _rows_for(tobe_id: str, rows: list[dict]) -> tuple[list[dict], str]:
    """(행 목록, 출처) — 정확히 일치하는 행이 없으면 부모 화면(_NN 접미 제거) 행을 쓴다."""
    tid = tobe_id.strip().upper()
    mine = [r for r in rows if (r.get("tobe_id") or "").strip().upper() == tid]
    if mine:
        return mine, "exact"
    parent = re.sub(r"_\d+$", "", tid)
    if parent != tid:
        mine = [r for r in rows if (r.get("tobe_id") or "").strip().upper() == parent]
        if mine:
            return mine, "parent"
    return [], "none"


def find_owner(tobe_id: str, rows: list[dict] | None = None) -> tuple[str, str]:
    """(담당자, 출처). 출처: exact / parent / none / ambiguous:… / no-index."""
    if rows is None:
        if not INDEX.exists():
            return "", "no-index"
        rows = (load_json(INDEX, {}) or {}).get("rows", [])
    mine, src = _rows_for(tobe_id, rows)
    owners = sorted({(r.get("owner") or "").strip() for r in mine} - {""})
    if len(owners) > 1:
        return "", "ambiguous:" + "/".join(owners)
    return (owners[0], src) if owners else ("", "none")


def find_sp_names(tobe_id: str) -> dict:
    out = {"src": "no-index", "excel_modified": "", "synced_at": "", "names": [], "asis_names": []}
    if not INDEX.exists():
        return out
    data = load_json(INDEX, {}) or {}
    mine, src = _rows_for(tobe_id, data.get("rows", []))
    out.update(src=src, excel_modified=data.get("excel_modified", ""), synced_at=data.get("synced_at", ""))
    for r in mine:
        out["names"] += [n for n in _names(r.get("tobe_sp")) if n not in out["names"]]
        out["asis_names"] += [n for n in _names(r.get("asis_sp")) if n not in out["asis_names"]]
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("owner"); o.add_argument("tobe_id"); o.add_argument("--plain", action="store_true")
    s = sub.add_parser("sp"); s.add_argument("tobe_id"); s.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.cmd == "owner":
        owner, src = find_owner(a.tobe_id)
        if src == "no-index":
            print("PL_OWNER_WARN 인덱스 없음", file=sys.stderr)
            return 3
        print(owner if a.plain else f"{owner}\t{src}")
        return 0
    r = find_sp_names(a.tobe_id)
    print(json.dumps(r, ensure_ascii=False) if a.json else "\n".join(r["names"]))
    return 3 if r["src"] == "no-index" else 0


if __name__ == "__main__":
    raise SystemExit(main())
