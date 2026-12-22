// [가짜 예제] 데모에서 "프론트엔드 에이전트"가 만들었다고 가정하는 결과물입니다.
import { useState } from 'react';

type Row = { loanDate: string; loanNo: string; bookNo: string; bookName: string; lateFee: number };

export default function LNB001() {
  const [rows, setRows] = useState<Row[]>([]);
  const search = async () => {
    const res = await fetch('/api/LNB001/search', { method: 'POST', body: JSON.stringify({}) });
    setRows(await res.json());
  };
  return (
    <section>
      <button id="LNB001_btnSearch" onClick={search}>조회</button>
      <table>
        <thead><tr><th>대출일자</th><th>대출번호</th><th>도서번호</th><th>도서명(저자)</th><th>연체료</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.loanNo}><td>{r.loanDate}</td><td>{r.loanNo}</td><td>{r.bookNo}</td><td>{r.bookName}</td><td>{r.lateFee}</td></tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
