"""/migrate-asis 인자 파싱 — migrate-asis.md '인자 파싱' 형식 A/B와 동일 규칙."""
from __future__ import annotations

import re
from dataclasses import dataclass

_SUFFIX = re.compile(r"^(.+?)(_\d{2})$")
# 프로그램 목록 엑셀의 `명령` 칸(/findpage 출력)은 `AS-IS:… TO-BE:…` 로 앞 대시가 없다 — 둘 다 받는다
_FORM_A = re.compile(r"^\s*-?AS-IS:\s*(\S+)\s+-?TO-BE:\s*(\S+)\s*(.*)$", re.S | re.I)
_ID = re.compile(r"^[A-Za-z0-9_]+$")
_TRAILING_NUM = re.compile(r"^(.*?)(\d+)$")


class ArgsError(ValueError):
    pass


@dataclass(frozen=True)
class MigrationArgs:
    form: str          # 'A' | 'B'
    asis_id: str       # 서브페이지 접미사 포함
    asis_base_id: str
    subpage: str       # 'MAIN' | '_NN'
    tobe_id: str
    tobe_path: str     # 'ECFF/CORP/C' — 형식 B에서 '/' 없이 주면 ''
    notes: str         # 없으면 '없음'

    @property
    def is_main(self) -> bool:
        return self.subpage == "MAIN"

    @property
    def subpage_suffix(self) -> str:
        return "" if self.is_main else self.subpage

    @property
    def base_id(self) -> str:
        m = _SUFFIX.match(self.tobe_id)
        return m.group(1) if m else self.tobe_id

    def _segments(self) -> list[str]:
        return [s for s in self.tobe_path.split("/") if s]

    @property
    def reg_system_cd(self) -> str:
        seg = self._segments()
        return seg[0] if seg else ""

    @property
    def reg_subsystem_cd(self) -> str:
        seg = self._segments()
        return seg[1] if len(seg) > 1 else ""

    @property
    def reg_page_folder(self) -> str:
        seg = self._segments()
        return seg[2] if len(seg) > 2 else ""

    @property
    def reg_eobmu_cd(self) -> str:
        m = _TRAILING_NUM.match(self.base_id)
        return m.group(1) if m else self.base_id

    @property
    def reg_sort_seq(self) -> int | None:
        m = _TRAILING_NUM.match(self.base_id)
        return int(m.group(2)) if m else None


def _split_tobe(spec: str) -> tuple[str, str]:
    parts = [p for p in spec.strip("/").split("/") if p]
    if not parts:
        raise ArgsError(f"TOBE 경로 해석 실패: {spec!r}")
    return parts[-1], "/".join(parts[:-1])


def parse_args(raw: str) -> MigrationArgs:
    text = raw.strip()
    m = _FORM_A.match(text)
    if m:
        form = "A"
        asis_id = m.group(1).rstrip("/").split("/")[-1]
        tobe_id, tobe_path = _split_tobe(m.group(2))
        notes = m.group(3).strip() or "없음"
    else:
        form = "B"
        tokens = text.split()
        if len(tokens) < 2:
            raise ArgsError("TOBE_ID를 반드시 지정해야 합니다 (형식: <ASIS_ID> <TOBE_ID|경로/TOBE_ID> [특이사항])")
        asis_id = tokens[0]
        tobe_id, tobe_path = _split_tobe(tokens[1]) if "/" in tokens[1] else (tokens[1], "")
        notes = " ".join(tokens[2:]) or "없음"

    sm = _SUFFIX.match(asis_id)
    asis_base_id, subpage = (sm.group(1), sm.group(2)) if sm else (asis_id, "MAIN")
    tm = _SUFFIX.match(tobe_id)
    if sm and not tm:
        # PL 관례(역방향): ASIS 는 탭/서브 화면인데 TOBE 는 자체 메뉴를 가진 독립 페이지
        # (KCB12U_01→VCB009, BEO62S_01→SIB006, KEB04S_03→VFB009 실측). SUBPAGE 는 TOBE 기준 MAIN.
        subpage = "MAIN"
    elif tm and (not sm or tm.group(2) != subpage):
        # PL 관례: ASIS 는 별개 화면(KEF01U·CBE09U)인데 TOBE 쪽만 상세 서브페이지 번호를 받는다(VFE003_01·WAB001_01 실측).
        # ASIS 번호에 결번이 있으면 TOBE 는 번호를 당겨 매긴다(CEA25U_03 → WAB011_02, 요청자 확인 2026-11-06).
        # 두 경우 모두 SUBPAGE 는 TOBE 의 _NN — SP 접미·잠금·VPN owner 가 부모와 묶인다. ASIS 원본은 asis_id 로 찾는다.
        subpage = tm.group(2)
    for label, val in (("ASIS_ID", asis_id), ("TOBE_ID", tobe_id),
                       *(("TOBE 경로 세그먼트", seg) for seg in tobe_path.split("/") if seg)):
        if not _ID.fullmatch(val):
            raise ArgsError(f"{label} 형식 오류(영숫자·_ 만 허용): {val!r}")
    return MigrationArgs(form=form, asis_id=asis_id, asis_base_id=asis_base_id, subpage=subpage,
                         tobe_id=tobe_id, tobe_path=tobe_path, notes=notes)
