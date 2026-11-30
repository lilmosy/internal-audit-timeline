"""화면이 보내는 요청 그대로 서버(HTTP)를 거쳐 최종 분류·상태까지 확인하는 테스트.

- 화면 입력값이 서버를 거쳐도 유지되는가
- 같은 요청을 두 번 보내도 안전한가
- 이전 지급의 회신이 늦게 와도 지금 업무를 건드리지 않는가

실행: python tests/test_server.py   (AI 호출 없음, 실제 state/events.json 은 건드리지 않음)
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from tests.test_scenarios import P  # noqa: E402

TMP = Path(tempfile.mkdtemp()) / "events.json"
server.STATE = TMP
client = TestClient(server.app)


def post(e, ok=True):
    r = client.post("/api/event", json=e)
    assert (r.status_code == 200) == ok, (e, r.status_code, r.text[:300])
    return r.json()


def fresh():
    client.post("/api/reset")


def ok_results(v, rbs):
    rows = {x["rb"]: x for x in v["acct"]["rows"]}
    return {rb: {"result": "정상", "amount": rows[rb]["amount"], "account": rows[rb]["paid"][-1]["account"]} for rb in rbs}


def past(v, agency):
    return {x["period"]: x for g in v["pastview"]["groups"] for x in g["active"] + g["done_items"] if x["agency"] == agency}


def test_company_record_date_survives_server_and_changes_classification():
    """D-024 '1/5부터 영업, 회사 신고는 3/12' → 1~2월 사후 판명(잠정, 대리점 주장).
    회사 기록 확인: 실제로는 1/20에 접수돼 있었음 → 그 날짜가 서버를 거쳐 그대로 쓰이고 → 1~2월이 통제 미비 의심으로."""
    fresh()
    post({"type": "intake"})
    post({"type": "request_explanation", "agencies": ["D-011", "D-024", "D-037"], "letter": "x"})
    ext = {"changes": [{"change": "변경", "agency": "D-024", "item": "주소", "target_value": "다온시 바람로 251",
                        "new_value": "다온시 바람로 251", "fact_date": "2026-01-05", "known_date": "2026-03-12", "quote": "q"}],
           "evidence": ["임대차계약서"], "evidence_ok": True, "missing": [], "summary": ""}
    post({"type": "reply", "som": "SOM-1", "text": "회신", "extraction": ext})
    v = post({"type": "reply_decision", "reply": "RP-1", "decision": "반영"})
    d24 = past(v, "D-024")
    assert d24["1월"]["cls"] == "사후 판명" and "잠정" in (d24["1월"]["known_claim"] or "")
    row = v["pastview"]["groups"][0]["provisional"]["rows"][0]
    v = post({"type": "known_confirm", "row_id": row["row_id"], "found": True, "confirmed_known_date": "2026-01-20"})
    saved = json.loads(TMP.read_text(encoding="utf-8"))[-1]
    assert saved["confirmed_known_date"] == "2026-01-20" and saved["event_date"] == "2026-07-01"
    d24 = past(v, "D-024")
    assert d24["1월"]["cls"] == "통제 미비 의심" and d24["2월"]["cls"] == "통제 미비 의심"
    assert not d24["1월"]["known_claim"]
    post({"type": "known_confirm", "row_id": row["row_id"], "found": True, "confirmed_known_date": "2026-01-20"}, ok=False)


def test_known_confirm_requires_a_date():
    fresh()
    post({"type": "intake"})
    post({"type": "request_explanation", "agencies": ["D-011", "D-024", "D-037"], "letter": "x"})
    ext = {"changes": [{"change": "변경", "agency": "D-024", "item": "주소", "target_value": "다온시 바람로 251",
                        "new_value": "다온시 바람로 251", "fact_date": "2026-01-05", "known_date": "2026-03-12", "quote": "q"}],
           "evidence": ["임대차계약서"], "evidence_ok": True, "missing": [], "summary": ""}
    post({"type": "reply", "som": "SOM-1", "text": "회신", "extraction": ext})
    v = post({"type": "reply_decision", "reply": "RP-1", "decision": "반영"})
    row = v["pastview"]["groups"][0]["provisional"]["rows"][0]
    post({"type": "known_confirm", "row_id": row["row_id"], "found": True, "confirmed_known_date": ""}, ok=False)


def test_duplicate_requests_do_not_move_state_backwards():
    """승인·지급·대사까지 끝난 뒤 같은 승인을 다시 보내도 거절되고, 대사 완료가 지급 예정으로 돌아가지 않는다."""
    fresh()
    v = post({"type": "intake"})
    jeon = [x["rb"] for x in v["support"]["jeon"]]
    post({"type": "approve_batch", "rbs": jeon})
    post({"type": "approve_batch", "rbs": jeon}, ok=False)
    g = v["support"]["sang"][0]
    post({"type": "submit", "rbs": g["rbs"], "memo": "x", "facts": g["facts"]})
    post({"type": "submit", "rbs": g["rbs"], "memo": "x", "facts": g["facts"]}, ok=False)
    post({"type": "exec_approve", "req": "REQ-1"})
    for _ in range(3):
        v = post({"type": "advance"})
    ready = v["acct"]["ready"]
    v = post({"type": "pay_execute", "rbs": ready})
    results = ok_results(v, ready)
    v = post({"type": "bank_reply", "batch": "PAY-1", "results": results})
    assert {x["status"] for x in v["acct"]["rows"] if x["rb"] in g["rbs"]} == {"대사 완료"}
    post({"type": "exec_approve", "req": "REQ-1"}, ok=False)
    post({"type": "exec_reject", "req": "REQ-1", "reason": "x"}, ok=False)
    post({"type": "bank_reply", "batch": "PAY-1", "results": results}, ok=False)
    v = client.get("/api/view").json()
    assert {x["status"] for x in v["acct"]["rows"] if x["rb"] in g["rbs"]} == {"대사 완료"}
    assert v["acct"]["counts"]["대사 완료"] == 40


def test_late_reply_of_previous_payment_does_not_complete_retry():
    """PAY-1 반려 → 수취계좌 확인 → PAY-2 재지급 → PAY-1 정상 회신이 늦게 옴 → PAY-2는 그대로 회신 대기, 재확인 필요 표시."""
    fresh()
    v = post({"type": "intake"})
    post({"type": "approve_batch", "rbs": [x["rb"] for x in v["support"]["jeon"]]})
    for _ in range(3):
        post({"type": "advance"})
    post({"type": "pay_execute", "rbs": ["RB-00006"]})
    post({"type": "bank_reply", "batch": "PAY-1", "results": {"RB-00006": {"result": "반려", "reason": "계좌 오류"}}})
    post({"type": "payee_check_request", "rb": "RB-00006"})
    post({"type": "payee_check_reply", "rb": "RB-00006", "account": "가람 000-00-000001"})
    post({"type": "pay_execute", "rbs": ["RB-00006"], "retry": True})
    v = post({"type": "bank_reply", "batch": "PAY-1", "results": {"RB-00006": {"result": "정상", "amount": 439468, "account": "나루 276-94-382918"}}})
    row = next(x for x in v["acct"]["rows"] if x["rb"] == "RB-00006")
    assert row["status"] == "은행 회신 대기" and row["bank_recheck"]["open"]
    # 같은 내용 재전송은 중복으로 거절
    post({"type": "bank_reply", "batch": "PAY-1", "results": {"RB-00006": {"result": "정상"}}}, ok=False)
    v = post({"type": "bank_reply", "batch": "PAY-2", "results": {"RB-00006": {"result": "정상", "amount": 439468, "account": "가람 000-00-000001"}}})
    row = next(x for x in v["acct"]["rows"] if x["rb"] == "RB-00006")
    assert row["status"] == "대사 완료" and row["bank_recheck"]["open"]


def test_unresolved_bank_recheck_blocks_cycle_close():
    """재지급이 대사 완료돼도 이전 지급 회신 충돌(중복 지급 가능성)이 미해결이면 회차 마감 불가.
    재확인 결과·증빙을 등록해야 마감된다."""
    test_late_reply_of_previous_payment_does_not_complete_retry()
    v = client.get("/api/view").json()
    rest = [x["rb"] for x in v["acct"]["rows"] if x["status"] == "지급 예정"]
    v = post({"type": "pay_execute", "rbs": rest})
    batch = v["acct"]["batches"][-1]["id"]
    post({"type": "bank_reply", "batch": batch, "results": ok_results(v, rest)})
    v = client.get("/api/view").json()
    for grp in v["support"]["sang"]:      # 방가람 3건: 상신 후 반려로 정리해 진행 중 0건을 만든다
        post({"type": "submit", "rbs": grp["rbs"], "memo": "x", "facts": grp["facts"]})
    v = client.get("/api/view").json()
    for r in v["exec"]["open"]:
        post({"type": "exec_reject", "req": r["id"], "reason": "테스트 정리"})
    v = client.get("/api/view").json()
    assert v["support"]["close"]["진행 중"] == 0 and v["support"]["close"]["recheck"] == 1
    assert not v["support"]["close"]["can_close"]
    post({"type": "close_cycle"}, ok=False)
    post({"type": "bank_recheck_resolve", "rb": "RB-00006", "outcome": "이전 지급은 실제 미지급 (중복 없음)", "evidence": ""}, ok=False)
    v = post({"type": "bank_recheck_resolve", "rb": "RB-00006", "outcome": "이전 지급은 실제 미지급 (중복 없음)",
              "evidence": "은행 거래 확인서: PAY-1 미출금"})
    assert v["support"]["close"]["can_close"]
    v = post({"type": "close_cycle"})
    assert v["cycle_status"] == "지급 마감"


def test_bank_reply_without_amount_or_account_is_not_reconciled():
    """정상 회신이라도 금액·수취계좌가 빠지면 지급 요청값으로 채우지 않고 대사 정보 부족(미해결)으로 남긴다."""
    fresh()
    v = post({"type": "intake"})
    post({"type": "approve_batch", "rbs": [x["rb"] for x in v["support"]["jeon"]]})
    for _ in range(3):
        post({"type": "advance"})
    post({"type": "pay_execute", "rbs": ["RB-00006"]})
    v = post({"type": "bank_reply", "batch": "PAY-1", "results": {"RB-00006": {"result": "정상"}}})
    row = next(x for x in v["acct"]["rows"] if x["rb"] == "RB-00006")
    assert row["status"] == "대사 차이" and row["recon"]["result"] == "정보 부족"



def test_unknown_bank_result_is_rejected_not_treated_as_rejection():
    """'처리중' 같은 정해지지 않은 결과값은 반려로 해석하지 않고 거절 → 은행 회신 대기 그대로 (재지급 경로가 열리지 않음)."""
    fresh()
    v = post({"type": "intake"})
    post({"type": "approve_batch", "rbs": [x["rb"] for x in v["support"]["jeon"]]})
    for _ in range(3):
        post({"type": "advance"})
    post({"type": "pay_execute", "rbs": ["RB-00006"]})
    post({"type": "bank_reply", "batch": "PAY-1", "results": {"RB-00006": {"result": "처리중"}}}, ok=False)
    post({"type": "bank_reply", "batch": "PAY-1", "results": {"RB-00006": {"result": "지급 반려"}}}, ok=False)
    v = client.get("/api/view").json()
    assert next(x for x in v["acct"]["rows"] if x["rb"] == "RB-00006")["status"] == "은행 회신 대기"


def test_supplement_reply_reconciles_info_missing_case():
    """정보 부족 → 보완 회신(같은 PAY-1)으로 금액·계좌가 채워지면 다시 대사해 일치하면 대사 완료, 첫 회신은 남는다."""
    test_bank_reply_without_amount_or_account_is_not_reconciled()
    post({"type": "bank_reply", "batch": "PAY-1", "results": {"RB-00006": {"result": "정상"}}}, ok=False)   # 새 값 없는 재전송
    v = post({"type": "bank_reply", "batch": "PAY-1",
              "results": {"RB-00006": {"result": "정상", "amount": 439468, "account": "나루 276-94-382918"}}})
    row = next(x for x in v["acct"]["rows"] if x["rb"] == "RB-00006")
    assert row["status"] == "대사 완료"
    pay = row["paid"][-1]
    assert pay["bank"]["first"]["amount"] is None and pay["supplements"][0]["amount"] == 439468


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("통과:", name)
