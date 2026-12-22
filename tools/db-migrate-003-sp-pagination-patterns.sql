-- Migration 003: sp_migration_patterns에 페이징·OUTPUT·세션 등 §12~§18 인덱스 7건 추가
-- 실행: sqlite3 state/migration.db < tools/db-migrate-003-sp-pagination-patterns.sql
-- 의존성: sp_migration_patterns 테이블이 존재해야 함
-- 본문 위치: .claude/commands/migrate-asis/refs/sp-content-rules.md §12~§18
-- 목적: 변환 패턴 카탈로그 발견성 확보 (검색·통계용 짧은 메타 인덱스)

INSERT INTO sp_migration_patterns (category, subcategory, pattern_name, asis_pattern, tobe_pattern, priority, notes) VALUES
('parameter', 'pagination',
 '페이징 파라미터 — int? + ?? 기본값',
 '@현재페이지 INT / @조회건수 INT — Convert.ToString(...)으로 문자열 송신',
 'int? PageNo / int? PageSize — Repository에서 ?? 1 / ?? 20',
 80,
 '본문: sp-content-rules.md §12. string? 사용 금지(SP INT 캐스팅 실패).'),

('parameter', 'output',
 'OUTPUT/RETURN — DynamicParameters 필수',
 'QP[0].SetParam(..., ParameterDirection.Output) + GetReturnVal',
 'DynamicParameters.Add(name, null, dbType, ParameterDirection.Output, size)',
 80,
 '본문: sp-content-rules.md §13. 익명 객체로는 OUTPUT 회수 불가.'),

('parameter', 'bulk',
 'Bulk/List 다건 처리 — 3가지 방식 선택',
 'foreach (row in list) { SetParam(...); Execute(); }',
 'ExecuteTranProcListResult / OPENJSON 일괄 / foreach 독립 트랜잭션 (요건별 선택)',
 70,
 '본문: sp-content-rules.md §14. 트랜잭션·실패격리 요건으로 선택.'),

('parameter', 'total_count',
 '카운트 동시 반환 — 결과셋 컬럼으로 통합',
 'SELECT ... 결과셋 + SELECT @전체건수 = ... OUTPUT 동시 반환',
 'count(*) over() 또는 cte + (select total_count from cnt) as total_count — 모든 행에 동일 값',
 85,
 '본문: sp-content-rules.md §15. Dapper GetProc<T>는 첫 결과셋만 회수. OFFSET/FETCH 페이징과 짝.'),

('parameter', 'session_ctx',
 '세션 컨텍스트 — BaseDto 미주입값 프론트 전달',
 'COMMCookies.APP_DaehagCd / HagbuCd / EobmuCd / SosogCd 등 SP 호출 시 수동 SetParam',
 '프론트가 useAuth() 값을 DTO에 채워 송신 — Repository는 dto.X 직접 매핑',
 75,
 '본문: sp-content-rules.md §16. BaseDto 자동주입은 Sabeon/UserId/Ip/Date 4가지뿐. KI-029, KI-040 참조.'),

('parameter', 'sp_guard',
 'SP 검증 가드 — 프론트 사전 차단 필수',
 'raiserror(메시지, 16, 1); return; / throw 50000, 메시지, 1;',
 'SP 본문 가드 유지 + 프론트 handleSearch 진입 사전 차단 + useEffect 자동 조회 차단',
 75,
 '본문: sp-content-rules.md §17. KI-052 — SqlException 빨간 다이얼로그 노출 방지.'),

('naming', 'order_by',
 'ORDER BY — ASIS 원문 기준만, 페이징 SP는 필수',
 'ASIS SP 원문의 ORDER BY 유무 그대로',
 'ASIS 있음 → 그대로 / ASIS 없음 → 금지 / OFFSET-FETCH 페이징 → 필수 추가',
 70,
 '본문: sp-content-rules.md §18. KI-059 — 임의 추가 금지.');

-- schema_meta 갱신
INSERT OR REPLACE INTO schema_meta(key, value) VALUES('migration_003', datetime('now'));
INSERT OR REPLACE INTO schema_meta(key, value) VALUES('schema_version', '1.3.0');
