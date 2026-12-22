"""가짜 예제 화면 1개를 메인 그래프 처음부터 끝까지 돌려 보는 데모.

실행 (저장소 루트에서):
    python examples/demo/run_demo.py            # 정상 경로
    python examples/demo/run_demo.py --repair   # SP 규칙 위반 1건 → 자동 수정 → 재검사 통과

실제 운영에서는 Claude 에이전트·MSSQL·빌드 도구가 붙는 자리에, 여기서는 정해 둔 답을 돌려주는
대역(FakeRunner·가짜 DB·가짜 도구)을 끼운다. 그래프 배선·게이트·수정 루프·체크포인트·로그·추적 DB 는
운영과 같은 코드가 그대로 돈다. ASIS 화면 분석(asis_model)은 examples/demo/asis 의 파일을 실제로 읽는다.
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
import tempfile
from dataclasses import asdict, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import os  # noqa: E402

os.chdir(ROOT)   # 테스트 대역이 저장소 루트 기준 상대 경로를 쓴다

from pytest import MonkeyPatch  # noqa: E402

from orchestrator.args import parse_args  # noqa: E402
from orchestrator.driver import drive  # noqa: E402
from orchestrator.graphs.main import Deps, build_main_graph, status_log  # noqa: E402
from orchestrator.nodes.asis_model import extract  # noqa: E402
from orchestrator.runner import FakeRunner  # noqa: E402
from orchestrator.runs import open_store, record_run  # noqa: E402
from orchestrator.tests import test_core_graph as T  # noqa: E402
from orchestrator.tests.test_driver import CLOCK  # noqa: E402
from orchestrator.tests.test_phase1 import P1  # noqa: E402

DEMO = Path(__file__).resolve().parent
ASIS_ID, TOBE_ID = "LNB01S", "LNB001"
ASIS_SP = "샘플_도서관리_대출관리_대출내역_개인별조회"
TOBE_SP = "차세대_샘플_도서관리_대출내역_조회"


class DemoRunner(FakeRunner):
    """에이전트 대역 — 노드가 불릴 때마다 한 줄 찍고, 정해 둔 산출물을 작업 폴더에 복사한다."""

    def __init__(self, script, out: Path):
        super().__init__(script)
        self.out = out
        self.drops = {"phase2c": [f"{TOBE_SP}.sql"], "phase2a": [f"{TOBE_ID}Controller.cs"], "phase2b": [f"{TOBE_ID}.tsx"]}

    def run(self, spec):
        res = super().run(spec)
        made = []
        for name in self.drops.get(spec.name, []):
            self.out.mkdir(parents=True, exist_ok=True)
            shutil.copy(DEMO / "canned" / name, self.out / name)
            made.append(name)
        print(f"  [에이전트] {spec.name:<14} model={spec.model or '-':<7}" + (f" → {', '.join(made)}" if made else ""))
        return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repair", action="store_true", help="SP 규칙 위반 1건을 넣어 자동 수정 루프를 보여 준다")
    ap.add_argument("--keep", metavar="DIR", help="작업 폴더를 지우지 않고 이 경로에 남긴다")
    opt = ap.parse_args()
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")

    work = Path(opt.keep).resolve() if opt.keep else Path(tempfile.mkdtemp(prefix="harness-demo-"))
    work.mkdir(parents=True, exist_ok=True)
    mp = MonkeyPatch()
    try:
        # 도구·DB 대역: 테스트와 같은 것을 쓰되 SP 이름만 데모용으로 바꾼다
        mp.setattr(T, "SP", TOBE_SP)
        facts = copy.deepcopy(T.FX_RAW)
        facts.update(tobe_id=TOBE_ID, asis_id=ASIS_ID)
        facts["program_list"].update(tobe_sp=[TOBE_SP], asis_sp=[ASIS_SP])
        tools = T.Tools(facts=facts, sp_ch=(1, 0) if opt.repair else (0,))
        cfg, _ = T.prepare(work, mp, tools=tools, tobe=TOBE_ID)

        # 가짜 ASIS 화면을 레거시 소스 루트에 놓는다 → asis_model 노드가 실제로 읽어 체크리스트를 만든다
        src = DEMO / "asis" / "SAMPLE" / "LOAN" / "B"
        dst = Path(cfg.paths.asis_2015_root) / "SAMPLE" / "LOAN" / "B"
        shutil.copytree(src, dst, dirs_exist_ok=True)
        checklist = extract(dst / f"{ASIS_ID}.aspx")["checklist"]
        words = " ".join(k.split("|")[0] for c in checklist for k in c["keywords"])
        spec = Path(cfg.paths.specs_root) / f"{TOBE_ID}_SPEC.md"
        spec.write_text(T.SPEC_TEXT.replace("차세대_X_조회", TOBE_SP) + "## ASIS 체크리스트 대응\n" + words + "\n", encoding="utf-8")

        script = T.base_script({**P1, "menuName": "도서 대출 내역 조회", "spNames": [TOBE_SP],
                                "asisFile": f"{ASIS_ID}.aspx", "tsxPath": f"{TOBE_ID}.tsx", "asisSpNames": [ASIS_SP]})
        if opt.repair:
            script["phase2c_fix"] = ["ok"]
        runner = DemoRunner(script, work / "generated")
        deps = Deps(config=cfg, runner=runner, mssql=T.Db(), clock=CLOCK)
        conn, saver = open_store(work / "orchestrator.db")
        app = build_main_graph(deps).compile(checkpointer=saver)
        args = parse_args(f"-AS-IS: /SAMPLE/LOAN/B/{ASIS_ID} -TO-BE: /SMPL/LOAN/B/{TOBE_ID}")
        thread = f"{TOBE_ID}:demo"
        record_run(conn, thread, TOBE_ID, "running", CLOCK())
        status_log(deps, TOBE_ID).init(TOBE_ID, args.asis_id)

        print(f"■ 데모 시작 — ASIS {ASIS_ID} → TOBE {TOBE_ID}" + (" (자동 수정 시나리오)" if opt.repair else ""))
        print(f"  ASIS 체크리스트 {len(checklist)}건: " + ", ".join(c["id"] for c in checklist))
        code = drive(app, {"args": asdict(args)}, thread, conn, deps, TOBE_ID)
        conn.close()

        logs = Path(cfg.paths.logs_root)
        result = json.loads((logs / f"{TOBE_ID}_RESULT.json").read_text(encoding="utf-8"))
        print("\n■ 진행 기록 (STATUS)")
        print((logs / f"{TOBE_ID}_STATUS.md").read_text(encoding="utf-8").rstrip())
        print("\n■ 상태 표 (STATUSTABLE)")
        print((logs / f"{TOBE_ID}_STATUSTABLE.md").read_text(encoding="utf-8").rstrip())
        print("\n■ 도구 호출:", ", ".join(f"{n}×{tools.count(n)}" for n in dict.fromkeys(tools.calls)))
        print(f"■ 결과: status={result['status']} exit={code} 경로={result.get('exec_path')} 경고 {len(result.get('warnings', []))}건")
        print("■ 만든 파일:", ", ".join(sorted(p.name for p in (work / 'generated').glob('*'))))
        if opt.keep:
            print(f"■ 작업 폴더: {work}")
        runner.assert_drained()
        return 0 if result["status"] == "ok" else 1
    finally:
        mp.undo()
        if not opt.keep:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
