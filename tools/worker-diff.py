"""생성 원본(state/baselines) ↔ 작업자 최종본 대조 → migration.db worker_changes + 보고서.

사용:
  python tools/worker-diff.py VFE003 VFE004      # 지정 페이지 (서브페이지는 각자 ID 로 — 접두 일치 자동 포함)
  python tools/worker-diff.py --all              # 스냅샷이 있는 전 페이지
옵션:
  --ref origin/dev   비교할 TOBE 커밋 (기본: 현재 브랜치 upstream). 로컬 작업 트리는 보지 않는다.
  --no-db            SP·테이블 대조 생략

대조 대상
  file  : 원본 ↔ {ref} 의 같은 경로 (없으면 같은 파일명을 찾아 moved, 그래도 없으면 not-pushed)
          .ts/.tsx 는 익스포트가 지우는 헤더 상세부를 양쪽에서 똑같이 지운 뒤 비교 (익스포트 흔적 제외)
          pre_added/pre_removed = 원본 → 작업자 첫 커밋 (커밋 전에 손으로 고친 양)
  sp    : 원본 SP 본문 ↔ DB 현재 본문 (+ 머리 주석 수정이력·수정자)
  table : 원본 컬럼 구조 ↔ DB 현재 구조 / 현재 SP 가 새로 참조하는 테이블(added-ref)
출력
  state/worker-diffs/{PAGE}/REPORT.md, *.diff (gitignore — 언제든 재생성)
  state/worker-diffs/SUMMARY.md
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import worker_diff_common as W  # noqa: E402


def count(a: str, b: str) -> tuple[int, int, list[str]]:
    al, bl = a.splitlines(), b.splitlines()
    add = rem = 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, al, bl, autojunk=False).get_opcodes():
        if op in ("replace", "delete"):
            rem += i2 - i1
        if op in ("replace", "insert"):
            add += j2 - j1
    return add, rem, list(difflib.unified_diff(al, bl, "원본", "최종", lineterm="", n=3))


def squash(t: str) -> str:
    return re.sub(r"\s+", "", t)


def kind_of(a: str, b: str) -> str:
    if a == b:
        return "unchanged"
    return "whitespace" if squash(a) == squash(b) else "modified"


def diff_files(page, man, root, ref, outdir, alltree, rows, lines):
    for rel in man["files"]:
        base_text = W.comparable((W.BASE_ROOT / page / "files" / rel).read_text(encoding="utf-8", errors="replace"), rel)
        cur_path, kind, detail = rel, None, ""
        cur = W.show(root, ref, rel)
        if cur is None:
            hits = [p for p in alltree if p.endswith("/" + os.path.basename(rel))]
            if hits:
                cur_path, detail = hits[0], f"→ {hits[0]}"
                cur = W.show(root, ref, cur_path)
            else:
                kind = "not-pushed"
        commits = W.commits_for(root, ref, cur_path) if cur is not None else []
        authors = sorted({c.split("|")[1] for c in commits})
        add = rem = pre_add = pre_rem = None
        diff_path = None
        if cur is not None:
            cur_text = W.comparable(cur, cur_path)
            kind = kind_of(base_text, cur_text)
            if detail and kind == "unchanged":
                kind = "moved"
            add, rem, ud = count(base_text, cur_text)
            first = W.first_add_commit(root, ref, cur_path)
            if first and man["source"] != "first-commit":
                ft = W.show(root, first, cur_path)
                if ft is not None:
                    pre_add, pre_rem, _ = count(base_text, W.comparable(ft, cur_path))
            if kind in ("modified", "whitespace"):
                p = outdir / "files" / (os.path.basename(rel) + ".diff")
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("\n".join(ud) + "\n", encoding="utf-8")
                diff_path = str(p.relative_to(W.REPO)).replace("\\", "/")
        sha = W.git(root, "rev-parse", "--short", ref).strip()
        rows.append((page, "file", rel, kind, add, rem, pre_add, pre_rem, detail, man["source"], sha,
                     json.dumps(authors, ensure_ascii=False), json.dumps(commits, ensure_ascii=False), diff_path))
        pre = f"{pre_add}/{pre_rem}" if pre_add is not None else "-"
        lines.append(f"| 파일 | `{os.path.basename(rel)}` | {kind} | +{add or 0}/-{rem or 0} | {pre} | "
                     f"{', '.join(authors) or '-'} | {detail or (f'[diff]({os.path.relpath(W.REPO / diff_path, outdir).replace(chr(92), '/')})' if diff_path else '')} |")


def diff_sps(page, man, outdir, rows, lines):
    names = list(man.get("sps", {}))
    cur = W.sp_definitions(names)
    cur_tables: set[str] = set()
    for n in names:
        base = W.norm((W.BASE_ROOT / page / "sp" / f"{n}.sql").read_text(encoding="utf-8"))
        if n not in cur:
            rows.append((page, "sp", n, "deleted", None, None, None, None, "DB 에 없음", man["source"], None, "[]", "[]", None))
            lines.append(f"| SP | `{n}` | deleted | - | - | - | DB 에 없음 |")
            continue
        body = W.norm(cur[n]["body"])
        cur_tables |= W.table_candidates(body)
        kind = kind_of(base, body)
        add, rem, ud = count(base, body)
        hist_new = [h for h in W.header_history(body) if h not in W.header_history(base)]
        who = W.header_modifier(body)
        diff_path = None
        if kind in ("modified", "whitespace"):
            p = outdir / "sp" / f"{n}.diff"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("\n".join(ud) + "\n", encoding="utf-8")
            diff_path = str(p.relative_to(W.REPO)).replace("\\", "/")
        detail = " / ".join(hist_new)[:500]
        rows.append((page, "sp", n, kind, add, rem, None, None, detail, man["source"], cur[n]["modified"],
                     json.dumps([who] if who else [], ensure_ascii=False), "[]", diff_path))
        link = f"[diff]({os.path.relpath(W.REPO / diff_path, outdir).replace(chr(92), '/')})" if diff_path else ""
        lines.append(f"| SP | `{n}` | {kind} | +{add}/-{rem} | - | {who or '-'} | {link} {detail[:120]} |")
    return cur_tables


def diff_tables(page, man, cur_tables, rows, lines):
    base_names = set(man.get("tables", {}))
    cur = W.table_schemas(base_names | cur_tables)
    for n in sorted(base_names):
        b = json.loads((W.BASE_ROOT / page / "tables" / f"{n}.json").read_text(encoding="utf-8"))
        if n not in cur:
            rows.append((page, "table", n, "deleted", None, None, None, None, "DB 에 없음", man["source"], None, "[]", "[]", None))
            lines.append(f"| 테이블 | `{n}` | deleted | - | - | - | DB 에 없음 |")
            continue
        bc = {c["name"].lower(): c for c in b["columns"]}
        cc = {c["name"].lower(): c for c in cur[n]["columns"]}
        sig = lambda c: (c["type"], c["max_length"], c["precision"], c["scale"], c["nullable"])  # noqa: E731
        added = sorted(set(cc) - set(bc))
        removed = sorted(set(bc) - set(cc))
        changed = sorted(k for k in set(bc) & set(cc) if sig(bc[k]) != sig(cc[k]))
        parts = ([f"추가 {', '.join(added)}"] if added else []) + ([f"삭제 {', '.join(removed)}"] if removed else []) + \
                [f"변경 {k}: {bc[k]['type']}({bc[k]['max_length']})→{cc[k]['type']}({cc[k]['max_length']})" for k in changed]
        kind = "modified" if parts else "unchanged"
        rows.append((page, "table", n, kind, len(added), len(removed), None, None, " / ".join(parts), man["source"],
                     cur[n]["modified"], "[]", "[]", None))
        if parts:
            lines.append(f"| 테이블 | `{n}` | modified | +{len(added)}/-{len(removed)} | - | - | {' / '.join(parts)[:200]} |")
    for n in sorted(set(cur) - base_names):
        rows.append((page, "table", n, "added-ref", None, None, None, None, "현재 SP 가 새로 참조", man["source"],
                     cur[n]["modified"], "[]", "[]", None))
        lines.append(f"| 테이블 | `{n}` | added-ref | - | - | - | 현재 SP 가 새로 참조 (원본엔 없음) |")


def sp_history_only(page, root, ref, man, rows, lines):
    """SP 원본이 없는 페이지(zip·first-commit) — 현재 코드가 호출하는 SP 의 머리 주석 수정이력과
    생성 후 수정 여부만 기록한다 (무엇을 고쳤는지는 알 수 없고, 고쳤다는 사실·수정자·사유만)."""
    texts = []
    for rel in man["files"]:
        if rel.endswith(".cs"):
            t = W.show(root, ref, rel)
            if t is None:
                hit = next((p for p in W.git(root, "ls-tree", "-r", "--name-only", ref).splitlines()
                            if p.endswith("/" + os.path.basename(rel))), None)
                t = W.show(root, ref, hit) if hit else None
            if t:
                texts.append(t)
    defs = W.sp_definitions(W.sp_refs_in_code(texts))
    for n, v in sorted(defs.items()):
        hist = W.header_history(v["body"])
        who = W.header_modifier(v["body"])
        real = [h for h in hist if not re.search(r"수\s*정\s*(일\s*자|자|이\s*력)\s*:\s*$", h)]
        edited = v["modified"][:10] > v["created"][:10]
        kind = "history-only" if (real or edited) else "unchanged"
        detail = (f"생성 {v['created'][:10]} → 수정 {v['modified'][:10]}" if edited else f"생성 {v['created'][:10]}") + \
                 (" / " + " / ".join(real) if real else "")
        rows.append((page, "sp", n, kind, None, None, None, None, detail[:500], man["source"], v["modified"],
                     json.dumps([who] if who else [], ensure_ascii=False), "[]", None))
        if kind != "unchanged":
            lines.append(f"| SP | `{n}` | 수정흔적 | - | - | {who or '-'} | {detail[:160]} |")
    lines.append(f"| SP·테이블 | - | 원본 없음 | - | - | - | {man['source']} 원본은 코드만 — SP {len(defs)}개는 머리 주석 수정이력·수정 시각만 기록 |")


def run_page(page, root, ref, alltree, with_db, con):
    man = W.load_manifest(page)
    outdir = W.DIFF_ROOT / page
    if outdir.exists():
        shutil.rmtree(outdir)
    outdir.mkdir(parents=True)
    rows: list[tuple] = []
    lines = [f"# {page} — 생성 원본 ↔ 작업자 최종본 대조", "",
             f"- 원본: **{man['source']}** ({man['captured_at']}, {man['source_ref']})"
             + ("  ⚠️ 작업자 첫 커밋을 원본으로 씀 — 커밋 전 손수정은 보이지 않는 하한값" if man["source"] == "first-commit" else "")
             + ("  · TS 헤더 상세부는 익스포트가 지운 상태라 비교에서 제외" if man["source"] == "zip" else ""),
             f"- 비교 대상: TOBE `{ref}` ({W.git(root, 'rev-parse', '--short', ref).strip()}) · DB 현재본 · 대조 {W.now()}", "",
             "| 종류 | 대상 | 결과 | 원본→최종 (+/-) | 커밋 전 손수정 (+/-) | 수정자 | 비고 |", "|---|---|---|---|---|---|---|"]
    diff_files(page, man, root, ref, outdir, alltree, rows, lines)
    if with_db and man.get("sps"):
        if W.mssql():
            cur_tables = diff_sps(page, man, outdir, rows, lines)
            diff_tables(page, man, cur_tables, rows, lines)
        else:
            lines.append("| SP·테이블 | - | 미대조 | - | - | - | MSSQL 접속 불가 (VPN 확인) |")
    elif with_db and W.mssql():
        sp_history_only(page, root, ref, man, rows, lines)
    else:
        lines.append(f"| SP·테이블 | - | 원본 없음 | - | - | - | 스냅샷 시 DB {man.get('db_status')} — {man['source']} 원본은 코드만 |")
    (outdir / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    ts = W.now()
    # 재대조해도 분류(category)는 보존 — diff 양이 바뀌었으면 '재검토 필요' 표시
    keep = {(o, n): (c, note, ad, rm) for o, n, c, note, ad, rm in con.execute(
        "select obj_type, obj_name, category, category_note, added_lines, removed_lines from worker_changes"
        " where tobe_id = ? and category is not null", (page,))}
    con.execute("delete from worker_changes where tobe_id = ?", (page,))
    out = []
    for r in rows:
        cat = note = None
        if (r[1], r[2]) in keep:
            cat, note, ad, rm = keep[(r[1], r[2])]
            if (ad, rm) != (r[4], r[5]) and not (note or "").startswith("[재검토 필요]"):
                note = "[재검토 필요] " + (note or "")
        out.append(r + (cat, note, ts))
    con.executemany("insert into worker_changes (tobe_id,obj_type,obj_name,change_kind,added_lines,removed_lines,pre_added,"
                    "pre_removed,detail,baseline_source,current_ref,authors,commits,diff_path,category,category_note,analyzed_at)"
                    " values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", out)
    con.commit()
    k = {}
    for r in rows:
        k[r[3]] = k.get(r[3], 0) + 1
    return rows, k


def write_summary(con):
    q = con.execute(
        "select tobe_id, baseline_source,"
        " sum(obj_type='file'), sum(obj_type='file' and change_kind='modified'), sum(obj_type='file' and change_kind='not-pushed'),"
        " sum(case when obj_type='file' then coalesce(added_lines,0)+coalesce(removed_lines,0) end),"
        " sum(case when obj_type='file' then coalesce(pre_added,0)+coalesce(pre_removed,0) end),"
        " sum(obj_type='sp'), sum(obj_type='sp' and change_kind='modified'),"
        " sum(obj_type='table' and change_kind in ('modified','added-ref')), max(analyzed_at)"
        " from worker_changes group by tobe_id order by tobe_id").fetchall()
    out = ["# 작업자 수정 대조 요약", "", f"> 생성: {W.now()} · `python tools/worker-diff.py --all` 로 재생성", "",
           "| 페이지 | 원본 | 파일 | 수정 | 미push | 변경 줄 | 커밋 전 손수정 줄 | SP | SP 수정 | 테이블 변경 | 대조 |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in q:
        out.append(f"| [{r[0]}]({r[0]}/REPORT.md) | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5] or 0} | {r[6] or 0} | {r[7]} | {r[8]} | {r[9]} | {r[10]} |")
    W.DIFF_ROOT.mkdir(parents=True, exist_ok=True)
    (W.DIFF_ROOT / "SUMMARY.md").write_text("\n".join(out) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--ref")
    ap.add_argument("--no-db", action="store_true")
    ap.add_argument("--import-categories", metavar="JSON",
                    help='분류 결과 반영: [{"tobe_id","obj_name","categories":[..],"nature","note"}]')
    a = ap.parse_args()
    a.ids = [i.strip() for i in a.ids if i.strip()]  # Windows sqlite3 출력의 CR 등 제거
    if a.import_categories:
        con = W.sqlite()
        items = json.loads(Path(a.import_categories).read_text(encoding="utf-8"))
        n = 0
        for it in items:
            cur = con.execute("update worker_changes set category = ?, category_note = ? where tobe_id = ? and obj_name = ?",
                              (json.dumps(it.get("categories", []), ensure_ascii=False),
                               f"[{it.get('nature', '')}] {it.get('note', '')}".strip(), it["tobe_id"], it["obj_name"]))
            n += cur.rowcount
        con.commit()
        print(f"분류 반영 {n}/{len(items)}건")
        return
    have = sorted(p.name for p in W.BASE_ROOT.glob("*") if (p / "manifest.json").exists()) if W.BASE_ROOT.exists() else []
    pages =have if a.all else sorted({p for p in have for i in a.ids if p == i or p.startswith(i + "_")})
    if not pages:
        sys.exit("대조할 스냅샷이 없습니다 — tools/baseline-capture.py 먼저 실행")
    root = W.tobe_root()
    ref = a.ref or W.upstream(root)
    alltree = W.git(root, "ls-tree", "-r", "--name-only", ref).splitlines()
    con = W.sqlite()
    print(f"비교 대상 {ref} · {len(pages)}페이지")
    for page in pages:
        _, k = run_page(page, root, ref, alltree, not a.no_db, con)
        print(f"  {page}: " + ", ".join(f"{x} {n}" for x, n in sorted(k.items())))
    write_summary(con)
    print(f"보고서: {W.DIFF_ROOT / 'SUMMARY.md'}")


if __name__ == "__main__":
    main()
