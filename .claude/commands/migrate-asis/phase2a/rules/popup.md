# 팝업 페이지 선처리

## 5단계 — 팝업 페이지 선처리 (인벤토리에 "생성 필요" 항목이 있을 때)

인벤토리에서 "TOBE 파일 존재: 없음 → 생성 필요"인 팝업이 있으면
**메인 페이지보다 먼저** 해당 팝업의 백엔드(DTO/Repository/Service/Controller) + 프론트엔드(interface + \*_NN.tsx)를 생성한다.

**0단계 — componentCode/파일명 확정 (SPEC이 이미 확정했으면 그대로 따르고 재추정 금지)**

SPEC이 이 팝업의 `componentCode`/파일명을 이미 명시했으면(예: "표준 명명 확정" 또는 동등 섹션) **그 값을 그대로 사용**한다. SPEC에 명시가 없다면 아래 기준으로 판단한다(`SQE003_02` 오명명 사고 재발방지):
- 부모 화면 **정확히 1곳**에서만 여는 팝업 → componentCode·파일명 모두 **`{부모TOBE_ID}_NN`** (부모의 다음 서브페이지 넘버링). 의미론적 이름 신규 창작 금지. (실례: `UAB011_01/_02`, `UAB013_01~_03`, `UAD004_01`, `UAE021_01`, `UAG001_01/_02`)
- 부모 화면 **2곳 이상**에서 이미 공유 중이거나 공유가 명시적으로 요구된 팝업만 → `apps/system/src/pages/common/pop/` 등 공용 위치 + 의미론적 이름(`SosogSearch`, `ReportPopup`, `PopMulpumNoSearch` 부류). "기존에 의미론적 이름을 쓰는 공용 팝업 사례가 있다"는 사실만으로는 이 카테고리를 선택할 근거가 되지 않는다 — `grep -rl 'componentCode="후보명"' apps/**/*.tsx`로 실제 호출처 수를 확인한 뒤 판단한다.
- 애매하면 기본값은 단일 부모 전용(`_NN`).

팝업 생성 절차:

1. ASIS 팝업 `.aspx` + `.aspx.cs`를 다시 읽어 팝업 전용 SP, 입력 파라미터, 리턴 데이터 추출
2. 팝업 DTO → Repository → Service → Controller 생성
3. 팝업 TypeScript 인터페이스 생성
4. `apps/.../src/pages/.../<TOBE_POPUP_ID>.tsx` 생성 (**`pop/` 하위 금지 — 부모와 동일 폴더**, `<TOBE_POPUP_ID>`는 위 0단계에서 확정한 componentCode와 정확히 일치)
   - `searchParams` prop으로 초기 파라미터 수신
   - `onClose(result)` prop으로 선택 결과 반환
   - 그리드/목록 조회 기능 완전 구현
5. lazyMap 등록 확인 (포함되지 않으면 추가)

팝업 생성이 완료된 후 메인 페이지 생성으로 진행한다.

---