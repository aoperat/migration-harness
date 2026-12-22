import pytest

from orchestrator.args import ArgsError, MigrationArgs, parse_args


def test_form_a_main():
    a = parse_args("-AS-IS: /GEFF/CORP/C/EDC26U -TO-BE: /ECFF/CORP/C/VJC003")
    assert (a.form, a.asis_id, a.asis_base_id, a.subpage) == ("A", "EDC26U", "EDC26U", "MAIN")
    assert (a.tobe_id, a.tobe_path, a.notes) == ("VJC003", "ECFF/CORP/C", "없음")
    assert (a.reg_system_cd, a.reg_subsystem_cd, a.reg_page_folder) == ("ECFF", "CORP", "C")
    assert (a.reg_eobmu_cd, a.reg_sort_seq) == ("VJC", 3)
    assert a.is_main and a.base_id == "VJC003" and a.subpage_suffix == ""


def test_form_a_notes_and_subpage():
    a = parse_args("-AS-IS: /GEFF/CORP/C/EDC26U_01 -TO-BE: /ECFF/CORP/C/VJC003_01 그리드 없이 조회만")
    assert (a.asis_base_id, a.subpage, a.tobe_id) == ("EDC26U", "_01", "VJC003_01")
    assert a.notes == "그리드 없이 조회만"
    assert a.base_id == "VJC003" and a.subpage_suffix == "_01" and not a.is_main


@pytest.mark.parametrize("raw,expected", [
    ("CCB190 /system/testpages/TEST44", ("CCB190", "MAIN", "TEST44", "system/testpages", "없음")),
    ("CCB190_01 /system/testpages/TEST44_01", ("CCB190", "_01", "TEST44_01", "system/testpages", "없음")),
    ("CIA02U GEFF/GENA/A/TIA02U", ("CIA02U", "MAIN", "TIA02U", "GEFF/GENA/A", "없음")),
    ("CIA02U_02 GEFF/GENA/A/TIA02U_02", ("CIA02U", "_02", "TIA02U_02", "GEFF/GENA/A", "없음")),
    ("CIA02U GEFF/GENA/A/TIA02U 저장 버튼 없이 조회만", ("CIA02U", "MAIN", "TIA02U", "GEFF/GENA/A", "저장 버튼 없이 조회만")),
    ("CIA02U TIA02U", ("CIA02U", "MAIN", "TIA02U", "", "없음")),
])
def test_form_b_examples(raw, expected):
    a = parse_args(raw)
    assert a.form == "B"
    assert (a.asis_base_id, a.subpage, a.tobe_id, a.tobe_path, a.notes) == expected


def test_form_b_requires_tobe_id():
    with pytest.raises(ArgsError, match="TOBE_ID"):
        parse_args("CIA02U")


def test_subpage_number_gap_uses_tobe_suffix():
    # ASIS 결번(_02 없음) → TOBE 가 번호를 당긴다: CEA25U_03 → WAB011_02 (2026-11-06)
    a = parse_args("AS-IS:/GEFF/PURC/A/CEA25U_03 TO-BE:/ONCE/GEFF/B/WAB011_02")
    assert (a.asis_id, a.asis_base_id, a.subpage, a.tobe_id) == ("CEA25U_03", "CEA25U", "_02", "WAB011_02")


def test_roundtrip_via_dict():
    from dataclasses import asdict
    a = parse_args("-AS-IS: /GEFF/CORP/C/EDC26U -TO-BE: /ECFF/CORP/C/VJC003")
    assert MigrationArgs(**asdict(a)) == a


def test_asis_only_subpage_suffix_is_tobe_main():
    """PL 관례(역방향) — ASIS 서브 화면이 TOBE 독립 페이지 (KCB12U_01→VCB009, KEB04S_03→VFB009). SUBPAGE 는 MAIN."""
    a = parse_args("AS-IS:/GEFF/ECAR/B/KEB04S_03 TO-BE:/ECFF/ARTI/B/VFB009")
    assert (a.asis_id, a.asis_base_id, a.subpage, a.tobe_id, a.tobe_path) == ("KEB04S_03", "KEB04S", "MAIN", "VFB009", "ECFF/ARTI/B")
    assert a.is_main and a.subpage_suffix == ""


@pytest.mark.parametrize("raw", [
    "CIA02U GEFF/../TIA02U",
    "CIA02U GEFF/GENA/A/TIA02U;rm",
    "CIA02U GEFF" + chr(92) + "GENA/TIA02U",
    "CIA;02U TIA02U",
    "CIA02U TIA 02U".replace(" 02U", "$"),
    "-AS-IS: /G/EDC;26U -TO-BE: /E/C/VJC003",
])
def test_invalid_ids_rejected(raw):
    with pytest.raises(ArgsError):
        parse_args(raw)


def test_form_a_case_insensitive():
    a = parse_args("-as-is: /G/C/EDC26U -to-be: /E/C/VJC003")
    assert a.form == "A" and a.asis_id == "EDC26U"


def test_form_a_leading_garbage_not_form_a():
    with pytest.raises(ArgsError):
        parse_args("junk -AS-IS: /G/C/EDC26U -TO-BE: /E/C/VJC003")


def test_form_a_without_leading_dash_from_excel_command():
    """/findpage 가 내놓는 엑셀 `명령` 칸은 `AS-IS:… TO-BE:…` (앞 대시 없음) — 같은 형식 A 로 받아야 한다."""
    a = parse_args("AS-IS:/GEFF/ECAC/B/KCB22S TO-BE:/ECFF/ACNT/J/VCJ003")
    assert (a.form, a.asis_id, a.tobe_id, a.tobe_path) == ("A", "KCB22S", "VCJ003", "ECFF/ACNT/J")


def test_tobe_only_subpage_suffix_takes_tobe_subpage():
    """PL 관례 — ASIS 는 별개 화면인데 TOBE 만 _NN (KEF01U→VFE003_01, CBE09U→WAB001_01). SUBPAGE 는 TOBE 의 _NN."""
    a = parse_args("-AS-IS: /GEFF/PYMT/E/CBE09U -TO-BE: /ONCE/GEFF/B/WAB001_01")
    assert (a.asis_id, a.asis_base_id, a.subpage, a.tobe_id, a.base_id) == ("CBE09U", "CBE09U", "_01", "WAB001_01", "WAB001")
    assert not a.is_main
