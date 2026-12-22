"""reservations 테스트의 ID 검사 (공통 로직: catalog/tests/ids.py)."""

from catalog.tests import ids


class ReservationIdTest(ids.IdCheck):
    app = "reservations"
