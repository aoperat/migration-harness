# getmap — 매핑 목록 동기화

`RequestForm.xlsx`의 변경사항을 읽어 `proc-mapping.json`을 동기화한다.  
`proc-mapping.json`은 Phase 1 0.5단계에서 ASIS→TOBE 프로시저 매핑 확인에 직접 사용된다.

## 경로

모든 경로는 `config.md`의 `COMMANDS_ROOT`를 기준으로 결정한다 (0단계에서 먼저 읽음).

| 항목 | 경로 |
|------|------|
| XLSX | `{COMMANDS_ROOT}\refs\RequestForm.xlsx` |
| JSON | `{COMMANDS_ROOT}\refs\proc-mapping.json` |
| TEMP | `C:\Users\dev\AppData\Local\Temp\xlsx_parsed.json` (파싱 중간 파일) |

---

## 실행 순서

### 0단계 — COMMANDS_ROOT 확인

`Read` tool로 `.claude/commands/migrate-asis/config.md`를 읽어 `COMMANDS_ROOT` 값을 가져온다.  
이후 모든 `{COMMANDS_ROOT}` 는 해당 실제 경로로 대체한다.

### 1단계 — xlsx 파싱 (Bash + Python)

아래 Python 코드를 Bash tool로 실행한다.  
`{COMMANDS_ROOT}` 자리에 0단계에서 읽은 실제 경로를 대입한다.

```python
import openpyxl, json, sys

wb = openpyxl.load_workbook(
    r'{COMMANDS_ROOT}\refs\RequestForm.xlsx',
    read_only=True, data_only=True
)
ws = wb.active

def parse_procs(cell):
    if not cell:
        return []
    return [p.strip() for p in str(cell).split('\n') if p.strip()]

def parse_tobe_col(cell):
    """
    가능한 형식:
      "ULC007, /ADFF/DORM/C/"
      "/ADFF/DORM/D/ULD013"
      "TGB001_01/GEFF/FUND/B/"
    → (tobe_id, module, submodule, subfolder)
    """
    if not cell:
        return None, None, None, None
    s = str(cell).strip()

    if ',' in s:
        parts = s.split(',', 1)
        tobe_id = parts[0].strip()
        path = parts[1].strip()
    else:
        segs = [p for p in s.replace(chr(92), '/').split('/') if p]
        if len(segs) >= 4:
            if s.endswith('/'):
                tobe_id = segs[0]
                path = '/' + '/'.join(segs[1:]) + '/'
            else:
                tobe_id = segs[-1]
                path = '/' + '/'.join(segs[:-1]) + '/'
        elif len(segs) == 1:
            tobe_id = segs[0]
            path = ''
        else:
            tobe_id = segs[-1]
            path = '/' + '/'.join(segs[:-1]) + '/'

    path_segs = [p for p in path.replace(chr(92), '/').split('/') if p]
    module = path_segs[0] if len(path_segs) > 0 else None
    submodule = path_segs[1] if len(path_segs) > 1 else None
    subfolder = path_segs[2] if len(path_segs) > 2 else None

    return tobe_id, module, submodule, subfolder

def parse_asis_id(cell):
    if not cell:
        return None
    s = str(cell).strip()
    segs = [p for p in s.replace(chr(92), '/').split('/') if p]
    return segs[-1] if segs else s

result = []
header_skipped = False
for row in ws.iter_rows(values_only=True):
    if not header_skipped:
        header_skipped = True
        continue
    b, c, d, e, f, g, k = (row[1], row[2], row[3], row[4], row[5], row[6], row[10])
    asis_id = parse_asis_id(b)
    if not asis_id:
        continue
    tobe_id, module, submodule, subfolder = parse_tobe_col(d)
    entry = {
        'asis_id': asis_id,
        'asis_procs': parse_procs(c),
        'tobe_id': tobe_id,
        'tobe_module': module,
        'tobe_submodule': submodule,
        'tobe_subfolder': subfolder,
        'tobe_procs': parse_procs(e),
        'ref_tobe_id': str(f).strip() if f else None,
        'developer': str(g).strip() if g else None,
        'completed': (str(k).strip() == '완료') if k else False
    }
    result.append(entry)

with open(r'C:\Users\dev\AppData\Local\Temp\xlsx_parsed.json', 'w', encoding='utf-8') as fp:
    json.dump(result, fp, ensure_ascii=False, indent=2)

done = sum(1 for r in result if r['completed'])
sys.stdout.buffer.write(f'파싱 완료: {len(result)}개 (완료: {done}, 미완료: {len(result)-done})\n'.encode('utf-8'))
```

