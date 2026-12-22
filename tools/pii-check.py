#!/usr/bin/env python3
"""tools/pii-check.py — 화면의 엑셀·출력 SP가 개인정보 컬럼을 내보내는지 판정 (GC-047, Step 6 프로그램 등록용)

사용법: python tools/pii-check.py <TOBE_ID> <TOBE_ROOT>
출력 마지막 줄: PII_RESULT excel=Y|N print=Y|N strong=<열> weak=<열> sps=<n>

- 대상 SP: {TOBE_ID}*Repository 가 호출하는 SP 중 _엑셀 / _출력 + 프로그램명 가족의 _출력 SP(리포트 엔진이 직접 호출)
- strong(무조건 Y): 주민·외국인등록번호, 계좌번호, 여권번호, 카드번호
- weak(사람 대상이면 Y — 오케스트레이터가 판단): 휴대폰·전화, 주소, 이메일, 생년월일
  ※ 기업·기관 연락처(대표전화·사업장 주소)는 weak 만 나오므로 화면 대상이 사람인지 보고 결정한다.
taa005m.gaein_excel_yn / gaein_print_yn 은 수령팀이 '리포트목록·프로그램등록에서 개인정보 체크'를 반복 지적한 항목
(SOD013·SOB005). 2026-10-29 실측: 개인정보 엑셀을 내보내는 마이그레이션 화면 10곳 중 7곳이 N 으로 등록돼 있었다
(Step 6 등록 JSON 이 GaeinExcelYn/GaeinPrintYn 을 false 로 고정하던 탓).
"""
import importlib.util
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

STRONG = re.compile(r"\bas\s+\[?((?:jumin|resident|foreign_reg|oegugin_deunglog)\w*|\w*gyejwa\w*|\w*account_no\w*|\w*yeogwon\w*|\w*passport\w*|\w*card_no\w*)\]?", re.I)
WEAK = re.compile(r"\bas\s+\[?(\w*(?:hp_no|handphone|hyudae\w*|mobile_no|tel_no|phone)\w*|\w*(?:juso|addr)\w*|\w*e?mail\w*|\w*(?:saengnyeon|birth)\w*)\]?", re.I)


def _load_spc():
    spec = importlib.util.spec_from_file_location("spc", Path(__file__).resolve().parent / "sp-checker.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def classify(defn: str) -> tuple[set, set]:
    body = re.sub(r"--[^\r\n]*", "", re.sub(r"/\*.*?\*/", "", defn or "", flags=re.S))
    strong = {m.group(1).lower() for m in STRONG.finditer(body)}
    weak = {m.group(1).lower() for m in WEAK.finditer(body)} - strong
    # 금액·세액 등 숫자 컬럼 오탐 제거 (jumin_tax_amt 등)
    strong = {c for c in strong if not re.search(r"(amt|tax|cnt|yn|gb|cd)$", c)}
    return strong, weak


def main():
    if len(sys.argv) < 3:
        print("사용법: python tools/pii-check.py <TOBE_ID> <TOBE_ROOT>")
        sys.exit(1)
    tobe_id, tobe_root = sys.argv[1], sys.argv[2]
    spc = _load_spc()
    names = [n for n in spc.extract_sp_names_from_repo(tobe_id, tobe_root) if re.search(r"_(엑셀|출력)(_\d+)?$", n)]
    try:
        _, nms = spc.fetch_style_context(tobe_id)
        conn = spc.pymssql.connect(**spc.DB_CONFIG); cur = conn.cursor()
        for nm in nms:  # 리포트 엔진이 직접 부르는 _출력 SP (Repository 에 없음)
            cur.execute("SELECT name FROM sys.procedures WHERE name LIKE %s", (f"차세대[_]%[_]{nm}[_]출력%",))
            names += [r[0] for r in cur.fetchall() if r[0] not in names]
        conn.close()
    except Exception as e:
        print(f"PII_RESULT excel=? print=? strong=- weak=- sps=0 error={type(e).__name__}")
        sys.exit(0)
    rows = spc.fetch_sps_by_names(names) if names else []
    res = {"excel": [set(), set()], "print": [set(), set()]}
    for r in rows:
        kind = "excel" if "_엑셀" in r["sp_name"] else "print"
        s, w = classify(r.get("def") or "")
        res[kind][0] |= s; res[kind][1] |= w
        if s or w:
            print(f"  {r['sp_name']}  strong={sorted(s) or '-'}  weak={sorted(w) or '-'}")
    strong_all = res["excel"][0] | res["print"][0]
    weak_all = res["excel"][1] | res["print"][1]
    yn = lambda k: "Y" if res[k][0] else ("W" if res[k][1] else "N")  # W = weak 만 — 사람 대상이면 Y
    print(f"PII_RESULT excel={yn('excel')} print={yn('print')} strong={','.join(sorted(strong_all)) or '-'} "
          f"weak={','.join(sorted(weak_all)) or '-'} sps={len(rows)}")


if __name__ == "__main__":
    main()
