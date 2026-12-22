"""tools/sig-compare.py 익명객체 키 추출 테스트 (DB·TOBE 트리 없음 — 합성 C#)."""
import importlib.util
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
_spec = importlib.util.spec_from_file_location("sig_compare", TOOLS / "sig-compare.py")
SC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SC)


def keys(body: str) -> list[str]:
    return list(SC.anon_objects(body)["paramVal"])


def test_line_comment_before_key_does_not_hide_key():
    # THD023_01Repository.cs:176 실사례 — 주석 줄 다음 키(gyejwa_no)가 사라져 param-missing High 오탐
    body = """
        var paramVal = new
        {
            bank_gb = string.IsNullOrWhiteSpace(dto.BankGb) ? null : "A05" + dto.BankGb.Trim(),
            // 비관리자는 마스킹 값(********************)을 받음 → _저장_03 이 '%*%' 가드로 기존 암호문 유지
            gyejwa_no = string.IsNullOrWhiteSpace(dto.GyejwaNo) ? null : dto.GyejwaNo.Trim(),
            id = dto.CurrentSabeon,
        };
    """
    assert keys(body) == ["bank_gb", "gyejwa_no", "id"]


def test_trailing_and_block_comments():
    body = """
        var paramVal = new
        {
            a = dto.A, // 설명, 쉼표 포함 { 중괄호 }
            /* 블록 주석, b2 = 1,
               여러 줄 } */
            b = dto.B,
            c = dto.C /* 꼬리 */,
        };
    """
    assert keys(body) == ["a", "b", "c"]


def test_slashes_inside_strings_are_not_comments():
    body = r'''
        var paramVal = new
        {
            url = "https://<APP_HOST>/a,b",
            path = @"C:\dir\x // not comment",
            esc = "quote \" // still string",
            ch = '/',
            msg = $"{dto.A}//{dto.B}",
            last = dto.Last,
        };
    '''
    objs = SC.anon_objects(body)["paramVal"]
    assert list(objs) == ["url", "path", "esc", "ch", "msg", "last"]
    assert objs["url"] == '"https://<APP_HOST>/a,b"'
    assert objs["path"] == r'@"C:\dir\x // not comment"'


def test_no_comment_body_unchanged():
    body = "var paramVal = new { rowstate = \"U\", seq = dto.Seq, nm = f(a, b) };"
    assert SC.anon_objects(body)["paramVal"] == {"rowstate": '"U"', "seq": "dto.Seq", "nm": "f(a, b)"}
