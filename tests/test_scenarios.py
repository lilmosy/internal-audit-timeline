"""두 회차 시연 시나리오를 사건으로 돌려 숫자를 원본 검산값과 맞춰 본다.

실행: python -m pytest tests  (또는 python tests/test_scenarios.py)
AI는 부르지 않고 data/mock/presets.json 의 대체 응답을 쓴다.
"""
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.load import mock_presets  # noqa: E402
from src.workflow import Engine  # noqa: E402

P = mock_presets()
PSH = ["RB-00054", "RB-00120", "RB-00180"]       # 방가람 6월분
PJH = ["RB-00168", "RB-00198"]                   # 문여울 6월분


class Run:
    def __init__(self):
        self.ev = []

    def add(self, **e):
        self.ev.append(e)
        return Engine(self.ev)


def ok_results(eng, rbs):
    """은행 정상 회신 [모의]: 승인 금액·수취계좌 그대로 (회신값은 업무 로직이 채워 주지 않으므로 명시)."""
    return {rb: {"result": "정상", "amount": eng.items[rb]["amount"], "account": eng.items[rb]["paid"][-1]["account"]} for rb in rbs}


def past_counter(eng):
    return Counter(x["cls"] for x in eng.past if x["cls"] != "대상 아님")


def past_sum(eng, cls):
    return sum(x["amount"] for x in eng.past if x["cls"] == cls)


def test_run1_normal_and_condition_change():
    r = Run()
    eng = r.add(type="intake")
    st = Counter(it["status"] for it in eng.items.values())
    assert st == {"전결 가능": 37, "상신 필요": 3}
    assert sum(it["amount"] for it in eng.items.values() if it["status"] == "전결 가능") == 41_440_821
    assert eng.items["RB-00054"]["group_sum"] == 3_739_064
    assert past_counter(eng) == {"통제 미비 의심": 15}
    assert past_sum(eng, "통제 미비 의심") == 18_639_776

    jeon = [rb for rb, it in eng.items.items() if it["status"] == "전결 가능"]
    eng = r.add(type="approve_batch", rbs=jeon)
    eng = r.add(type="submit", rbs=PSH, memo="상신서")
    eng = r.add(type="exec_approve", req="REQ-1")
    assert all(eng.items[rb]["status"] == "지급 예정" for rb in PSH)

    # 7/2 문여울 입금 [모의]
    eng = r.add(type="advance")
    d = P["deposit"]
    eng = r.add(type="deposit", deposit_id=d["deposit_id"], agency=d["agency"], account=d["account"], amount=d["amount"])
    assert all(eng.items[rb]["status"] == "상신 필요" for rb in PJH)
    assert eng.items["RB-00168"]["group_sum"] == 2_361_955
    assert sum(1 for it in eng.items.values() if it["status"] == "지급 예정") == 38
    assert past_counter(eng) == {"통제 미비 의심": 15, "시점 미확인": 6}

    eng = r.add(type="submit", rbs=PJH, memo="상신서")
    eng = r.add(type="request_explanation", req="REQ-2", letter="요청서")
    assert eng.soms["SOM-1"]["status"] == "소명 대기"

    # 7/3 회신 → 반영
    eng = r.add(type="advance")
    rep = P["replies"]["D-034+D-041"][0]
    eng = r.add(type="reply", som="SOM-1", text=rep["text"], extraction=rep["fallback_extraction"])
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영")
    assert past_counter(eng) == {"통제 미비 의심": 15, "사후 판명": 6}
    assert past_sum(eng, "사후 판명") == 6_659_378
    assert eng.reqs["REQ-2"]["status"] == "임원 결재 대기"

    eng = r.add(type="exec_approve", req="REQ-2")
    hu = [x["rb"] for x in eng.past if x["cls"] == "사후 판명"]
    eng = r.add(type="post_approve", rbs=hu)

    # 7/6 지급 → 은행 정상 → 대사 → 마감
    eng = r.add(type="advance")
    assert eng.today == "2026-07-06"
    ready = [rb for rb, it in eng.items.items() if it["status"] == "지급 예정"]
    assert len(ready) == 40
    eng = r.add(type="pay_execute", rbs=ready)
    eng = r.add(type="bank_reply", batch="PAY-1", results=ok_results(eng, ready))
    assert Counter(it["status"] for it in eng.items.values()) == {"대사 완료": 40}
    eng = r.add(type="close_cycle")
    assert eng.cycles["2026-06"] == "지급 마감"
    # 지급된 6월 전결 건이 과거 후보가 되어도 새 분류가 생기지 않아야 함 (방가람·문여울 6월은 임원 승인)
    assert past_counter(eng) == {"통제 미비 의심": 15, "사후 판명": 6}


