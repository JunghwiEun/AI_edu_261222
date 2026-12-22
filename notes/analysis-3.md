# 문제 3 원인 분석 — 받으면 안 되는 픽업 예약이 들어온다

## 결론

원인은 두 개이고 서로 독립이다. 둘 다 `reservations/views.py:reservation_new`의 규칙 판단에 있다.

| 원인 | 코드 | 어긴 규칙 | 나타난 결과 |
|---|---|---|---|
| A. 요일 번호 체계가 다른 두 값을 비교 | `reservations/views.py:51` | RP1 | 월요일 예약 접수, 일요일 「월요일 휴무」 거절 |
| B. 하루 합계가 아니라 같은 시각 합계 | `reservations/views.py:66` | RP6 | 호두 깜빠뉴 같은 날 20개 접수 |

## 실행 경로

`bakery/urls.py:5` → `reservations/urls.py:8` → `views.py:18 reservation_new` → 입력 해석(`:29-39`) → 규칙 판단(`:46-70`, 수량 → 날짜 범위 → 휴무 → 영업시간 → 2시간 → 한도) → 거절이면 `new.html`(`:72-75`), 통과면 예약·알림 저장 후 `done.html`(`:77-84`)

## 원인 A — 휴무 요일

- `views.py:51`: `int(pickup_date.strftime("%w")) == setting.closed_weekday`
- `%w`는 0=일, 1=월 … 6=토. `closed_weekday`는 0=월 … 6=일(`reservations/models.py:14`, `reservations/seeding.py:11-13`). 본점은 0.
- 안내 문구는 `WEEKDAYS[setting.closed_weekday]`(`views.py:15 · 52`)라서 항상 설정상의 휴무 요일(「월」)을 말한다.

| 입력 | 계산 | 코드의 결과 | 본 결과 | 규칙 |
|---|---|---|---|---|
| 12-07(월) 11:00, 2개 | `%w`=1, 1 ≠ 0 → 통과 | 예약 완료 | 예약 완료 | 거절 |
| 12-06(일) 11:00, 2개 | `%w`=0, 0 = 0 → 거절, `WEEKDAYS[0]`="월" | 「선택한 날(월요일)은 본점 휴무일입니다.」 | 같은 안내 | 예약 완료 |

다른 매장(코드로 계산, 화면에서 확인하지 않음): 판단이 설정보다 하루 앞 요일에 걸린다. 강남점(일 휴무)은 토요일을 「일요일 휴무」로, 판교점(화)은 월요일을 「화요일 휴무」로, 일산점(수)은 화요일을 「수요일 휴무」로 거절하고, 원래 휴무일은 받는다.

## 원인 B — 하루 한도

- `views.py:63-64`: 한도는 `DailyCapacity`(본점 호두 깜빠뉴 12, `seeding.py:23`), 행이 없으면 20
- `views.py:65-68`: `Reservation.objects.filter(store=store, product=product, pickup_at=pickup_at)` — `pickup_at`은 날짜+시각(`views.py:42`)이라 같은 시각의 예약만 더한다.
- `views.py:69`: `already + quantity > daily_limit`

| 순서 | already | 판단 | 결과 |
|---|---|---|---|
| 11:00에 10개 | 0 | 10 > 12 아님 | 접수 |
| 같은 날 12:00에 10개 | 0 (11:00은 안 셈) | 10 > 12 아님 | 접수 → 그날 합계 20 |

「예약 현황」 표는 날짜 · 매장 · 상품으로 묶어 더하므로(`reservations/status.py:25-39`) 20 > 12를 「한도 초과」로 보여 준다. 표는 맞고 접수 판단만 틀렸다.

1단계 재현 표의 다섯 경우도 모두 이 코드로 설명된다: 10+3 접수(already 0), 10+2 접수, 다른 날 10 뒤 10 접수.

## 한 원인인가

아니다.

- 비교하는 값이 다르다: A는 요일 번호(`:51`), B는 DB 조회 조건(`:66`). 서로의 결과를 쓰지 않는다.
- B는 화~토에서 재현한다. 이 요일은 `%w`가 2~6이라 본점(0)의 A에 걸리지 않는데도 20개가 받아진다.
- A의 두 경우는 그날 예약이 없어도 나오므로 합계 조회와 무관하다.
- 한쪽만 고치면 다른 쪽은 남는다. 공통점은 같은 함수에 있다는 것뿐이다.

## 고칠 방법 비교

| | 방법 1 (추천): 두 조건만 고침 | 방법 2: 판단을 모델 · 집계 함수로 옮김 |
|---|---|---|
| 바꾸는 것 | `:51`을 `pickup_date.weekday() == setting.closed_weekday`, `:66`을 `pickup_at__date=pickup_date` | `PickupSetting`에 휴무 판단 메서드, `status.py`에 하루 합계 함수를 두고 뷰가 호출 |
| 파일 | 1개 (`views.py`) | 3개 (`views.py` · `models.py` · `status.py`) |
| 화면 결과 | 요청의 세 경우가 규칙대로(계산값, 수정 후 측정 전) | 같음 |
| 위험 | `__date`는 현재 시간대(`TIME_ZONE="Asia/Seoul"`, `bakery/settings.py:59-61`) 기준. 코드에서 시간대를 바꾸는 곳은 검색되지 않음. UTC 날짜로 직접 자르면 안 됨 | 「예약 현황」 표까지 영향, 바꾸는 범위 증가 |

추천은 방법 1이다(바꾸는 파일이 적고 판단 순서 · 문구 · 숫자 · 저장이 그대로). `closed_weekday` 저장 값을 `%w` 체계로 바꾸는 길은 seed · 데이터 · 라벨(`models.py:18`)까지 바꿔야 해서 뺐다.

방법 1은 `harness/problems/p3_pickup.py`의 뮤테이션이 찾는 줄(2시간 · 마감 · 7일 · 10개 · `already + quantity > daily_limit` · 알림)을 건드리지 않는다.

### 한계

- 이미 저장된 잘못된 예약(월요일 · 한도 초과)은 남는다.
- 합계 확인과 저장이 한 트랜잭션으로 묶여 있지 않아(`views.py:65-78`) 동시 요청이면 한도를 넘을 수 있다(추측, 재현하지 않음. 요청 범위 밖).

## 범위

- 수정 파일: `reservations/views.py` — `reservation_new`를 쓰는 곳은 `reservations/urls.py:8` 한 곳.
- 건드리지 않을 파일
  - `reservations/status.py`: `daily_status`는 `views.py:26 · 38 · 74 · 84`에서만 쓰고 이미 날짜별로 더한다.
  - `reservations/models.py`: `closed_weekday` 정의(0=월)와 `label`이 규칙과 맞다.
  - `reservations/urls.py` · `reservations/seeding.py` · `templates/` · `bakery/` · `catalog/`: 판단에 관여하는 코드가 없다.
- 함께 영향받는 화면: 다른 화면은 없다. 같은 화면의 「예약 현황」 표는 저장되는 예약이 달라지는 만큼만 내용이 달라진다.
- 지킬 기능 후보: OK, RP2, RP3, RP4, RP5, RP6, PRIO, 「예약 현황」 표

## 확인하지 못한 것

- 이 분석에서는 명령과 테스트를 돌리지 않았다. 코드를 읽어 계산한 값을 1단계 측정값과 맞췄다.
- 수정 후 결과는 계산만 했고 측정하지 않았다.
