# 문제 1 원인 분석 — 상품 목록이 점점 느려진다

코드는 고치지 않았다. 고친 뒤의 쿼리 수는 코드를 읽고 계산한 값이며 아직 재지 않았다.

## 1. 요청을 따라가기: 주소 → 뷰 → 템플릿 → 모델

1. 주소: `/products/` → `views.product_list` (`catalog/urls.py:9`)
2. 뷰: 판매 중 상품을 `category__display_order`, `name` 순으로 고른다. 함께 가져오는 것은 없다 (`catalog/views.py:29`). `?category=`가 있으면 종류를 한 번 조회한다 (`catalog/views.py:33`). 종류 필터는 `category_nav()` 1번이다 (`catalog/views.py:9-13`, `:37`).
3. 템플릿: 상품 줄마다 연결된 데이터를 읽는다 (`templates/catalog/product_list.html:17-28`).
4. 모델: 속성을 부를 때마다 새 쿼리를 만든다 (`catalog/models.py:51-72`).

## 2. 왜 느린가 (N+1 쿼리)

상품 한 줄이 내는 쿼리:

| 화면의 칸 | 부르는 곳 | 쿼리가 나가는 곳 | 쿼리 수 |
|---|---|---|---|
| 종류 | `product_list.html:20` `product.category.name` | 외래 키를 그때 읽는다 (`views.py:29`에 `select_related` 없음) | 1 |
| 주요 재료 | `product_list.html:23` `ingredient_names` | `models.py:54` `ingredients.order_by("name")` | 1 |
| 재고 | `product_list.html:24` `stock_total` | `models.py:62` `aggregate` | 1 |
| 평균 별점 | `product_list.html:27` `rating_summary` **두 번**(class 판단 · 글자) | `models.py:68` `aggregate` | 2 |
| 합계 | | | 5 |

고정 쿼리: 상품 목록 1번 + `category_nav` 1번, 종류를 고르면 종류 조회 1번 추가.
정가 · 상품명 · 링크 · 회원가 칸은 쿼리를 내지 않는다 (`catalog/templatetags/member.py:14-18`).

### 측정값과 맞춰 보기

| 화면 | 식 | 계산 | 측정 (`measure.py 1 --label repro`) |
|---|---|---|---|
| 케이크 (20개) | 5×20+3 | 103 | 103 |
| 식빵·하드빵 (120개) | 5×120+3 | 603 | 603 |
| 전체 (600개) | 5×600+2 | 3,002 | 3,002 |

세 값이 모두 일치한다. 측정은 세션 없이 했다. 등급을 고른 브라우저에서는 세션 조회가 더 나갈 수 있다(추측).

## 3. 고치는 방법 두 가지

공통: `catalog/models.py`에 목록용 조회(queryset 메서드)를 두고 `catalog/views.py`의 `product_list`가 그것을 쓴다. 종류는 `select_related("category")`로 함께 가져온다. 템플릿은 바꾸지 않는다. 휴업 매장 · 숨김 리뷰를 거르는 조건은 규칙이 있는 `models.py`에 둔다.

| | 방법 1: 미리 가져와 Python에서 계산 (추천) | 방법 2: DB에서 집계 |
|---|---|---|
| 하는 일 | `prefetch_related`로 재료(가나다순) · 영업 매장 재고 · 보이는 리뷰를 `to_attr`에 담고, 속성은 담긴 값이 있으면 그것으로 계산 | 재고 합 · 별점 합 · 리뷰 수를 서브쿼리 `annotate`로 붙이고, 재료만 prefetch |
| 바꾸는 파일 | 2개 | 2개 |
| 쿼리 수(계산) | 전체 5 · 종류 6 | 전체 3 · 종류 4 |
| 읽어 오는 행 | 재고 · 리뷰 행을 모두 읽는다(seed 기준 상품당 재고 3~6행, 리뷰 0~6행) | 상품 · 재료 행만 |
| 화면 값이 바뀔 위험 | 낮음: 계산식(R3~R5)을 그대로 쓴다 | 중간: 두 관계를 한 번에 JOIN하면 재고 합이 부풀려진다. 서브쿼리를 써야 한다 |

두 방법 모두 G1 조건(상품 수와 무관, 8개 이하)을 만족할 것으로 계산된다.

