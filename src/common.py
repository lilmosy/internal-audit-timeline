"""공통 상수와 날짜 도구."""
from datetime import date, timedelta

LIMIT = 2_000_000            # 거래처별 월 200만 원 이하 영업지원팀 전결 (회사 규정)
START_DATE = "2026-07-01"    # 기준일 (수)
A1_DATE = "1900-01-01"       # [가정 A1] "1월 이전부터" 를 뜻하는 내부 값
ITEMS = ("대표자", "주소", "계좌")

CURRENT_CYCLE = "2026-06"
PAY_DATE = {"2026-06": "2026-07-06", "2026-07": "2026-08-05"}   # [가정 A5]
NEXT_CYCLE = {"2026-06": "2026-07"}


def d(s):
    return date.fromisoformat(s)


def next_business_day(s):
    x = d(s) + timedelta(days=1)
    while x.weekday() >= 5:
        x += timedelta(days=1)
    return x.isoformat()


def business_days_between(a, b):
    """a 다음 날부터 b까지 영업일 수 (D-n 표시용)."""
    n, x = 0, d(a)
    while x < d(b):
        x += timedelta(days=1)
        if x.weekday() < 5:
            n += 1
    return n


def fmt_date(s):
    if s is None:
        return "모름"
    if s == A1_DATE:
        return "1월 이전 [가정 A1]"
    x = d(s)
    return f"{x.month}/{x.day}"


def won(n):
    return f"{n:,}"


def man(n):
    return f"{n / 10000:,.1f}만"
