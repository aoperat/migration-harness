# sp-viewer — 페이지-SP 조회 웹 UI 실행

`python tools/sp-viewer.py` 를 실행해 브라우저에서 SP 조회 UI를 연다.

## 사용법

```
/sp-viewer
```

---

## STEP 1: 의존성 확인

아래 명령을 실행해 fastapi/uvicorn 설치 여부를 확인한다.

```bash
python -c "import fastapi, uvicorn; print('OK')" 2>&1
```

출력에 `OK` 가 없으면(ImportError) 다음 안내를 출력하고 중단한다:

```
[sp-viewer] 의존성 설치가 필요합니다.
터미널에서 아래 명령을 실행한 뒤 다시 /sp-viewer 를 입력하세요:

    pip install fastapi "uvicorn[standard]"
```

---

## STEP 2: 서버 실행

백그라운드로 서버를 시작한다.

```bash
python tools/sp-viewer.py
```

- `run_in_background: true` 로 실행한다.
- 서버는 http://localhost:5380 에서 기동되며, 브라우저가 자동으로 열린다.

---

## STEP 3: 완료 안내 출력

```
[sp-viewer] 서버 시작됨 → http://localhost:5380
브라우저가 자동으로 열립니다.
종료하려면 해당 터미널에서 Ctrl+C 를 누르세요.
```
