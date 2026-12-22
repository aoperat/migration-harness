-- [가짜 예제] 레거시(ASIS) 저장 프로시저 — 실제 시스템의 코드가 아니라 데모용으로 꾸며 낸 것입니다.
CREATE PROCEDURE appdb1.샘플_도서관리_대출관리_대출내역_개인별조회
    @fr_datt  CHAR(10),   -- 조회 시작 (YYYYMMDDHH)
    @to_datt  CHAR(10),   -- 조회 종료 (YYYYMMDDHH)
    @sabeon   CHAR(6)     -- 로그인 사용자 번호
AS
BEGIN
    SET NOCOUNT ON;

    SELECT A.LOAN_DATE   AS Loan_Date,
           A.LOAN_NO     AS Loan_No,
           A.BOOK_NO     AS Book_No,
           B.BOOK_NAME   AS Book_Name,
           A.LATE_FEE    AS Late_Fee,
           A.SINCHEONG_NO AS sincheong_no,
           C.CODE_NM     AS sangtae_gb_nm,
           A.REM         AS rem
      FROM appdb1.tsm_loan A
      LEFT OUTER JOIN appdb1.tsm_book B ON B.BOOK_NO = A.BOOK_NO
      LEFT OUTER JOIN appdb1.tsm_code C ON C.CODE = A.SANGTAE_GB
     WHERE A.SABEON = @sabeon
       AND A.LOAN_DATE + A.LOAN_HH BETWEEN @fr_datt AND @to_datt
     ORDER BY A.LOAN_DATE DESC;
END
