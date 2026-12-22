"""회원 등급의 할인율과 회원가를 계산하는 한 곳. 화면 코드는 여기를 부른다.

    {% load member %}
    {{ product.price|member_price:member_tier|won }}
"""

from django import template
from django.conf import settings

register = template.Library()


def discount_rate(tier):
    """회원 등급의 할인율(%). 운영 설정을 읽는 곳은 여기뿐이다."""
    return settings.MEMBER_DISCOUNT_RATES[tier]


@register.filter
def member_price(price, tier):
    """정가와 회원 등급으로 단가(원)를 계산한다. 일반 등급은 정가 그대로다."""
    if tier == "basic":
        return price
    discounted = price * (100 - discount_rate(tier)) // 100
    return discounted - discounted % 10  # 10원 미만 버림