def test_run2_info_shortage_and_rejection():
    r = Run()
    eng = r.add(type="intake")
    jeon = [rb for rb, it in eng.items.items() if it["status"] == "전결 가능"]
    r.add(type="approve_batch", rbs=jeon)
    r.add(type="submit", rbs=PSH, memo="상신서")
    eng = r.add(type="request_explanation", req="REQ-1", letter="요청서")

    # 7/2 1차 회신: 정정 주장, 증빙 없음 → 반영 안 함
    r.add(type="advance")
    rep1 = P["replies"]["D-011+D-024+D-037"][0]
    r.add(type="reply", som="SOM-1", text=rep1["text"], extraction=rep1["fallback_extraction"])
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영 안 함")
    assert past_counter(eng) == {"통제 미비 의심": 15}
    assert eng.reqs["REQ-1"]["status"] == "임원 결재 대기"

    eng = r.add(type="request_explanation", req="REQ-1", letter="재소명")
    assert eng.soms["SOM-2"]["status"] == "소명 대기"

    # 7/6 37건 지급, 7/7 이월
    r.add(type="advance")
    eng = r.add(type="advance")
    assert eng.today == "2026-07-06"
    ready = [rb for rb, it in eng.items.items() if it["status"] == "지급 예정"]
    assert len(ready) == 37
    eng = r.add(type="pay_execute", rbs=ready)
    r.add(type="bank_reply", batch="PAY-1", results=ok_results(eng, ready))
    eng = r.add(type="advance")
    assert all(eng.items[rb]["carry"] == "결재 미완료" for rb in PSH)
    assert all(eng.items[rb]["cycle"] == "2026-07" for rb in PSH)

    # 7/8 2차 회신: 3/12 이사 (변경) → 반영
    r.add(type="advance")
    rep2 = P["replies"]["D-011+D-024+D-037"][1]
    r.add(type="reply", som="SOM-2", text=rep2["text"], extraction=rep2["fallback_extraction"])
    eng = r.add(type="reply_decision", reply="RP-2", decision="반영")
    assert past_counter(eng) == {"통제 미비 의심": 13, "당시 관계 없음": 2}
    assert past_sum(eng, "통제 미비 의심") == 16_344_829
    assert eng.items["RB-00120"]["group"] == ["D-011", "D-024", "D-037"]   # 그룹 유지

    eng = r.add(type="exec_reject", req="REQ-1", reason="공유 주소·계좌의 정당한 사유 증빙 없음")
    assert all(eng.items[rb]["status"] == "반려" for rb in PSH)

    tm = [x["rb"] for x in eng.past if x["cls"] == "통제 미비 의심"]
    eng = r.add(type="audit_decide", card="자동:D-011+D-024+D-037", decision="감사 착수", reason="13건, 매월 합산 누락", rbs=tm)
    assert eng.audit_cards["자동:D-011+D-024+D-037"]["status"] == "감사 진행 중"


if __name__ == "__main__":
    test_run1_normal_and_condition_change()
    test_run2_info_shortage_and_rejection()
    print("두 회차 시나리오 검산 통과")
