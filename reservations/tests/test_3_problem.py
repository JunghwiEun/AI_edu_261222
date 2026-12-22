"""문제 3 재현 테스트 — 받으면 안 되는 픽업 예약이 들어온다(검증 기준 「재현 테스트」). 고치기 전에는 실패가 정상이다.

지금 시각은 2026-12-01(화) 14:00으로 고정한다. 맞는 값은 업무 규칙(docs/rules-3.md)으로 정했다.
"""

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity, Reservation
from reservations.tests.flow import frozen_now, make_pickup_store, reserve, saved_counts

NOW = "2026-12-01 14:00"
DONE = "예약 완료"
MSG_MONDAY = "선택한 날(월요일)은 본점 휴무일입니다."
MSG_SUNDAY = "선택한 날(일요일)은 강남점 휴무일입니다."
MSG_OVER = "선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 2개)."


class PickupProblemTest(TestCase):
    def setUp(self):
        self.enterContext(frozen_now(NOW))
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)
        self.bread = make_product("호두 깜빠뉴", make_category(), slug="walnut-campagne")
        DailyCapacity.objects.create(store=self.store, product=self.bread, daily_limit=12)

    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-001
    def test_c1_closed_weekday(self):
        gangnam = make_pickup_store("강남점", closed_weekday=6)  # Given: 일요일 휴무
        rows = [
            (self.store, "2026-12-07", "11:00", MSG_MONDAY),
            (self.store, "2026-12-06", "11:00", DONE),
            (self.store, "2026-12-07", "07:00", MSG_MONDAY),  # 휴무 안내가 영업시간 안내보다 먼저(제약 1)
            (gangnam, "2026-12-06", "11:00", MSG_SUNDAY),
            (gangnam, "2026-12-05", "11:00", DONE),
        ]
        for store, date, time, expected in rows:
            with self.subTest(store=store.name, date=date, time=time):
                Reservation.objects.all().delete()
                result = reserve(self.client, store, self.bread.slug, 2, date, time)  # When
                saved = int(expected == DONE)  # Then
                shown = DONE if result["ok"] else result["message"]
                counts = {"reservations": saved, "notifications": saved}
                self.assertEqual((shown, saved_counts()), (expected, counts), f"{store.name} {date} {time} → 화면 「{result['message']}」")

    # 기능: 하루 한도는 시각이 달라도 그날 합계로 센다 (C2) · F-PICKUP-009 · T-PICKUP-009-REG-001
    def test_c2_daily_limit_across_times(self):
        rows = [  # Given: (먼저 있던 10개의 시각, 12:00에 넣는 수량, 정답)
            ("11:00", 3, MSG_OVER),
            ("11:00", 2, DONE),
            ("08:00", 3, MSG_OVER),  # 서울 08:00은 UTC로 전날이다 — 날짜는 서울 시각으로 센다
        ]
        for prior_time, quantity, expected in rows:
            with self.subTest(prior_time=prior_time, quantity=quantity):
                Reservation.objects.all().delete()
                reserve(self.client, self.store, self.bread.slug, 10, "2026-12-02", prior_time)
                self.assertEqual(saved_counts()["reservations"], 1, "먼저 있던 예약을 넣지 못했다")
                result = reserve(self.client, self.store, self.bread.slug, quantity, "2026-12-02", "12:00")  # When
                saved = 1 + (expected == DONE)  # Then
                shown = DONE if result["ok"] else result["message"]
                counts = {"reservations": saved, "notifications": saved}
                self.assertEqual((shown, saved_counts()), (expected, counts), f"{prior_time}에 10개 뒤 12:00에 {quantity}개 → 화면 「{result['message']}」")
