# 데이터 품질 보고서

스냅샷: 2026-11-29T15:54:36+09:00 · 기간 2026-07-01 ~ 2026-11-29 (KST)

원본 행은 삭제·보정하지 않았다. 이상값은 각 파일의 `quality_flags` 로만 표시한다.

## 1. 중복
- 광고 제작 건 중복 ID: 0건
- 완전 중복 이벤트(배정·유형·시각·제출물·수행자 동일): 0행 (`exact_duplicate`)
- 여러 원천에 같은 검수 결정이 남는 경우(submission_events·activity_logs·submissions.*_approved_at)는 5초 이내·같은 쪽이면 1건으로 병합했다(`decision_sources` 에 병합 원천 표기). 병합되지 않은 쪽 확인만 event_logs 에 별도 행(INTERNAL_/ADVERTISER_APPROVED, 원천=submissions 또는 activity_logs)으로 추가했다.

## 2. 시간 역전
- first_submitted_at < created_at: 0건
- approved_at < first_submitted_at: 0건
- published_at < created_at: 0건
- script_approved_at < first_script_submitted_at: 0건
- 검수 결정이 제출보다 이른 세션(`negative_duration`): 0건
- 재제출이 수정요청보다 이른 경우: 0건 (작가가 수정요청 전에 새 버전을 올린 경우 — 원본 유지)
- 참고: 지원형(bid·contest) 은 지원 단계에서 제출한 결과물이 배정 전 시각을 가질 수 있다.

## 3. 필수 타임스탬프 결측률(검수 모드 배정, 삭제 건 제외)
- created_at: 0.0% (0/376)
- first_submitted_at: 5.3% (20/376)
- final_deadline_at: 57.4% (216/376)
- approved_at: 20.2% (76/376)
- delivered_at: 20.2% (76/376)
- published_at: 65.2% (245/376)
- 전 컬럼 결측률은 `summary/missing_data_report.csv`, `data_dictionary.csv` 참조.

## 4. 광고 건 ↔ 이벤트 연결
- 이벤트가 1개 이상 연결된 배정 비율: 100.0%
- ad_orders 에 없는 order_id 를 가진 이벤트: 0행
- 배정 해제(삭제)된 건은 하위 제출·이벤트도 함께 삭제되는 구조(`admin_unassign_match`)라 CANCELLED 와 일부 ID만 남는다.

## 5. 검수 시작·완료 매칭
- 검수 '시작' 이벤트는 DB에 존재하지 않는다 → 시작/완료 짝 매칭 불가. 요청(=제출)↔완료(=결정)만 매칭.
- approved: 2158
- revision_requested: 125
- pending_at_snapshot: 32
- superseded_without_decision: 8
- approved_without_decision_record: 1
- 결정은 있으나 수행자 미기록: 706건 (완성본 한쪽 확인처럼 상태가 안 바뀌어 submission_events 에 남지 않고 submissions.*_approved_at 에만 남은 경우)
- 일괄확인(`bulk_confirm_all`, 2026-10-21~ '모든 단계 확인' 버튼) 결정: 418건 — 검수를 채팅 등 밖에서 하고 나중에 기록한 것일 수 있어 기록 시각 ≠ 실제 검수 시각. 서비스 시간 분포에서는 기본 제외.

## 6. 비정상 처리시간(플래그만, 삭제 안 함)
- 1분 미만 결정: 118건 (`under_1min`)
- 14일 초과 결정: 327건 (`over_14days`)
- 음수: 0건
- 승인 완료 후 들어온 다른 쪽 확인: 1건 (`decided_after_status_approved`, 대기열과 무관)
- 새 버전이 올라온 뒤 옛 버전에 내려진 결정: 210건 (`decided_after_superseded`, 서비스 시간·수정 확률에서 제외)

## 7. 취소·미완료 구분
- Paid: 560
- PayPending: 52
- InProgress: 30
- Deleted(unassigned): 27
- ContractPending: 15
- 미완료 = ContractPending·Contracting·Contracted·InProgress (`open_at_snapshot`). 취소 = Deleted(unassigned) (match_status `Cancelled` 는 기간 내 0건).

## 8. 기간 이전 시작 건
- `started_before_period`: 4건 (2026-07-01 이전 생성, 기간 내 이벤트가 있어 포함). event_logs `in_extraction_period=0` 은 기간 밖 이벤트.
- campaign_status_history 는 도입 시점에 '현재 상태 1건'만 백필됨(`initial_backfill`) → 그 이전 캠페인 상태 전환은 복원 불가.
- audit_log 는 2026-10-29 부터만 존재.

## 9. 기록값 vs 계산값
- data_dictionary.csv `calculation` 열: '원본값' = DB 기록 그대로, '계산값' = 조합·추정 규칙 적용.
- 계산값: assigned_at(로그 없으면 생성시각), delivered_at, reviewer_id(최빈), revision_count, is_on_time_final, delay_hours_final, reviewer_type, review_elapsed_minutes, revision_turnaround_minutes, processed/* 전체.
- 생성·추정하지 않은 값: accepted_at, original_deadline_at, review_started_at, active_review_minutes (항상 빈 값).

## 기타 주의
- 시스템 백필 승인 63건(2026-09-23 단일 승인 규칙 적용 시 한쪽 확인 후 멈춘 콘티를 Approved 로 전환): event_logs `SYSTEM_STATUS_APPROVED`, 검수 결정으로는 세지 않음.
- 운영자·광고주가 작가 대신 제출한 건: `submitted_by_non_creator`.
- 공모전(contest)·재사용(reuse)은 정책상 검수 단계가 없음(`mode_*_no_review_policy`). 공모전은 2026-09-09 이전 제출 이력이 일부 남아 있다.
- 포트폴리오 과제(0원) 공모전 배정: `portfolio_task_zero_fee`.