**추천: 방법 1.** 파일 수는 같고, 지금의 계산식을 그대로 써서 화면 값이 바뀔 위험이 작다. 상품당 리뷰가 크게 늘면 방법 2가 낫다.

지킬 것:
- 속성은 미리 담은 값이 없으면 지금처럼 쿼리한다. 상품 상세(`shop_views.py:15`)는 미리 담지 않고 `rating_summary`를 쓴다.
- 담은 값이 빈 목록인 것(품절 · 리뷰 없음)과 담지 않은 것을 구분한다.
- 저장해 두었다 다시 쓰는 캐시는 쓰지 않는다(제약 2, R7).

## 4. 한계: 시간은 여전히 상품 수에 따라 는다

쿼리 수는 상품 수와 무관해지지만, 제약 1(한 화면에 모두)이 있어 600줄을 만드는 시간은 남는다. 요청서의 완료 조건 「상품이 늘어도 시간이 함께 늘지 않는다」를 글자 그대로는 만족할 수 없고, 늘어나는 폭이 줄어든다. 얼마나 줄지는 고친 뒤 재야 안다.

## 5. 범위

- 수정 파일: `catalog/models.py` · `catalog/views.py`
- 건드리지 않을 파일: `templates/`, `catalog/shop_views.py`, `catalog/templatetags/`, `catalog/context_processors.py`, `reservations/`, `bakery/`, seed, 테스트 · 검증 도구
- 함께 영향받는 화면: 상품 상세 `/products/<slug>/`의 리뷰 제목 옆 별점 (`templates/catalog/product_detail.html:21`)
- 영향 없음: 홈(`category_nav`를 바꾸지 않음), 장바구니 · 주문(위 속성을 쓰지 않음)

### 수정 파일의 근거: 쓰는 곳 검색 결과

검색 1 `ingredient_names|stock_total|rating_summary|product_list` (`**/*.{py,html}`, `harness/` 결과는 검사 도구라 뺌)

| 이름 | 정의 | 쓰는 곳 |
|---|---|---|
| `ingredient_names` | `catalog/models.py:52` | `product_list.html:23` |
| `stock_total` | `catalog/models.py:60` | `product_list.html:24` |
| `rating_summary` | `catalog/models.py:66` | `product_list.html:27`(두 번), `product_detail.html:21` |
| `product_list` 뷰 | `catalog/views.py:27` | `catalog/urls.py:9` |
| `product_list.html` | | `catalog/views.py:40` |

나머지 `product_list` 결과는 화면 링크(`base.html:54`, `home.html:11 · 13`, `order_complete.html:20`, `product_detail.html:5`, `product_list.html:7 · 9`)와 `bakery/diagnostics.py:7`의 설명 글이다.

검색 2 `Product.objects`, `Product` import (`catalog` · `reservations` · `bakery`의 `.py`): `views.py:18 · 29`, `shop_views.py:62 · 82`, `reservations/views.py:21 · 32`, `seeding.py` 두 곳, `factories.py`, `flow.py`. 상품 상세는 `shop_views.py:15`의 `get_object_or_404(Product, …)`로 가져온다. 목록 화면을 만드는 것은 `views.py:29`뿐이다.

검색은 이름이 글자 그대로 나오는 곳만 찾는다.

## 6. 지킬 기능 후보

| 기능 | 번호 | `notes/keep-1.md` |
|---|---|---|
| 판매 중인 상품만 보인다 | R1 | 없음 |
| 종류 순서, 상품명 가나다순 | R2 | 없음 |
| 재료 3개까지, 나머지 「외 N개」 | R3 | 없음 |
| 영업 매장 재고 합, 0이면 「품절」 | R4 | 「품절」만 있음(휴업 매장 제외는 없음) |
| 목록 별점(숨김 제외, 반올림, 「리뷰 없음」) | R5 | 없음 |
| 상품명 → 상세 화면 | R6 | 없음 |
| 변경이 다음 요청에 바로 보인다 | R7 | 없음 |
| 상세 화면의 별점 | 새 기능(R5와 같은 계산) | 없음 |
| 종류를 고르면 그 종류만 보이고, 제목의 「N개」가 줄 수와 같다 | 새 기능 | 없음 |
| 골드 회원에게 회원가 칸이 보인다 | 새 기능 | 없음 |
