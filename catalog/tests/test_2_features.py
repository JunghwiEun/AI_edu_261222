"""문제 2 회귀 테스트 — 회원가에서 고치기 전후에 그대로여야 하는 기능 (harness/CONTRACT-2.md).

맞다고 보는 값은 업무 규칙(docs/rules-2.md)으로 계산한 값이다. 화면 글자와 저장된 수로만 확인한다.
할인율은 10%로 고정한다(운영팀이 설정을 바꿔도 이 테스트의 정답은 그대로여야 한다).
골드 4,350원의 장바구니 금액은 지금 틀린 알려진 버그라서 재현 테스트(C1)가 맡는다.
"""

from django.test import TestCase, override_settings

from catalog.models import Order, OrderLine
from catalog.tests.factories import make_category, make_product
from catalog.tests.pages import read_rows
from catalog.tests.pricing_flow import _rows, _text, screen_prices, set_tier

BANNER = "골드 회원 10% 할인"


@override_settings(MEMBER_DISCOUNT_RATES={"basic": 0, "gold": 10})
class MemberPriceTest(TestCase):
    def setUp(self):
        self.cake = make_category()

    def product(self, price):
        return make_product(f"{price}원 빵", self.cake, price=price)

    def page(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, f"{url} 응답 코드 {response.status_code}")
        return response.content.decode("utf-8")

    # 기능: 일반 등급에는 모든 화면에서 정가가 보인다 (P1) · F-PRICING-001 · T-PRICING-001-FUNC-001
    def test_p1_basic_tier_sees_list_price(self):
        cases = [  # Given
            (4350, "basic", 2, {"list": "4,350원", "detail": "4,350원", "cart_unit": "4,350원", "order_unit": "4,350원"}),
            (4350, "gold", 2, {"list": "3,910원", "detail": "3,910원", "order_unit": "3,910원"}),
            (2995, "basic", 3, {"list": "2,995원", "detail": "2,995원", "cart_unit": "2,995원", "cart_line": "8,985원",
                                "cart_total": "8,985원", "order_unit": "2,995원", "order_total": "8,985원", "banner": ""}),
        ]
        for price, tier, quantity, expected in cases:
            with self.subTest(price=price, tier=tier):
                product = self.product(price)
                seen = screen_prices(self.client, product.slug, quantity=quantity, tier=tier)  # When
                self.assertEqual({key: seen[key] for key in expected}, expected)  # Then

    # 기능: 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다 (P2) · F-PRICING-002 · T-PRICING-002-FUNC-001
    def test_p2_gold_member_price(self):
        for price, expected in [(4350, "3,910원"), (5000, "4,500원")]:  # Given
            with self.subTest(price=price):
                product = self.product(price)
                seen = screen_prices(self.client, product.slug, tier="gold")  # When
                self.assertEqual((seen["list"], seen["detail"], seen["order_unit"]), (expected,) * 3)  # Then

    # 기능: 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다 (P2) · F-PRICING-002 · T-PRICING-002-FUNC-002
    def test_p2_gold_cart_unit_price(self):
        for price, expected in [(5000, "4,500원"), (2990, "2,690원")]:  # Given
            with self.subTest(price=price):
                product = self.product(price)
                seen = screen_prices(self.client, product.slug, tier="gold")  # When
                self.assertEqual(seen["cart_unit"], expected)  # Then

    # 기능: 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다 (P3) · F-PRICING-003 · T-PRICING-003-FUNC-001
    def test_p3_order_line_and_total(self):
        cases = [  # Given
            ([(4350, 2)], ["7,820원"], "7,820원"),
            ([(4350, 2), (5000, 1)], ["7,820원", "4,500원"], "12,320원"),
        ]
        for items, lines, total in cases:
            with self.subTest(items=items):
                set_tier(self.client, "gold")
                for price, quantity in items:
                    self.client.post(f"/cart/add/{self.product(price).slug}/", {"quantity": quantity})
                page = self.client.post("/order/", follow=True).content.decode("utf-8")  # When
                self.assertEqual([row["line_total"] for row in _rows(page, "data-line")], lines)  # Then
                self.assertEqual(_text(page, "order-total"), total)

    # 기능: 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다 (P3) · F-PRICING-003 · T-PRICING-003-FUNC-002
    def test_p3_cart_line_and_total(self):
        set_tier(self.client, "basic")  # Given
        for price, quantity in [(4350, 2), (5000, 1)]:
            self.client.post(f"/cart/add/{self.product(price).slug}/", {"quantity": quantity})
        page = self.page("/cart/")  # When
        self.assertEqual([row["line_total"] for row in _rows(page, "data-line")], ["8,700원", "5,000원"])  # Then
        self.assertEqual(_text(page, "cart-total"), "13,700원")

    # 기능: 헤더 배너의 할인율은 실제로 적용하는 할인율과 같다 (P4) · F-PRICING-004 · T-PRICING-004-FUNC-001
    def test_p4_banner_shows_applied_rate(self):
        product = self.product(4350)  # Given
        seen = screen_prices(self.client, product.slug, tier="gold")  # When
        self.assertEqual((seen["banner"], seen["order_unit"]), (BANNER, "3,910원"))  # Then
        order = Order.objects.get()
        for url in ["/", "/products/", f"/products/{product.slug}/", "/cart/", f"/order/{order.id}/",
                    "/reservations/new/"]:
            with self.subTest(url=url):
                self.assertEqual(_text(self.page(url), "member-banner"), BANNER)

    # 기능: 주문에는 주문할 때의 단가와 금액이 저장되고, 주문 완료 화면은 그 값을 그대로 보여 준다 (P5) · F-PRICING-009 · T-PRICING-009-FUNC-001
    def test_p5_order_keeps_price_at_order_time(self):
        for tier, unit, total in [("gold", 3910, 7820), ("basic", 4350, 8700)]:  # Given
            with self.subTest(tier=tier):
                product = self.product(4350)
                screen_prices(self.client, product.slug, quantity=2, tier=tier)  # When
                line = OrderLine.objects.get(product=product)
                set_tier(self.client, "basic" if tier == "gold" else "gold")
                page = self.page(f"/order/{line.order_id}/")
                self.assertEqual((line.unit_price, line.line_total, line.order.total), (unit, total, total))  # Then
                self.assertEqual(_rows(page, "data-line")[0]["unit_price"], f"{unit:,}원")
                self.assertEqual(_text(page, "order-total"), f"{total:,}원")

    # 기능: 회원가 칸과 할인 배너는 골드 등급에만 보이고, 일반 등급에는 없다 (P6) · F-PRICING-010 · T-PRICING-010-FUNC-001
    def test_p6_member_price_and_banner_only_for_gold(self):
        product = self.product(5000)  # Given
        for tier, price, banner in [("basic", None, ""), ("gold", "4,500원", BANNER)]:
            with self.subTest(tier=tier):
                set_tier(self.client, tier)
                listing = self.page("/products/")  # When
                detail = self.page(f"/products/{product.slug}/")
                self.assertEqual(read_rows(listing)[0].get("member_price"), price)  # Then
                self.assertEqual(_text(detail, "member-price"), price or "")
                self.assertEqual((_text(listing, "member-banner"), _text(detail, "member-banner")), (banner, banner))

    # 기능: 머리글에는 선택한 등급과 장바구니에 담은 개수가 보인다 (P7) · F-COMMON-001 · T-COMMON-001-FUNC-001
    def test_p7_header_shows_tier_and_cart_count(self):
        for tier, quantities, count in [("basic", [], "장바구니 (0)"), ("gold", [2, 1], "장바구니 (3)")]:  # Given
            with self.subTest(tier=tier):
                set_tier(self.client, tier)
                for quantity in quantities:
                    self.client.post(f"/cart/add/{self.product(5000).slug}/", {"quantity": quantity})
                page = self.page("/")  # When
                self.assertRegex(page, rf'<option value="{tier}"\s+selected')  # Then
                self.assertEqual(_text(page, "nav-cart"), count)
