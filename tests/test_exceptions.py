"""준비한 시나리오 밖에서도 같은 판단 원칙이 유지되는지 보는 예외 테스트.

실행: python tests/test_exceptions.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.group import group, group_of  # noqa: E402
from src.ledger import Ledger  # noqa: E402
from src.view import View  # noqa: E402
from src.workflow import Engine  # noqa: E402
from tests.test_scenarios import PSH, Run  # noqa: E402


def test_no_link_across_non_overlapping_periods():
    """대표자 같음 + A는 주소 X를 1월까지만, B는 3월부터 → 같은 시기에 공유한 적 없으니 연결 아님."""
    L = Ledger()
    L.change("D-034", "주소", "서울시 테스트로 1", "2026-01-01", "2026-01-01", "t")
    L.change("D-034", "주소", "대전시 다른로 9", "2026-02-01", "2026-02-01", "t")
    L.change("D-041", "주소", "서울시 테스트로 1", "2026-03-01", "2026-03-01", "t")
    g, _, _ = group(L.rows, "all")
    assert group_of(g, "D-034") == {"D-034"}
    g, _, _ = group(L.rows, "routing")
    assert group_of(g, "D-034") == {"D-034"}


def test_link_kept_when_periods_overlap():
    """같은 주소를 같은 시기에 쓰다가 한쪽이 바꾸면, 겹친 기간이 있으니 연결은 유지 (지난 기록으로 연결)."""
    L = Ledger()
    L.change("D-041", "주소", L.current_value("D-034", "주소"), "2026-01-01", "2026-01-01", "t")
    L.change("D-041", "주소", "고양시 새주소 1", "2026-04-01", "2026-04-01", "t")
    g, _, _ = group(L.rows, "all")
    assert group_of(g, "D-034") == {"D-034", "D-041"}
    g, _, _ = group(L.rows, "valid")
    assert group_of(g, "D-034") == {"D-034"}


def test_two_matches_must_hold_at_same_time():
    """주소 일치는 1월에만, 계좌 일치는 3월부터 → 두 일치가 함께 성립한 적이 없으면 연결 아님 (대표자 다른 쌍)."""
    L = Ledger()
    L.change("D-001", "주소", "공유주소 1", "2026-01-01", "2026-01-01", "t")
    L.change("D-001", "주소", "다른주소 1", "2026-02-01", "2026-02-01", "t")
    L.change("D-002", "주소", "공유주소 1", "2025-06-01", "2026-01-01", "t")
    L.change("D-002", "주소", "다른주소 2", "2026-02-01", "2026-02-01", "t")
    L.add_deposit("DP-X1", "D-002", L.current_value("D-001", "계좌"), "2026-03-05", fact_start="2026-03-05")
    g, _, _ = group(L.rows, "all")
    assert group_of(g, "D-001") == {"D-001"}


def _reply_run(extraction):
    r = Run()
    r.add(type="intake")
    r.add(type="deposit", deposit_id="DP-M001", agency="D-034", account="나루 715-28-666112", amount=1)
    r.add(type="deposit", deposit_id="DP-M002", agency="D-034", account="가람 222-22-222222", amount=1)
    r.add(type="request_explanation", agencies=["D-034", "D-041"], letter="x")
    r.add(type="reply", som="SOM-1", text="회신", extraction=extraction)
    return r


def test_reply_fills_only_the_record_it_names():
    """'한 계좌로 1월부터' → 그 기록 하나만 채우고, 다른 계좌 기록은 비워 둔다."""
    ext = {"changes": [{"change": "없음", "agency": "D-034", "item": "계좌", "target_value": "나루 715-28-666112",
                        "new_value": "", "fact_date": "2026-01-01", "known_date": None, "quote": "q"}],
           "evidence": ["이체 확인서"], "evidence_ok": True, "missing": [], "summary": ""}
    r = _reply_run(ext)
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영")
    rows = {row["value"]: row["fact_start"] for row in eng.ledger.rows if row["id"] in ("D:DP-M001", "D:DP-M002")}
    assert rows == {"나루 715-28-666112": "2026-01-01", "가람 222-22-222222": None}


def test_reply_without_target_is_not_applied_when_ambiguous():
    """어느 계좌인지 없고 날짜 빈 기록이 둘이면 자동 반영하지 않고, 화면에 '대상이 여러 개'를 보여 준다."""
    ext = {"changes": [{"change": "없음", "agency": "D-034", "item": "계좌", "target_value": "",
                        "new_value": "", "fact_date": "2026-01-01", "known_date": None, "quote": "q"}],
           "evidence": [], "evidence_ok": True, "missing": [], "summary": ""}
    r = _reply_run(ext)
    v = View(Engine(r.ev)).build()
    plan = v["support"]["soms"][0]["replies"][0]["changes"][0]["plan"]
    assert not plan["ok"] and len(plan["candidates"]) == 2
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영")
    assert all(row["fact_start"] is None for row in eng.ledger.rows if row["id"] in ("D:DP-M001", "D:DP-M002"))


def test_reply_without_date_keeps_unknown():
    ext = {"changes": [{"change": "없음", "agency": "D-034", "item": "계좌", "target_value": "나루 715-28-666112",
                        "new_value": "", "fact_date": None, "known_date": None, "quote": "q"}],
           "evidence": [], "evidence_ok": False, "missing": [], "summary": ""}
    eng = _reply_run(ext).add(type="reply_decision", reply="RP-1", decision="반영")
    assert any(x["cls"] == "시점 미확인" for x in eng.past)


def test_reply_cannot_change_agency_outside_its_request():
    """방가람 그룹 소명에 D-034 이야기가 들어와도 D-034 기록은 바뀌지 않는다."""
    r = Run()
    r.add(type="intake")
    r.add(type="deposit", deposit_id="DP-M001", agency="D-034", account="나루 715-28-666112", amount=1)
    r.add(type="request_explanation", agencies=["D-011", "D-024", "D-037"], letter="x")
    ext = {"changes": [{"change": "없음", "agency": "D-034", "item": "계좌", "target_value": "나루 715-28-666112",
                        "new_value": "", "fact_date": "2026-01-01", "known_date": None, "quote": "q"}],
           "evidence": [], "evidence_ok": True, "missing": [], "summary": ""}
    r.add(type="reply", som="SOM-1", text="회신", extraction=ext)
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영")
    assert eng.ledger.row("D:DP-M001")["fact_start"] is None


def test_release_is_per_pair_and_new_evidence_relinks():
    """임원이 D-037을 풀면 D-037만 단독, D-011+D-024는 그룹 유지.
    그 뒤 D-037–D-011 사이에 새 근거(새 입금)가 생기면 다시 묶이고 임원에게 다시 올라간다."""
    r = Run()
    eng = r.add(type="intake")
    eng = r.add(type="group_release", agency="D-037", reason="계좌 분리 확인", evidence="통장 사본")
    assert eng.items["RB-00180"]["group"] == ["D-037"] and eng.items["RB-00180"]["status"] == "전결 가능"
    assert eng.items["RB-00054"]["group"] == ["D-011", "D-024"] and eng.items["RB-00054"]["status"] == "상신 필요"
    # 다른 대리점과의 새 연결은 처음부터 영향 없음 + 같은 쌍의 새 근거는 다시 묶음
    eng = r.add(type="deposit", deposit_id="DP-M009", agency="D-037", account="가람 444-27-725880", amount=1)
    assert set(eng.items["RB-00180"]["group"]) == {"D-011", "D-024", "D-037"}
    assert eng.items["RB-00180"]["status"] == "상신 필요"
    v = View(eng).build()
    assert any("새 근거" in " ".join(w["reasons"]) for w in v["exec"]["weak"])


def test_past_classification_ignores_release():
    """해제는 앞으로만 적용: 과거 분류는 그대로."""
    r = Run()
    r.add(type="intake")
    eng = r.add(type="group_release", agency="D-037", reason="x")
    assert sum(1 for x in eng.past if x["cls"] == "통제 미비 의심") == 15


# ---------------------------------------------------------------- 두 번째 검토 (11/13): 재수정·과거 정정·경로 일치·미리보기=반영

def _ext(**c):
    base = {"change": "없음", "agency": "", "item": "", "target_value": "", "new_value": "",
            "fact_date": None, "known_date": None, "quote": "q"}
    base.update(c)
    return {"changes": [base], "evidence": ["증빙"], "evidence_ok": True, "missing": [], "summary": ""}


def _apply_and_check(r, som, ext):
    """회신을 넣고, 미리보기가 고른 기록과 방법이 실제 반영 결과와 같은지 확인한다."""
    eng = r.add(type="reply", som=som, text="회신", extraction=ext)
    rid = eng.soms[som]["replies"][-1]
    plan = eng.preview_reply(rid)[0]
    before = {row["id"]: dict(row) for row in eng.ledger.rows}
    eng = r.add(type="reply_decision", reply=rid, decision="반영")
    after = {row["id"]: row for row in eng.ledger.rows}
    changed = {i for i in before if any(before[i][k] != after[i][k] for k in ("fact_start", "fact_end", "known", "corrected", "value"))}
    added = [after[i] for i in after if i not in before]
    if not plan["ok"]:
        assert not changed and not added, (plan["text"], changed, added)
    elif plan["op"] in ("set_start",):
        assert changed == {plan["row_id"]} and not added
    elif plan["op"] == "correct":
        assert changed == {plan["row_id"]} and after[plan["row_id"]]["corrected"]
    elif plan["op"] == "add_claim":
        assert not changed and len(added) == 1 and added[0]["kind"] == "회신"
    elif plan["op"] == "change":
        assert changed == {plan["row_id"]} and len(added) == 1
    return eng, plan


def test_past_record_correction_keeps_current_record():
    """1~2월 옛 주소 / 3월부터 새 주소. '옛 주소가 잘못 등록됐다' → 옛 주소 기록만 정정, 새 주소는 그대로."""
    r = Run()
    r.add(type="intake")
    r.add(type="master_change", agency="D-041", item="주소", value="고양시 새주소 1", kind="변경", fact_date="2026-03-01")
    r.add(type="request_explanation", agencies=["D-034", "D-041"], letter="x")
    eng, plan = _apply_and_check(r, "SOM-1", _ext(change="정정", agency="D-041", item="주소",
                                                  target_value="나래시 물결로 139", new_value="고양시 진짜옛주소 9"))
    rows = {row["value"]: row for row in eng.ledger.rows if row["agency"] == "D-041" and row["item"] == "주소"}
    assert rows["나래시 물결로 139"]["corrected"]
    assert not rows["고양시 새주소 1"]["corrected"] and rows["고양시 새주소 1"]["fact_end"] is None
    assert rows["고양시 진짜옛주소 9"]["fact_end"] == "2026-03-01"          # 고친 값은 옛 기간에만
    assert eng.ledger.current_value("D-041", "주소") == "고양시 새주소 1"


def test_reversal_redates_with_history():
    """첫 회신 '1월부터' 반영 → 번복 회신 '실제로는 3월부터' 반영 → 시작일 3월, 이력 두 줄, 분류 다시 계산."""
    r = Run()
    r.add(type="intake")
    r.add(type="deposit", deposit_id="DP-M001", agency="D-034", account="나루 715-28-666112", amount=1)
    r.add(type="request_explanation", agencies=["D-034", "D-041"], letter="x")
    eng, _ = _apply_and_check(r, "SOM-1", _ext(agency="D-034", item="계좌", target_value="나루 715-28-666112", fact_date="2026-01-01"))
    assert sum(1 for x in eng.past if x["cls"] == "사후 판명") == 6
    r.add(type="request_explanation", agencies=["D-034", "D-041"], letter="재소명")
    eng, plan = _apply_and_check(r, "SOM-2", _ext(agency="D-034", item="계좌", target_value="나루 715-28-666112", fact_date="2026-03-01"))
    assert plan["ok"] and "번복" in plan["text"]
    row = eng.ledger.row("D:DP-M001")
    assert row["fact_start"] == "2026-03-01" and [h["to"] for h in row["start_hist"]] == ["2026-01-01", "2026-03-01"]
    cls = {x["period"]: x["cls"] for x in eng.past if x["agency"] == "D-034"}
    assert cls["2026-01"] == "당시 관계 없음" and cls["2026-02"] == "사후 판명"   # 2월분 지급일 3/9 ≥ 3/1


def test_original_date_is_not_overwritten():
    """원본 입금 DP-00013(3/13)을 '1월부터'라고 해도 원본 날짜는 그대로, 회신 근거 기록을 따로 더한다."""
    r = Run()
    r.add(type="intake")
    r.add(type="request_explanation", agencies=["D-011", "D-024", "D-037"], letter="x")
    eng, plan = _apply_and_check(r, "SOM-1", _ext(agency="D-024", item="계좌", target_value="가람 444-27-725880", fact_date="2026-01-01"))
    assert plan["op"] == "add_claim"
    assert eng.ledger.row("D:DP-00013")["fact_start"] == "2026-03-13"


def test_payment_lock_is_same_for_every_path():
    """같은 계좌 변경이면 직접 신고든 소명 회신이든 승인된 건은 잠긴다. 잠금은 계좌 확인 증빙으로만 풀린다."""
    for path in ("신고", "회신"):
        r = Run()
        eng = r.add(type="intake")
        r.add(type="approve_batch", rbs=[rb for rb, it in eng.items.items() if it["status"] == "전결 가능"])
        if path == "신고":
            eng = r.add(type="master_change", agency="D-001", item="계좌", value="라온 999", kind="변경", fact_date="2026-07-01")
        else:
            r.add(type="request_explanation", agencies=["D-001"], letter="x")
            eng, _ = _apply_and_check(r, "SOM-1", _ext(change="변경", agency="D-001", item="계좌",
                                                       target_value="나루 276-94-382918", new_value="라온 999", fact_date="2026-07-01"))
        assert eng.items["RB-00006"]["status"] == "계좌 변경 확인 중", path
        eng = r.add(type="account_confirm", rb="RB-00006", evidence="통장 사본")
        assert eng.items["RB-00006"]["status"] == "지급 예정" and eng.items["RB-00006"]["payee_ok"] == "라온 999"


def test_preview_equals_apply_for_mixed_reply():
    """한 회신에 여러 줄(채움 / 날짜 없음 / 대상 밖 대리점)이 섞여도 미리보기대로만 바뀐다."""
    r = Run()
    r.add(type="intake")
    r.add(type="deposit", deposit_id="DP-M001", agency="D-034", account="나루 715-28-666112", amount=1)
    r.add(type="deposit", deposit_id="DP-M002", agency="D-034", account="가람 222-22-222222", amount=1)
    r.add(type="request_explanation", agencies=["D-034", "D-041"], letter="x")
    ext = _ext(agency="D-034", item="계좌", target_value="나루 715-28-666112", fact_date="2026-01-01")
    ext["changes"] += [
        {"change": "없음", "agency": "D-034", "item": "계좌", "target_value": "가람 222-22-222222", "new_value": "",
         "fact_date": None, "known_date": None, "quote": "q2"},
        {"change": "없음", "agency": "D-011", "item": "계좌", "target_value": "가람 444-27-725880", "new_value": "",
         "fact_date": "2026-01-01", "known_date": None, "quote": "q3"},
    ]
    eng = r.add(type="reply", som="SOM-1", text="회신", extraction=ext)
    plans = eng.preview_reply("RP-1")
    assert [p["ok"] for p in plans] == [True, False, False]
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영")
    assert eng.ledger.row("D:DP-M001")["fact_start"] == "2026-01-01"
    assert eng.ledger.row("D:DP-M002")["fact_start"] is None
    assert eng.ledger.row("D:DP-00006")["fact_start"] == "2026-05-12"



def test_multi_change_reply_preview_matches_apply():
    """'3월 기존→X, 5월 X→Y' 한 회신: 미리보기도 순서대로 계산해 둘 다 ✓, 실제로도 둘 다 반영돼 현재 주소 Y."""
    r = Run()
    r.add(type="intake")
    r.add(type="request_explanation", agencies=["D-034", "D-041"], letter="x")
    ext = _ext(change="변경", agency="D-041", item="주소", target_value="나래시 물결로 139", new_value="X", fact_date="2026-03-01")
    ext["changes"].append({"change": "변경", "agency": "D-041", "item": "주소", "target_value": "X", "new_value": "Y",
                           "fact_date": "2026-05-01", "known_date": None, "quote": "q2"})
    eng = r.add(type="reply", som="SOM-1", text="회신", extraction=ext)
    assert [p["ok"] for p in eng.preview_reply("RP-1")] == [True, True]
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영")
    assert eng.ledger.current_value("D-041", "주소") == "Y"
    spans = sorted((row["value"], row["fact_start"], row["fact_end"]) for row in eng.ledger.rows
                   if row["agency"] == "D-041" and row["item"] == "주소")
    assert spans == [("X", "2026-03-01", "2026-05-01"), ("Y", "2026-05-01", None), ("나래시 물결로 139", "1900-01-01", "2026-03-01")]



def test_reconciliation_difference_needs_resolution():
    """금액·계좌가 다르면 대사 차이(미해결). 메모만으로는 완료되지 않고, 해결 근거로 확정해야 대사 완료.
    은행 회신에 빠진 건은 정상으로 보지 않고 미수신(은행 회신 대기)으로 남는다."""
    r = Run()
    eng = r.add(type="intake")
    r.add(type="approve_batch", rbs=[rb for rb, it in eng.items.items() if it["status"] == "전결 가능"])
    for _ in range(3):
        r.add(type="advance")
    eng = r.add(type="pay_execute", rbs=["RB-00006", "RB-00012"])
    eng = r.add(type="bank_reply", batch="PAY-1", results={"RB-00006": {"result": "정상", "amount": 1, "account": "다른 계좌"}})
    assert eng.items["RB-00006"]["status"] == "대사 차이"
    assert eng.items["RB-00012"]["status"] == "은행 회신 대기"        # 미수신
    eng = r.add(type="recon_memo", rb="RB-00006", memo="확인 필요")
    assert eng.items["RB-00006"]["status"] == "대사 차이"
    eng = r.add(type="recon_resolve", rb="RB-00006", how="수정 확인", evidence="은행 정정 회신: 439,468원 정상 지급")
    assert eng.items["RB-00006"]["status"] == "대사 완료"



def test_relation_start_is_when_two_matches_first_hold_together():
    """대표자가 다른 두 곳: 1월 주소 X 공유 → 2월 주소 다름·계좌만 공유 → 3월부터 주소 Y + 계좌 공유.
    두 항목이 함께 같아진 3월이 관계 시작 (항목별 첫 일치일 1월·2월에서 고르지 않음)."""
    from src.group import link_dates
    L = Ledger()
    acct = L.current_value("D-001", "계좌")
    for a, mid in (("D-001", "따로A"), ("D-002", "따로B")):
        L.change(a, "주소", "공유X", "2026-01-01", "2026-01-01", "t")
        L.change(a, "주소", mid, "2026-02-01", "2026-02-01", "t")
        L.change(a, "주소", "공유Y", "2026-03-01", "2026-03-01", "t")
    L.add_deposit("DP-T", "D-002", acct, "2026-02-01", fact_start="2026-02-01")
    _, links, _ = group(L.rows, "all")
    assert link_dates(links[("D-001", "D-002")])[0] == "2026-03-01"



def test_provisional_known_date_is_closed_by_company_record_check():
    """잠정은 확인 안 된 '회사가 안 날'이 분류를 가를 수 있을 때만 붙는다.
    - D-024 '3/12 이사·같은 날 신고': 1~2월은 관계가 지급 뒤에 시작 → 당시 관계 없음, 잠정 아님
    - D-024 '1/5부터 영업, 신고는 3/12': 1~2월 사후 판명 (잠정) → 회사 기록 없음 확인 → 확정, 분류 유지"""
    from tests.test_scenarios import P
    r = Run()
    r.add(type="intake")
    r.add(type="request_explanation", agencies=["D-011", "D-024", "D-037"], letter="x")
    rep = P["replies"]["D-011+D-024+D-037"][1]
    r.add(type="reply", som="SOM-1", text=rep["text"], extraction=rep["fallback_extraction"])
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영")
    assert sum(1 for x in eng.past if x["cls"] == "당시 관계 없음") == 2
    assert not any(x.get("known_claim") for x in eng.past)

    r = Run()
    r.add(type="intake")
    r.add(type="request_explanation", agencies=["D-011", "D-024", "D-037"], letter="x")
    ext = _ext(change="변경", agency="D-024", item="주소", target_value="다온시 바람로 251",
               new_value="다온시 바람로 251", fact_date="2026-01-05", known_date="2026-03-12")
    r.add(type="reply", som="SOM-1", text="회신", extraction=ext)
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영")
    prov = [x for x in eng.past if x.get("known_claim") and "잠정" in x["known_claim"]]
    assert len(prov) == 2 and all(x["cls"] == "사후 판명" for x in prov)
    row = next(x for x in eng.ledger.rows if "대리점 주장" in (x.get("known_basis") or ""))
    eng = r.add(type="known_confirm", row_id=row["id"], found=False)
    assert not any(x.get("known_claim") for x in eng.past)
    assert sum(1 for x in eng.past if x["cls"] == "사후 판명") == 2
    assert eng.ledger.row(row["id"])["known"] == "2026-07-01"


def test_known_before_fact_is_not_control_gap():
    """'회사가 안 날'이 지급일보다 앞서도, 그 값이 지급일에 아직 유효하지 않았으면 통제 미비 의심이 아님.
    예: 1/5에 '3/12 이사 예정'을 미리 신고 → 1~2월 지급 때 회사 기록상 관련자가 아니었다 → 당시 관계 없음."""
    import copy
    from src.load import mock_presets
    r = Run()
    eng = r.add(type="intake")
    r.add(type="approve_batch", rbs=[rb for rb, it in eng.items.items() if it["status"] == "전결 가능"])
    r.add(type="submit", rbs=PSH, memo="상신서")
    r.add(type="request_explanation", req="REQ-1", letter="요청서")
    ext = copy.deepcopy(mock_presets()["replies"]["D-011+D-024+D-037"][1]["fallback_extraction"])
    ext["changes"][0]["known_date"] = "2026-01-05"      # 이사(3/12)보다 먼저 신고했다고 함
    r.add(type="reply", som="SOM-1", text="1/5에 3/12 이사 예정을 미리 신고", extraction=ext)
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영")
    from collections import Counter
    c = Counter(x["cls"] for x in eng.past if x["cls"] != "대상 아님")
    assert c == {"통제 미비 의심": 13, "당시 관계 없음": 2}, c


def test_class_change_after_audit_decision():
    """내부감사가 카드를 결정한 뒤 분류가 바뀌면:
    - 더 엄해진 건(사후 판명 → 통제 미비 의심)은 결정 뒤 새 카드로 다시 '검토할 건'에 올라온다 (막다른 길 없음)
    - 덜 엄해진 건(통제 미비 의심 → 사후 판명)은 표시만, 임원 사후 결재 목록에 다시 올리지 않는다"""
    G = "자동:D-011+D-024+D-037"
    ext = _ext(change="변경", agency="D-024", item="주소", target_value="다온시 바람로 251",
               new_value="다온시 바람로 251", fact_date="2026-01-05", known_date="2026-03-12")

    # 더 엄해짐: 13건 결정 → 회사 기록 확인(1/5 접수) → 잠정 사후 판명 2건이 통제 미비 의심으로
    r = Run()
    r.add(type="intake")
    r.add(type="request_explanation", agencies=["D-011", "D-024", "D-037"], letter="x")
    r.add(type="reply", som="SOM-1", text="회신", extraction=ext)
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영")
    tm = [x["rb"] for x in eng.past if x["cls"] == "통제 미비 의심"]
    assert len(tm) == 13
    r.add(type="audit_decide", card=G, decision="종결", reason="통제 보완", rbs=tm)
    row = next(x for x in eng.ledger.rows if "대리점 주장" in (x.get("known_basis") or ""))
    eng = r.add(type="known_confirm", row_id=row["id"], found=True, confirmed_known_date="2026-01-05")
    assert sum(1 for x in eng.past if x["cls"] == "통제 미비 의심") == 15
    au = View(eng).build()["audit"]
    follow = [c for c in au["cards"] if c["status"] == "검토 대기"]
    assert len(follow) == 1 and follow[0]["key"] == G + "#2" and follow[0]["n"] == 2, follow
    assert au["todo"] == 1
    eng = r.add(type="audit_decide", card=G + "#2", decision="감사 착수", reason="새 근거", rbs=[x["rb"] for x in follow[0]["items"]])
    au = View(eng).build()["audit"]
    assert au["todo"] == 0 and len(au["cards"]) == 2
    from src.diff import next_actions
    assert not any("통제 미비 의심" in a["text"] for a in next_actions(eng))

    # 덜 엄해짐: 15건 결정 → 회신으로 2건이 사후 판명 → 임원 사후 결재 목록에 다시 안 올림
    r = Run()
    eng = r.add(type="intake")
    tm = [x["rb"] for x in eng.past if x["cls"] == "통제 미비 의심"]
    assert len(tm) == 15
    r.add(type="audit_decide", card=G, decision="종결", reason="통제 보완", rbs=tm,
          cls_snapshot={rb: "통제 미비 의심" for rb in tm})     # 서버가 채우는 값
    r.add(type="request_explanation", agencies=["D-011", "D-024", "D-037"], letter="x")
    r.add(type="reply", som="SOM-1", text="회신", extraction=ext)
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영")
    assert sum(1 for x in eng.past if x["cls"] == "사후 판명") == 2
    v = View(eng).build()
    assert v["exec"]["post"] == []
    assert v["audit"]["todo"] == 0
    assert len(v["audit"]["cards"][0]["changed_after"]) == 2


def test_post_reject_marks_recovery_review_and_blocks_duplicates():
    """영업임원이 사후 판명 건의 사후 결재를 거부하면: 사후 결재 목록에서 빠지고 처리 완료로,
    상태는 '사후 결재 거부 · 환수 검토 대기'. 같은 건을 다시 거부·사후 결재할 수 없다."""
    ext = _ext(change="변경", agency="D-024", item="주소", target_value="다온시 바람로 251",
               new_value="다온시 바람로 251", fact_date="2026-01-05", known_date="2026-03-12")
    r = Run()
    r.add(type="intake")
    r.add(type="request_explanation", agencies=["D-011", "D-024", "D-037"], letter="x")
    r.add(type="reply", som="SOM-1", text="회신", extraction=ext)
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영")
    post = View(eng).build()["exec"]["post"]
    assert len(post) == 2, post
    rbs = [x["rb"] for x in post]
    eng = r.add(type="post_reject", rbs=rbs, reason="정당한 사유 증빙 없음")
    v = View(eng).build()["exec"]
    assert v["post"] == []
    assert {x["rb"] for x in v["post_done"]} == set(rbs)
    assert all(x["status"].startswith("사후 결재 거부 · 환수 검토 대기") for x in v["post_done"])
    for again in ({"type": "post_reject", "rbs": rbs, "reason": "다시"}, {"type": "post_approve", "rbs": rbs}):
        try:
            Engine(r.ev + [again])
        except ValueError:
            continue
        raise AssertionError(f"중복 처리가 막히지 않음: {again['type']}")


def test_followup_letter_and_memo_template():
    """상신서 검토 의견은 시스템 양식(계산값)이 기본. 추가 소명 요청서는 앞선 회신의 빠진 증빙·날짜를 '더 확인할 사항'으로 채운다."""
    from tests.test_scenarios import P
    r = Run()
    eng = r.add(type="intake")
    v = View(eng).build()
    g = v["support"]["sang"][0]
    t = g["facts"]["template"]
    assert "3,739,064" in t and "대표자가 같고" in t and "D-011–D-024 주소" in t and "정당한 사유는 아직 확인되지 않았습니다" in t
    assert g["facts"]["letter_parts"]["followup"] is False
    r.add(type="approve_batch", rbs=[rb for rb, it in eng.items.items() if it["status"] == "전결 가능"])
    r.add(type="submit", rbs=PSH, memo=t)
    r.add(type="request_explanation", req="REQ-1", letter="요청서")
    rep1 = P["replies"]["D-011+D-024+D-037"][0]
    r.add(type="reply", som="SOM-1", text=rep1["text"], extraction=rep1["fallback_extraction"])
    eng = r.add(type="reply_decision", reply="RP-1", decision="반영 안 함")
    req = View(eng).build()["exec"]["open"][0]
    lp = req["letter_parts"]
    assert lp["followup"] and "증빙이 없어 반영하지 않음" in lp["prev"]
    assert lp["more"] == ["정정 신청서", "실제 주소를 보여주는 임대차계약서", "언제부터 그 주소였는지"]
    assert "나팔꽃상회의 주소가 잘못 등록되었다고 하셨으나" in req["letter"] and "[추가 제출 자료]" in req["letter"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("통과:", name)
