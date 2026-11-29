# processed/ — 전처리 결과

원천: `../ad_orders.csv`, `../event_logs.csv`, `../review_sessions.csv` (스냅샷 2026-11-29 15:54:36 KST, 기간 2026-07-01 ~ 2026-11-29)
재생성: `python3 ../preprocess.py` (pandas 2.x, 1초 내외)

## 1. 산출물

| 파일 | 행 | 1행 단위 | 용도 |
|---|---:|---|---|
| `ad_orders_clean.csv` | 684 | 광고 제작 건 | 타입 정리 + 플래그 열 + 분석 범위 + 리드타임(시간) |
| `review_sessions_clean.csv` | 2,324 | 검수 결정(또는 미결정 제출물) | 타입 정리 + 주문 정보 조인 + `use_for_*` 표본 표시 |
| `event_logs_clean.csv` | 7,231 | 이벤트 | 타입 정리 + 플래그 열 + `event_category` |
| `submissions.csv` | 1,499 | 제출물(버전) | 도착, 첫 결정(내부/광고주), 결과, 대기열 이탈 시각 |
| `interarrival_times.csv` | 1,495 | 기간 내 제출물 | 도착 간격(전체·단계별·신규/재제출별·검수모드만), 배치 여부 |
| `service_times.csv` | 2,283 | 결정이 있는 검수 행 | 경과시간(요청→결정)과 서비스 시간 표본 여부 |
| `revision_times.csv` | 125 | 수정 요청 | 작가 수정 소요(수정요청→재제출) |
| `daily_arrivals.csv` | 152 | 날짜(KST) | 신규 건·단계별 제출·결정·게시·납품·취소·23시 대기열 |
| `queue_length_hourly.csv` | 3,640 | 매 정시 | 검수 대기열 길이(아무 결정 대기 / 내부 결정 대기) |
| `baseline_performance.csv` | 56 | 지표 | 현재 성과 KPI(공식·분자·분모·표본·제외조건·상태). `_normal` 붙은 지표는 정상 표본 기준 |
| `validation_vs_descriptive.csv` | 1,054 | 통계값 | 재계산값 vs `../descriptive_statistics.csv` |
| `normal/service_times.csv` | 1,570 | 검수 결정 | **정상 표본**: 검수 시간 분포 추정용 |
| `normal/revision_decisions.csv` | 1,935 | 검수 결정 | **정상 표본**: 수정 요청 확률 추정용 |
| `normal/revision_times.csv` | 117 | 수정 요청 | **정상 표본**: 작가 수정 소요 분포 추정용 |
| `normal/exclusion_summary.csv` | 17 | 제외 단계 | 단계별로 몇 행이 빠졌는지 |

모든 CSV는 원본과 같은 UTF-8(BOM) 인코딩이라 엑셀에서 바로 열린다.

## 2. 공통 전처리 규칙

- **행은 삭제·보정하지 않는다.** 원본 품질 보고서 원칙을 그대로 따르고, 제외는 0/1 열(`use_for_service_time`, `use_for_revision_prob`, `in_core_scope` 등)로만 표시한다. 필요한 표본은 이 열로 필터링하면 된다.
- 문자열 앞뒤 공백 제거, 빈 문자열 → 결측. (실측 결과 공백·형식 오류는 0건)
- 시각: 모든 `*_at` 열을 KST로 파싱해 `YYYY-MM-DDTHH:MM:SS+09:00`으로 통일. 원본 형식 오류는 0건.
- 불리언(`True`/`False`) → `1`/`0`. 건수 열은 정수형.
- `quality_flags`(`|` 구분)는 원문을 남기고 `flag_<이름>` 0/1 열로 펼쳤다.
- 항상 비어 있는 4개 열을 제거했다: `accepted_at`, `original_deadline_at`(주문), `review_started_at`, `active_review_minutes`(검수). DB에 기록이 없는 값이다. 스크립트가 실제로 전부 비어 있는지 확인한 뒤 제거한다. `service_times.csv`에는 데이터 사전 규격대로 `active_review_minutes`를 빈 열로 남겼다.
- **결측값은 대체하지 않았다.** 결측의 대부분은 구조적 결측이다(아직 발생 안 한 단계, 계정대행에만 있는 열, 검수 없는 모드). 값을 채우면 오히려 왜곡된다.
- 이상값(1분 미만, 14일 초과)도 지우지 않고 플래그만 남겼다. 시뮬레이션 입력 분포를 맞출 때 절단 여부를 따로 정하면 된다.