### 2단계 — proc-mapping.json 읽기

`Read` tool로 `{COMMANDS_ROOT}\refs\proc-mapping.json`을 읽는다.  
파일이 없으면 빈 구조(`"mappings": []`)로 초기화한다.

### 3단계 — 동기화 처리

`C:\Users\dev\AppData\Local\Temp\xlsx_parsed.json`을 `Read` tool로 읽는다.

각 xlsx 항목에 대해:

| xlsx 작업여부 | proc-mapping 상태 | 처리 |
|---|---|---|
| 완료 | `mappings`에 있음 | `mappings`에서 제거 (완료 처리) |
| 완료 | `mappings`에 없음 | 무시 |
| 미완료 | `mappings`에 있음 | tobe_procs 등 최신값 업데이트 |
| 미완료 | `mappings`에 없음 | `mappings`에 신규 추가 |

**업데이트 기준 (xlsx가 source of truth)**:
- `tobe_procs`, `asis_procs`, `ref_tobe_id`, `tobe_module`, `tobe_submodule`, `tobe_subfolder` 는 xlsx 값으로 덮어씀
- 단, xlsx 값이 비어 있는 경우 기존 proc-mapping 값 유지

### 4단계 — proc-mapping.json 저장

`Write` tool로 업데이트된 JSON을 `{COMMANDS_ROOT}\refs\proc-mapping.json`에 저장한다.

구조:
```json
{
  "_comment": "ASIS → TOBE 프로시저 매핑 테이블. Phase 1 analyze.md 0.5단계에서 자동 참조됨.",
  "_format": {
    "asis_id": "ASIS 페이지 ID",
    "asis_procs": "ASIS 프로시저 목록",
    "tobe_id": "TOBE 페이지 ID",
    "tobe_module": "TOBE 모듈 (예: SCFF)",
    "tobe_submodule": "TOBE 서브모듈 (예: ENRO)",
    "tobe_subfolder": "TOBE 서브폴더 (예: C)",
    "tobe_procs": "TOBE 프로시저 목록",
    "ref_tobe_id": "참조 TOBE ID (재사용 시)",
    "developer": "담당 개발자",
    "completed": false
  },
  "mappings": []
}
```

### 5단계 — 결과 보고

```
## getmap 동기화 결과

### 변경 요약
- 완료 처리 (mappings에서 제거): N개
- 신규 추가 (미완료): N개
- 업데이트 (기존 항목 최신화): N개
- 변경 없음: N개

### 현재 작업 대기 목록 (mappings)
| asis_id | tobe_id | 담당자 |
|---|---|---|
| ... | ... | ... |
```

---

## 주의사항
- xlsx에 없는 항목은 proc-mapping에서 건드리지 않는다 (수동 등록 항목 보호)
- `mappings` 배열은 **미완료 항목만** 포함 — Phase 1 에이전트가 이것만 보고 빠르게 매핑을 찾음
- 완료 항목은 저장하지 않음 — xlsx가 이력의 source of truth
- `RequestForm.xlsx`가 없으면 실행을 중단하고 사용자에게 `{COMMANDS_ROOT}\refs\`에 파일이 있는지 확인하도록 안내
