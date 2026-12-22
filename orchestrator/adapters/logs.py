"""STATUS 타임라인(GC-021 형식), MIGRATE_LOG 자리표시 치환, RESULT.json 작성."""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Callable

Clock = Callable[[], datetime]

# MIGRATE_LOG 템플릿이 쓰는 자리표시만 매칭한다. "(미실시 — ...)" 같은 실제 값은 건드리지 않는다.
_PLACEHOLDER = r"(?:\(Step \d[^)\n]*기록[^)\n]*\)|\(최종 완료 일시 − 시작 일시\))"


class StatusLog:
    def __init__(self, path: Path, clock: Clock = datetime.now) -> None:
        self.path = Path(path)
        self.clock = clock

    def init(self, tobe_id: str, asis_id: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        header = (
            f"# {tobe_id} 진행상황 — 실시간 타임라인\n\n"
            "> 확인 방법: 이 파일을 에디터로 열어두거나(자동 새로고침) 터미널에서\n"
            f"> `bash tools/migrate-status.sh {tobe_id}` (1회 출력) / "
            f"`bash tools/migrate-status.sh {tobe_id} -f` (실시간 tail)\n\n"
        )
        with self.path.open("w", encoding="utf-8", newline="") as f:
            f.write(header)
        self.append("■", f"시작 — ASIS {asis_id} → {tobe_id} (LangGraph)")

    def append(self, mark: str, text: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="") as f:
            f.write(f"- [{self.clock():%H:%M}] {mark} {text}\n")


def replace_placeholder(text: str, label: str, value: str) -> tuple[str, bool]:
    pat = re.compile(rf"^(- {re.escape(label)}: ){_PLACEHOLDER}[ \t]*(?=\r?$)", re.M)
    new, n = pat.subn(lambda m: m.group(1) + value, text)
    return new, n > 0


def fill_placeholders(path: Path, values: dict[str, str]) -> list[str]:
    with open(path, encoding="utf-8", newline="") as f:
        text = f.read()
    changed: list[str] = []
    for label, value in values.items():
        text, ok = replace_placeholder(text, label, value)
        if ok:
            changed.append(label)
    if changed:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    return changed


def write_result(path: Path, payload: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, ensure_ascii=False, indent=2, default=str)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
