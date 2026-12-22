# 문제 2 원인 분석 — 골드 회원 금액이 화면마다 다르다

## 원인

회원가 계산이 네 곳에 따로 있고, 배너는 할인율을 글자로 적는다.

| 화면 | 코드 | 방식 | 4,350원, 10% | 15%로 바꾸면 |
|---|---|---|---|---|
| 목록 | `catalog/templatetags/member.py:16-18` | 설정 읽기 + 10원 미만 버림 | 3,910 | 3,690 (따름) |
| 상세 | `catalog/shop_views.py:17-19` | 설정 읽기 + 10원 미만 버림 | 3,910 | 3,690 (따름) |
| 장바구니 | `catalog/shop_views.py:68-70` | `0.9` + 10원 단위 **반올림** | **3,920** | 3,920 (안 따름) |
| 주문 | `catalog/shop_views.py:91-92` | `0.9` + 10원 미만 버림 | 3,910 | 3,910 (안 따름) |
| 배너 | `templates/partials/header_extra.html:11` | 「10%」 글자 | 10% | 10% (안 따름) |

## 계산식 (원인의 기준: 3,910원과 3,920원)

- 상세: `4350 * (100 - 10) // 100 = 3915` → `3915 - 3915 % 10 = 3910` → **3,910원**
- 장바구니: `Decimal(4350 * 0.9) = 3915` → `.quantize(Decimal("1E1"), rounding=ROUND_HALF_UP) = 3920` → **3,920원**
- 2개: 장바구니 3,920 × 2 = 7,840원. 주문은 `int(4350 * 0.9) // 10 * 10 = 3910`, × 2 = 7,820원.
- 1단계 측정값(장바구니 3,920 / 7,840, 상세 3,910, 주문 7,820)과 모두 맞는다.
- 업무 규칙 P2로는 3,910원이므로 틀린 쪽은 장바구니다. 할인가의 끝수가 5원 이상인 정가에서는 장바구니만 10원 비싸다.

## 방법 비교

| 항목 | A. `catalog/templatetags/member.py`로 모으기 (추천) | B. 새 모듈 `catalog/pricing.py` |
|---|---|---|
| 바꾸는 파일 | 4개: member.py · shop_views.py · context_processors.py · header_extra.html | 5개: A의 4개 + pricing.py |
| 화면 값·동작 | 장바구니 3,920 → 3,910, 나머지는 지금 설정에서 같음 | 같음 |
| 효과(계산값) | 설정 참조 2 → 1, 하드코딩 3 → 0, 설정 반영 화면 2/5 → 5/5 | 같음 |
| 위험 | 뷰가 템플릿 태그 모듈을 import한다(계층이 어색함) | 새 파일이 생겨 매핑·범위 관리 대상이 늘어난다 |

- A를 추천한다. 규칙을 지키는 방법 가운데 바꾸는 파일이 적다.
- 해석 조건: 제약 2의 「화면 코드(뷰·템플릿)」에 템플릿 필터 모듈까지 넣어 읽으면 B를 골라야 한다. 여기서는 넣지 않았다.
- 구현 때 주의: 함수는 **일반 등급이면 정가를 그대로** 돌려줘야 한다(P1). 지금의 `member_price` 식을 일반 등급에 그대로 쓰면 할인율이 0이어도 일의 자리를 버린다. 지금 장바구니·주문은 `else: unit_price = product.price`(`shop_views.py:72, 94`)라 문제가 없다.
- 배너는 context processor가 할인율을 넘기고 템플릿이 `{{ 할인율 }}%`로 적는다. context processor는 `MEMBER_DISCOUNT_RATES`를 직접 읽지 않고 member.py의 함수를 불러야 설정 참조가 1곳이 된다(G2).

## 범위

- 수정 파일: `catalog/templatetags/member.py` · `catalog/shop_views.py` · `catalog/context_processors.py` · `templates/partials/header_extra.html`
- 건드리지 않을 파일: `bakery/settings.py`(제약 3) · `catalog/views.py` · `templates/catalog/*`(받는 값의 이름이 같음) · `catalog/templatetags/bakery_format.py`(제약 4) · `catalog/models.py` · `reservations/` · seed · 검증 도구
- 쓰는 곳
  - `member_price` 필터는 `product_list.html:22`.
  - context processor는 `bakery/settings.py:43`에 등록되어 모든 화면에서 실행된다.
  - 머리글은 `templates/base.html:57`에서 include한다.
  - 저장된 주문 값은 `order_complete.html:12-19`가 그대로 보여 준다. 과거 주문은 다시 계산되지 않는다.
- `reservations/`에서는 금액 계산 코드를 검색으로 찾지 못했다.

## 할인율을 15%로 바꿀 때 지금 코드에서 고칠 곳: 4곳

1. `bakery/settings.py:69` 설정 값(운영팀 몫)
2. `catalog/shop_views.py:70` 장바구니 `0.9`
3. `catalog/shop_views.py:92` 주문 `0.9`
4. `templates/partials/header_extra.html:11` 「10%」

- 주석의 「10%」(`shop_views.py:69`, `:92`)는 동작에 영향이 없지만 낡은 설명이 되므로 함께 지운다(세는 수에는 넣지 않음).
- 장바구니는 `0.85`로 바꿔도 반올림이 남아 3,700원이 되어 규칙값 3,690원과 다르다.
- 고친 뒤에는 1곳(설정)이어야 한다.

## 확인하지 못한 것

- 이 분석에서는 명령을 새로 돌리지 않았다. 화면 값은 1단계 기록(`harness/results/2/measure-repro.json`)이다.
- 일의 자리가 0이 아닌 정가가 seed에 있는지 확인하지 않았다. P1 테스트에 그런 정가를 넣으면 「일반 등급에서 버림」 실수를 잡을 수 있다.
- 검색에 걸리지 않는 동적 연결은 확인할 수 없다.