## 3. 범위·표본 정의

| 이름 | 정의 |
|---|---|
| 검수 모드 (`requires_review`) | `matched`·`bid`·`agency`. `contest`·`reuse`는 정책상 검수 없음 |
| `in_core_scope` (주문) | 검수 모드이고 삭제(배정 해제)가 아닌 건 = 376건 |
| 리드타임 표본 | core 중 `started_before_period = 0` 이고 해당 시각이 있는 건 (생성→완성본 승인 n=298) |
| 제출물 | `submission_ref` 1개 = 1버전. `revision_round = 0`이면 `new`, 이상이면 `resubmission` |
| 기간 내 도착 | 제출 시각이 2026-07-01 00:00 ~ 스냅샷인 제출물 1,495건(모든 모드). 검수 모드만 보려면 `requires_review = 1`(1,409건) |
| `use_for_service_time` | 결정 있음 & 검수 모드 & 기간 내 요청 & 일괄확인 아님 & 대체된 버전·승인 후 결정 아님 → 1,684건 |
| `use_for_revision_prob` | 위와 같되 **일괄확인 포함** → 1,935건. 일괄확인 결정도 결과(승인/수정)는 유효하고 시각만 늦게 기록됐기 때문 |
| 대체(supersede) | 같은 주문·단계·(계정대행 회차)의 다음 제출. `submissions.next_submission_at` |
| 대기열: 아무 결정 대기 | 검수 모드 제출물 중 `제출 ≤ t < min(첫 결정, 다음 버전 제출)`인 수 |
| 대기열: 내부 결정 대기 | `제출 ≤ t < min(첫 내부 결정, 상태 Approved, 수정요청(어느 쪽이든), 다음 버전 제출)`인 수 |
| 배치 도착 | 같은 캠페인·단계의 직전 제출과 60분 이내 (`batch_within_60min_same_campaign_stage`) |

## 4. 주요 파생 열

- 주문: `analysis_scope`(core_review_mode / no_review_mode / deleted), `is_deleted`, `is_open_at_snapshot`, `lead_h_*`(생성·첫 제출 → 완성본 승인·납품·게시, 시간)
- 검수: `campaign_id`·`advertiser_id`·`creator_id`·`delivery_type`·`content_type`·`page_count`(주문에서 조인), `has_decision`, `submission_kind`, `review_kind`(first_review / re_review), `review_elapsed_hours`, `decided_within_48h`, `decision_seq_in_submission`(같은 제출물 안의 결정 순서), `request_weekday`(0=월)·`request_hour`
- 제출물: `first_decision_at/by/result`, `first_internal_decision_at`, `first_advertiser_decision_at`, `outcome`, `status_approved_at`(이벤트 로그의 상태 Approved 최초 시각), `queue_exit_any_at`, `queue_exit_internal_at`, `first_decision_hours`, `first_decision_within_48h`
- 이벤트: `event_category`(order / application / submission / review_decision / publish / campaign / system / reuse), `event_date`·`event_weekday`·`event_hour`

## 5. 검증 (`validation_vs_descriptive.csv`)

`../descriptive_statistics.csv`의 통계를 같은 정의로 다시 계산했고 1,054개 중 953개가 일치한다(허용오차: 0.5% 또는 0.01).

