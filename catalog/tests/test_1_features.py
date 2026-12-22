"""문제 1 회귀 테스트 — 상품 목록에서 고치기 전후에 그대로여야 하는 기능 (harness/CONTRACT-1.md).

맞다고 보는 값은 업무 규칙(docs/rules-1.md)으로 계산한 값이다. 화면에 보이는 글자로만 확인한다.
"""

import re

from django.test import TestCase

from catalog.models import Review, Stock
from catalog.tests.factories import make_category, make_product, make_store
from catalog.tests.pages import by_name, names, read_rows

DETAIL_RATING = re.compile(r"<h2>리뷰\s*<span[^>]*>(.*?)</span>", re.S)
ROW_COUNT = re.compile(r'id="row-count">(.*?)</span>', re.S)


class ProductScreenTest(TestCase):
    def setUp(self):
        self.cake = make_category("케이크", "cake", display_order=1)

    def page(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, f"{url} 응답 코드 {response.status_code}")
        return response.content.decode("utf-8")

    def rows(self, url="/products/"):
        return read_rows(self.page(url))

    def title_count(self, url):
        return ROW_COUNT.search(self.page(url)).group(1).strip()

    def detail_rating(self, product):
        found = DETAIL_RATING.search(self.page(f"/products/{product.slug}/"))
        self.assertIsNotNone(found, f"{product.name} 상세 화면에 리뷰 별점이 없다")
        return " ".join(found.group(1).split())

    def make_rating_products(self):
        """별점 경우를 모두 만든다. {상품: 규칙으로 계산한 글자}"""
        cases = [
            # (4+4+5+4) / 4 = 4.25 -> 4.3 (숨김 1점은 뺀다)
            ("반올림 올림", [4, 4, 5, 4, (1, True)], "4.3 (4)"),
            # (4*19 + 5*6) / 25 = 106 / 25 = 4.24 -> 4.2
            ("반올림 내림", [4] * 19 + [5] * 6, "4.2 (25)"),
            ("리뷰 영개", [], "리뷰 없음"),
            ("숨김 리뷰만", [(5, True), (1, True)], "리뷰 없음"),
            ("리뷰 한개", [5], "5.0 (1)"),
        ]
        return {make_product(name, self.cake, reviews=reviews): expected for name, reviews, expected in cases}

    # 판매 중인 상품만 목록에 보인다 · F-CATALOG-001 · T-CATALOG-001-FUNC-001
    def test_r1_active_products_only(self):
        for name in ["가 빵", "나 빵", "다 빵", "라 빵", "마 빵"]:
            make_product(name, self.cake)
        make_product("중지 빵", self.cake, is_active=False)
        self.assertEqual(names(self.rows()), ["가 빵", "나 빵", "다 빵", "라 빵", "마 빵"])
        self.assertEqual(names(self.rows("/products/?category=cake")), ["가 빵", "나 빵", "다 빵", "라 빵", "마 빵"])

    # 종류 순서대로, 같은 종류 안에서는 상품명 가나다순으로 나열한다 · F-CATALOG-002 · T-CATALOG-002-FUNC-001
    def test_r2_category_order_then_name(self):
        # 등록 순서, 종류 이름순, 상품 이름순이 모두 화면 순서와 다르다
        bread = make_category("식빵", "bread", display_order=2)
        make_product("우유 식빵", bread)
        make_product("호두 롤", self.cake)
        make_product("곡물 식빵", bread)
        make_product("녹차 롤", self.cake)
        self.assertEqual(
            [(row["name"], row["category"]) for row in self.rows()],
            [("녹차 롤", "케이크"), ("호두 롤", "케이크"), ("곡물 식빵", "식빵"), ("우유 식빵", "식빵")],
        )

    # 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다 · F-CATALOG-003 · T-CATALOG-003-FUNC-001
    def test_r3_three_ingredients_all_shown(self):
        make_product("재료 셋", self.cake, ingredients=["호두", "버터", "밀가루"])
        self.assertEqual(self.rows()[0]["ingredients"], "밀가루, 버터, 호두")

    # 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다 · F-CATALOG-003 · T-CATALOG-003-FUNC-002
    def test_r3_more_than_three_are_cut(self):
        make_product("재료 넷", self.cake, ingredients=["호두", "설탕", "버터", "밀가루"])
        make_product("재료 다섯", self.cake, ingredients=["호두", "버터", "밀가루", "설탕", "달걀"])
        rows = by_name(self.rows())
        self.assertEqual(rows["재료 넷"]["ingredients"], "밀가루, 버터, 설탕 외 1개")
        self.assertEqual(rows["재료 다섯"]["ingredients"], "달걀, 밀가루, 버터 외 2개")

    # 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다 · F-CATALOG-004 · T-CATALOG-004-FUNC-001
    def test_r4_zero_is_sold_out_one_is_counted(self):
        store = make_store("본점")
        make_product("재고 영개", self.cake, stocks=[(store, 0)])
        make_product("재고 한개", self.cake, stocks=[(store, 1)])
        make_product("재고 행 없음", self.cake)
        rows = by_name(self.rows())
        self.assertEqual(rows["재고 영개"]["stock"], "품절")
        self.assertEqual(rows["재고 한개"]["stock"], "1개")
        self.assertEqual(rows["재고 행 없음"]["stock"], "품절")

    # 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다 · F-CATALOG-004 · T-CATALOG-004-FUNC-002
    def test_r4_only_open_stores(self):
        main, gangnam = make_store("본점"), make_store("강남점")
        closed = make_store("수원점", is_open=False)
        # 리뷰를 함께 둔다: 재고와 리뷰를 한 번에 묶어 더하면 합계가 부풀려진다
        make_product("영업 합산", self.cake, stocks=[(main, 3), (gangnam, 4), (closed, 10)], reviews=[4, 5, 3])
        make_product("휴업만", self.cake, stocks=[(closed, 5)])
        rows = by_name(self.rows())
        self.assertEqual(rows["영업 합산"]["stock"], "7개")
        self.assertEqual(rows["휴업만"]["stock"], "품절")

    # 별점은 숨김 리뷰를 뺀 평균과 리뷰 수로 보이고, 없으면 「리뷰 없음」이다 · F-CATALOG-005 · T-CATALOG-005-FUNC-001
    def test_r5_rating_rounding_and_hidden(self):
        expected = {product.name: rating for product, rating in self.make_rating_products().items()}
        self.assertEqual({row["name"]: row["rating"] for row in self.rows()}, expected)

    # 상품 상세의 별점도 목록과 같게 보인다 · F-CATALOG-008 · T-CATALOG-008-FUNC-001
    def test_c1_detail_rating(self):
        expected = self.make_rating_products()
        listed = by_name(self.rows())
        for product, rating in expected.items():
            self.assertEqual(self.detail_rating(product), rating, f"{product.name} 상세 별점")
            self.assertEqual(listed[product.name]["rating"], rating, f"{product.name} 목록 별점")

    # 상품명을 누르면 그 상품의 상세 화면으로 간다 · F-CATALOG-006 · T-CATALOG-006-FUNC-001
    def test_r6_name_links_to_detail(self):
        bread = make_category("식빵", "bread", display_order=2)
        products = [
            make_product("우유 식빵", bread, slug="bread-001"),
            make_product("호두 롤", self.cake, slug="cake-002"),
            make_product("녹차 롤", self.cake, slug="cake-001"),
        ]
        rows = by_name(self.rows())
        for product in products:
            href = rows[product.name]["href"]
            self.assertEqual(href, f"/products/{product.slug}/")
            self.assertIn(f'<h1 id="product-name">{product.name}</h1>', self.page(href))

    # 재고 · 리뷰를 바꾸면 다음 요청에 바로 보인다 · F-CATALOG-007 · T-CATALOG-007-FUNC-001
    def test_r7_changes_show_on_next_request(self):
        main, gangnam = make_store("본점"), make_store("강남점")
        product = make_product("바뀌는 빵", self.cake, stocks=[(main, 3), (gangnam, 4)])

        before = self.rows()[0]
        self.assertEqual((before["stock"], before["rating"]), ("7개", "리뷰 없음"))
        self.assertEqual(self.detail_rating(product), "리뷰 없음")

        Stock.objects.filter(product=product, store=main).update(quantity=8)
        review = Review.objects.create(product=product, rating=5)
        after = self.rows()[0]
        self.assertEqual((after["stock"], after["rating"]), ("12개", "5.0 (1)"))
        self.assertEqual(self.detail_rating(product), "5.0 (1)")

        Stock.objects.filter(product=product).update(quantity=0)
        Review.objects.filter(pk=review.pk).update(is_hidden=True)
        last = self.rows()[0]
        self.assertEqual((last["stock"], last["rating"]), ("품절", "리뷰 없음"))

    # 종류를 고르면 그 종류만 보이고, 제목의 「N개」가 줄 수와 같다 · F-CATALOG-009 · T-CATALOG-009-FUNC-001
    def test_c2_category_filter_and_count(self):
        bread = make_category("식빵", "bread", display_order=2)
        for name in ["녹차 롤", "호두 롤"]:
            make_product(name, self.cake)
        make_product("중지 롤", self.cake, is_active=False)
        for name in ["곡물 식빵", "밤 식빵", "우유 식빵"]:
            make_product(name, bread)

        self.assertEqual(names(self.rows("/products/?category=cake")), ["녹차 롤", "호두 롤"])
        self.assertEqual(self.title_count("/products/?category=cake"), "2개")
        self.assertEqual(len(self.rows()), 5)
        self.assertEqual(self.title_count("/products/"), "5개")

    # 골드 회원에게 회원가 칸이 보인다 · F-PRICING-008 · T-PRICING-008-FUNC-001
    def test_c3_gold_member_price_column(self):
        make_product("사천원 빵", self.cake, price=4000)
        self.assertNotIn("member_price", self.rows()[0])

        self.client.post("/member/tier/", {"tier": "gold"})
        row = self.rows()[0]
        self.assertEqual((row["price"], row.get("member_price")), ("4,000원", "3,600원"))
