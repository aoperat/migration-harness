-- [가짜 예제] 새 구조(TOBE) 저장 프로시저 — 데모에서 "SP 작성 에이전트"가 만들었다고 가정하는 결과물입니다.
/*-------------------------------------------------------------------------------------
-- 설      명 : 도서 대출 내역을 개인별로 조회한다.
-- 이전 프로시저명 : [appdb1].[샘플_도서관리_대출관리_대출내역_개인별조회]
-- 작 성 자 : 데모
-------------------------------------------------------------------------------------*/
create procedure appdb1.차세대_샘플_도서관리_대출내역_조회
(
    @rowstate char(1),      -- 처리 구분 (R: 조회)
    @fr_datt  char(10),     -- 조회 시작
    @to_datt  char(10),     -- 조회 종료
    @sabeon   char(6)       -- 로그인 사용자 번호
)
as
begin
    set nocount on;

    if (@rowstate = 'R')
    begin
        select a.loan_date    as loan_date,
               a.loan_no      as loan_no,
               a.book_no      as book_no,
               b.book_name    as book_name,
               a.late_fee     as late_fee,
               a.sincheong_no as sincheong_no,
               c.code_nm      as sangtae_gb_nm,
               a.rem          as rem
          from appdb1.tsm_loan a
          left outer join appdb1.tsm_book b on b.book_no = a.book_no
          left outer join appdb1.tsm_code c on c.code = a.sangtae_gb
         where a.sabeon = @sabeon
           and a.loan_date + a.loan_hh between @fr_datt and @to_datt
         order by a.loan_date desc;
    end
end