- 전부 일치: 서비스 시간 587개(전체·단계·검수자 유형·검수자·모드·형식·재검수 여부), 수정 소요 60개, 리드타임 50개, 요일별 제출 수, 리비전 횟수별 주문 수, 검수자별 결정 수, 캠페인·단계별 제출 수.
- 도착 간격: 60개 중 59개 일치. 그림콘티 최솟값만 1초 vs 2초로 다르다(동시각 정렬 차이).
- **대기열: 240개 중 140개 일치. 의도한 차이다.** 원본 요약은 계정대행 회차를 구분하지 않고 "다음 버전"을 판정한 것으로 보인다(회차를 무시하면 중앙값·p75가 원본과 일치). 그러면 다른 회차의 제출이 대기 중인 버전을 대체한 것으로 처리된다. 여기서는 회차를 별도 납품물로 본다. 그 결과 2026-11-15부터 대기열이 최대 21건, 전 기간 평균으로 0.8건 많다. 최댓값·p90·p95는 같다.

## 6. 해석 시 주의

- `review_elapsed_minutes`는 **경과시간(요청→결정)**이지 실제 작업시간이 아니다. 근무시간 외 대기와 광고주 응답 지연이 포함된다.
- 일괄확인(2026-10-21~ "모든 단계 확인") 결정 418건은 기록 시각이 실제 검수보다 늦다. 그래서 서비스 시간 표본에서는 빼고 수정 확률 표본에는 넣었다.
- core 주문의 63%는 완성본 최종 승인이 일괄확인으로 기록됐다. 그래서 `on_time_rate_final_deadline`(14.3%)은 실제보다 낮게 나온다. 일괄확인을 뺀 값은 23.5%지만 n=17이라 참고만 할 것.
- 내부 결정 대기열(평균 33.4)이 아무 결정 대기열(평균 27.4)보다 길다. 광고주가 먼저 승인해도 상태가 Approved로 바뀌지 않으면 내부 대기로 남기 때문이다. 2026-09-23 전에는 콘티에 양쪽 승인이 필요했고, 완성본 한쪽 확인은 지금도 상태를 바꾸지 않는다.
- `lead_h_final_approved_to_published`는 110건 중 79건이 음수다. 게시 후에 승인이 늦게 기록된 결과라 소요시간 지표로 쓰지 않는다.
- `baseline_performance.csv`에서 `status = not_extractable`인 4개 지표는 DB에 원천 기록이 없어 값을 비워 두었다. `small_sample`은 n < 30이다.

## 7. 정상 표본 (`normal/`)

운영 쪽 설명에 따르면 이상한 시각은 대부분 기록 문제다. 확인 버튼을 늦게 눌렀거나(누락 후 일괄확인), 잘못 눌렀다. 그래서 **시각이 의심되는 기록은 시간 분석에서만 빼고, 승인/수정 결과는 확률 계산에 남겼다.** 늦게 기록된 결정은 거의 다 '승인'이다. 이걸 확률 표본에서도 빼면 승인만 사라져 수정 확률이 0.0625에서 0.0702로 부풀려진다.

| 표본 | 기준 | 원래 → 정상 |
|---|---|---|
| 검수 시간 | `use_for_service_time` + 1분 이상 + 14일 이하 | 1,684 → 1,570 |
| 수정 요청 확률 | `use_for_revision_prob` (시각 기준 제외 없음, 일괄확인 포함) | 1,935 → 1,935 |
| 작가 수정 소요 | 재제출 있음 + 1분 이상 + 14일 이하 | 123 → 117 |
| 도착 간격 | 제외 없음. 1분 미만 간격은 한꺼번에 올린 실제 업로드다 | 1,495 |

- 기준선 14일은 원본 추출의 `over_14days` 플래그와 같다.
- 주문 단위 시각은 `ad_orders_clean.completion_time_reliable`(완성본 승인이 일괄확인이 아님)로 거른다. 이렇게 거르면 생성→완성본 승인 중앙값이 451시간에서 251시간으로 줄지만, n=61이다.
- 바뀐 값: 검수 시간 평균 2,367분 → 2,251분, 중앙값 1,141분 → 1,211분. 작가 수정 소요 평균 2,198분 → 691분(중앙값은 259분 → 262분으로 거의 그대로).
- 관측 대기열(`queue_length_hourly.csv`)에는 실제로는 검토가 끝났는데 클릭만 안 된 건이 섞여 있다. 그래서 실제 대기열보다 길게 나온다. 시뮬레이션 검증 기준으로 쓸 때는 이 점을 감안해야 한다.
