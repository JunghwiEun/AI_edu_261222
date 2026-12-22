"""문제 3 회귀 테스트 — 픽업 예약에서 고치기 전후에 그대로여야 하는 기능(검증 기준 「지킬 기능」).

지금 시각은 2026-12-01(화) 14:00으로 고정한다. 맞는 값은 업무 규칙(docs/rules-3.md)으로 정했다.
"""

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity, Reservation
from reservations.tests.flow import frozen_now, make_pickup_store, reserve, saved_counts

NOW = "2026-12-01 14:00"
DONE = "예약 완료"
MSG_QUANTITY = "한 번에 1~10개까지 예약할 수 있습니다."
MSG_RANGE = "픽업은 오늘부터 7일 이내로만 예약할 수 있습니다."
MSG_HOURS = "픽업 시각은 08:00~19:30 사이여야 합니다."
MSG_LEAD = "픽업은 지금부터 2시간 뒤부터 예약할 수 있습니다."
NOTHING = {"reservations": 0, "notifications": 0}
ONE = {"reservations": 1, "notifications": 1}
TWO = {"reservations": 2, "notifications": 2}


class PickupFeatureTest(TestCase):
    def setUp(self):
        self.enterContext(frozen_now(NOW))
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)
        self.category = make_category()
        self.bread = make_product("호두 깜빠뉴", self.category, slug="walnut-campagne")
        DailyCapacity.objects.create(store=self.store, product=self.bread, daily_limit=12)

    # 기능: 규칙을 모두 지킨 예약은 받고, 예약 1건과 매장 알림 1건을 저장한다 (OK) · F-PICKUP-001 · T-PICKUP-001-FUNC-001
    def test_ok_reservation_is_saved_with_notification(self):
        for date, time, quantity in [("2026-12-02", "11:00", 2)]:  # Given
            with self.subTest(date=date, time=time, quantity=quantity):
                result = reserve(self.client, self.store, self.bread.slug, quantity, date, time)  # When
                self.assertRegex(result["message"], r"^예약 완료: 확인 번호 P\d{5}$")  # Then
                self.assertEqual(saved_counts(), ONE)

    # 기능: 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다 (RP2) · F-PICKUP-002 · T-PICKUP-002-FUNC-001
    def test_rp2_pickup_time_within_hours(self):
        rows = [("19:30", DONE, ONE), ("19:31", MSG_HOURS, NOTHING), ("08:00", DONE, ONE), ("07:59", MSG_HOURS, NOTHING)]  # Given
        for time, expected, counts in rows:
            with self.subTest(time=time):
                Reservation.objects.all().delete()
                result = reserve(self.client, self.store, self.bread.slug, 2, "2026-12-02", time)  # When
                shown = DONE if result["ok"] else result["message"]  # Then
                self.assertEqual((shown, saved_counts()), (expected, counts), f"{time} 픽업 → 화면 「{result['message']}」")

    # 기능: 픽업은 지금부터 2시간 뒤부터 받는다 (RP3) · F-PICKUP-003 · T-PICKUP-003-FUNC-001
    def test_rp3_two_hours_lead_time(self):
        rows = [("16:00", DONE, ONE), ("15:59", MSG_LEAD, NOTHING)]  # Given
        for time, expected, counts in rows:
            with self.subTest(time=time):
                Reservation.objects.all().delete()
                result = reserve(self.client, self.store, self.bread.slug, 2, "2026-12-01", time)  # When
                shown = DONE if result["ok"] else result["message"]  # Then
                self.assertEqual((shown, saved_counts()), (expected, counts), f"오늘 {time} 픽업 → 화면 「{result['message']}」")

    # 기능: 픽업 날짜는 오늘부터 7일 이내만 받는다 (RP4) · F-PICKUP-004 · T-PICKUP-004-FUNC-001
    def test_rp4_date_within_seven_days(self):
        rows = [("2026-12-08", DONE, ONE), ("2026-12-09", MSG_RANGE, NOTHING), ("2026-11-30", MSG_RANGE, NOTHING)]  # Given
        for date, expected, counts in rows:
            with self.subTest(date=date):
                Reservation.objects.all().delete()
                result = reserve(self.client, self.store, self.bread.slug, 2, date, "11:00")  # When
                shown = DONE if result["ok"] else result["message"]  # Then
                self.assertEqual((shown, saved_counts()), (expected, counts), f"{date} 픽업 → 화면 「{result['message']}」")

    # 기능: 한 번에 1~10개만 받는다 (RP5) · F-PICKUP-005 · T-PICKUP-005-FUNC-001
    def test_rp5_quantity_one_to_ten(self):
        rows = [(1, DONE, ONE), (0, MSG_QUANTITY, NOTHING), (10, DONE, ONE), (11, MSG_QUANTITY, NOTHING)]  # Given
        for quantity, expected, counts in rows:
            with self.subTest(quantity=quantity):
                Reservation.objects.all().delete()
                result = reserve(self.client, self.store, self.bread.slug, quantity, "2026-12-02", "11:00")  # When
                shown = DONE if result["ok"] else result["message"]  # Then
                self.assertEqual((shown, saved_counts()), (expected, counts), f"{quantity}개 → 화면 「{result['message']}」")

    # 기능: 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다 (RP6) · F-PICKUP-006 · T-PICKUP-006-FUNC-001
    def test_rp6_daily_limit_at_same_time(self):
        other_bread = make_product("우유 식빵", self.category, slug="milk-bread")  # Given: 한도 행이 없어 20개
        other_store = make_pickup_store("강남점", closed_weekday=6)
        over_2 = "선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 2개)."
        over_0 = "선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 0개)."
        here, rye = (self.store, self.bread), (self.store, other_bread)
        rows = [  # (이름, 먼저 있던 예약 [(매장·상품, 날짜, 수량)], 이번 예약 (매장·상품, 수량), 정답) — 시각은 모두 11:00
            ("한도 12, 10 + 2", [(here, "2026-12-02", 10)], (here, 2), DONE),
            ("한도 12, 10 + 3", [(here, "2026-12-02", 10)], (here, 3), over_2),
            ("기본 한도 20, 10 + 10", [(rye, "2026-12-02", 10)], (rye, 10), DONE),
            ("기본 한도 20, 20 + 1", [(rye, "2026-12-02", 10), (rye, "2026-12-02", 10)], (rye, 1), over_0),
            ("다른 날의 예약 10, 10개", [(here, "2026-12-03", 10)], (here, 10), DONE),
            ("다른 상품의 예약 10, 10개", [(rye, "2026-12-02", 10)], (here, 10), DONE),
            ("다른 매장의 예약 10, 10개", [((other_store, self.bread), "2026-12-02", 10)], (here, 10), DONE),
        ]
        for name, priors, ((store, bread), quantity), expected in rows:
            with self.subTest(name):
                Reservation.objects.all().delete()
                for (prior_store, prior_bread), date, prior_quantity in priors:
                    reserve(self.client, prior_store, prior_bread.slug, prior_quantity, date, "11:00")
                self.assertEqual(saved_counts()["reservations"], len(priors), "먼저 있던 예약을 넣지 못했다")
                result = reserve(self.client, store, bread.slug, quantity, "2026-12-02", "11:00")  # When
                saved = len(priors) + (expected == DONE)  # Then
                shown = DONE if result["ok"] else result["message"]
                counts = {"reservations": saved, "notifications": saved}
                self.assertEqual((shown, saved_counts()), (expected, counts), f"{name} → 화면 「{result['message']}」")

    # 기능: 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다 (PRIO) · F-PICKUP-007 · T-PICKUP-007-FUNC-001
    def test_prio_only_highest_message(self):
        rows = [  # Given: (어긴 규칙, 먼저 있던 예약 시각, 수량, 날짜, 시각, 정답)
            ("수량 + 기간", None, 11, "2026-12-09", "11:00", MSG_QUANTITY),
            ("수량 + 휴무", None, 11, "2026-12-07", "11:00", MSG_QUANTITY),
            ("기간 + 휴무", None, 2, "2026-12-14", "11:00", MSG_RANGE),
            ("기간 + 영업시간", None, 2, "2026-12-09", "20:00", MSG_RANGE),
            ("영업시간 + 2시간", None, 2, "2026-12-01", "07:00", MSG_HOURS),
            ("영업시간 + 한도", "11:00", 3, "2026-12-01", "19:45", MSG_HOURS),
            ("2시간 + 한도", "15:00", 3, "2026-12-01", "15:00", MSG_LEAD),
        ]
        for name, prior_time, quantity, date, time, expected in rows:
            with self.subTest(name):
                Reservation.objects.all().delete()
                if prior_time:
                    with frozen_now("2026-12-01 08:00"):  # 그날 아침에 받아 둔 예약 10개(한도 12)
                        reserve(self.client, self.store, self.bread.slug, 10, date, prior_time)
                before = saved_counts()
                self.assertEqual(before["reservations"], 1 if prior_time else 0, "먼저 있던 예약을 넣지 못했다")
                result = reserve(self.client, self.store, self.bread.slug, quantity, date, time)  # When
                self.assertEqual((result["message"], saved_counts()), (expected, before), f"{name} → 화면 「{result['message']}」")  # Then
                self.assertEqual(result["status"], 200)
