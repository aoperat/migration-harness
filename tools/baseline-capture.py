"""생성 원본 스냅샷 — 작업자에게 넘기기 전 산출물을 state/baselines/{TOBE_ID}/ 에 고정한다.

사용:
  python tools/baseline-capture.py VFE003 VFE004 --with-subpages       # 생성 직후 (migrate-asis 마감, 익스포트 직전)
  python tools/baseline-capture.py --from-zip exports/VFE003_export_20261103_0812.zip   # 과거분 — 익스포트 ZIP
  python tools/baseline-capture.py --from-first-commit VGD001 --with-subpages            # 과거분 — 작업자 첫 커밋(하한값)
옵션:
  --force   이미 있는 스냅샷을 덮어쓴다 (기본: 건너뜀 — 작업자 수정 후 재캡처로 원본이 오염되는 것을 막는다)
  --no-db   SP·테이블 캡처 생략 (코드만)

저장 구조:
  state/baselines/{PAGE}/manifest.json
  state/baselines/{PAGE}/files/{TOBE 상대경로}
  state/baselines/{PAGE}/sp/{SP이름}.sql
  state/baselines/{PAGE}/tables/{테이블}.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import worker_diff_common as W  # noqa: E402


def save_page(page: str, files: dict[str, str], source: str, source_ref: str, force: bool,
              with_db: bool, con) -> str:
    """files: {상대경로: 내용}. 반환: 결과 한 줄"""
    root = W.BASE_ROOT / page
    old = W.load_manifest(page)
    if old and not force:
        return f"⏭ {page}: 스냅샷 있음 ({old['source']} {old['captured_at']}) — 덮어쓰려면 --force"
    if root.exists():
        shutil.rmtree(root)
    (root / "files").mkdir(parents=True)

    for rel, text in files.items():
        dst = root / "files" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8", newline="")

    sps: dict[str, dict] = {}
    tables: dict[str, dict] = {}
    db_status = "skipped"
    if with_db:
        names = W.sp_refs_in_code([t for r, t in files.items() if r.endswith(".cs")])
        if names and W.mssql():
            sps = W.sp_definitions(names)
            cands: set[str] = set()
            for v in sps.values():
                cands |= W.table_candidates(v["body"])
            tables = W.table_schemas(cands)
            db_status = "ok"
            (root / "sp").mkdir()
            for n, v in sps.items():
                (root / "sp" / f"{n}.sql").write_text(v["body"], encoding="utf-8", newline="")
            if tables:
                (root / "tables").mkdir()
                for n, v in tables.items():
                    (root / "tables" / f"{n}.json").write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
            missing = sorted(set(names) - set(sps))
        else:
            db_status = "no-sp" if not names else "db-unreachable"
            missing = []
    else:
        missing = []

    manifest = {
        "tobe_id": page, "source": source, "source_ref": source_ref, "captured_at": W.now(),
        "files": {r: W.sha1(t) for r, t in files.items()},
        "sps": {n: {"created": v["created"], "modified": v["modified"], "sha1": W.sha1(v["body"])} for n, v in sps.items()},
        "sps_missing_in_db": missing,
        "tables": {n: {"modified": v["modified"], "columns": len(v["columns"])} for n, v in tables.items()},
        "db_status": db_status,
    }
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    if source == "first-commit":
        # TOBE git 이력에서 언제든 다시 뽑을 수 있으므로 이 저장소에는 커밋하지 않는다 (페이지 폴더만 무시)
        (root / ".gitignore").write_text("# first-commit 원본 — tools/baseline-capture.py --from-first-commit 로 재생성\n*\n", encoding="utf-8")

    con.execute("delete from gen_baselines where tobe_id = ?", (page,))
    rows = [(page, "file", r, source, source_ref, s, manifest["captured_at"]) for r, s in manifest["files"].items()]
    rows += [(page, "sp", n, source, v["modified"], v["sha1"], manifest["captured_at"]) for n, v in manifest["sps"].items()]
    rows += [(page, "table", n, source, v["modified"], None, manifest["captured_at"]) for n, v in manifest["tables"].items()]
    con.executemany("insert into gen_baselines values (?,?,?,?,?,?,?)", rows)
    con.commit()
    extra = f", SP {len(sps)}·테이블 {len(tables)}" if db_status == "ok" else f", DB {db_status}"
    return f"✅ {page}: {source} — 파일 {len(files)}{extra}"


def from_tree(ids, with_sub, force, with_db, con):
    root = W.tobe_root()
    found = W.find_tobe_files(root, ids, with_sub)
    for i in ids:
        if not any(p == i or p.startswith(i + "_") for p in found):
            print(f"❌ {i}: TOBE 작업 트리에 파일 없음 (이미 지우고 최신을 받았다면 --from-zip / --from-first-commit)")
    for page, rels in sorted(found.items()):
        files = {r: (root / r).read_text(encoding="utf-8", errors="replace") for r in rels}
        print(save_page(page, files, "generated", str(root), force, with_db, con))


def zip_stamp(path: str) -> str:
    m = re.search(r"_export_(\d{8}_\d{4})", os.path.basename(path))
    return m.group(1) if m else "00000000_0000"


def from_zip(zips, force, con):
    # 같은 페이지 ZIP 이 여러 개면 가장 늦게 만든 것(=작업자에게 최종 전달된 것)을 원본으로 쓴다.
    # 이미 있는 zip 원본보다 새 ZIP 이면 교체하고, generated 원본은 --force 없이는 건드리지 않는다.
    done: set[str] = set()
    for z in sorted(zips, key=zip_stamp, reverse=True):
        groups: dict[str, dict[str, str]] = {}
        with zipfile.ZipFile(z) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                rel = info.filename.replace("\\", "/").lstrip("/")
                if os.path.splitext(rel)[1] not in W.CODE_EXT:
                    continue
                groups.setdefault(W.page_of(os.path.basename(rel)), {})[rel] = zf.read(info).decode("utf-8-sig", "replace")
        if not groups:
            print(f"❌ {z}: 코드 파일 없음")
        for page, files in sorted(groups.items()):
            if page in done:
                print(f"⏭ {page}: 더 최신 ZIP 으로 이미 저장 ({os.path.basename(z)} 무시)")
                continue
            old = W.load_manifest(page)
            replace = force or (old is not None and old["source"] == "zip" and zip_stamp(old["source_ref"]) < zip_stamp(z))
            print(save_page(page, files, "zip", str(Path(z).resolve()), replace, False, con))
            done.add(page)


def from_first_commit(ids, with_sub, force, con):
    root = W.tobe_root()
    ref = W.upstream(root)
    allpaths = W.git(root, "ls-tree", "-r", "--name-only", ref).splitlines()
    pats = [W.id_pattern(i, with_sub) for i in ids]
    groups: dict[str, dict[str, str]] = {}
    refs: dict[str, set] = {}
    for p in allpaths:
        fn = os.path.basename(p)
        if os.path.splitext(fn)[1] not in W.CODE_EXT or not any(pt.match(fn.split(".")[0]) for pt in pats):
            continue
        sha = W.first_add_commit(root, ref, p)
        if not sha:
            continue
        text = W.show(root, sha, p)
        if text is None:
            continue
        page = W.page_of(fn)
        groups.setdefault(page, {})[p] = text
        refs.setdefault(page, set()).add(sha[:9])
    for i in ids:
        if not any(p == i or p.startswith(i + "_") for p in groups):
            print(f"❌ {i}: {ref} 에 파일 없음 (작업자가 아직 push 하지 않음)")
    for page, files in sorted(groups.items()):
        print(save_page(page, files, "first-commit", f"{ref} " + ",".join(sorted(refs[page])), force, False, con))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--with-subpages", action="store_true")
    ap.add_argument("--from-zip", nargs="+", metavar="ZIP")
    ap.add_argument("--from-first-commit", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-db", action="store_true")
    a = ap.parse_args()
    a.ids = [i.strip() for i in a.ids if i.strip()]  # Windows sqlite3 출력의 CR 등 제거
    con = W.sqlite()
    if a.from_zip:
        from_zip(a.from_zip, a.force, con)
    elif not a.ids:
        ap.error("TOBE_ID 를 하나 이상 주세요")
    elif a.from_first_commit:
        from_first_commit(a.ids, a.with_subpages, a.force, con)
    else:
        from_tree(a.ids, a.with_subpages, a.force, not a.no_db, con)


if __name__ == "__main__":
    main()
