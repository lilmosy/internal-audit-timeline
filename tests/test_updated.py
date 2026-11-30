"""updated_version 에서 더한 것: 조건부 승인·회계 확인, 확인 요청, 재현 시나리오.
기존 판정 규칙과 숫자는 바꾸지 않았다 (기존 테스트 32개가 그대로 통과해야 한다)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from src import extra, scenarios  # noqa: E402
from src.workflow import Engine  # noqa: E402


@pytest.mark.parametrize("key", [s["key"] for s in scenarios.SCENARIOS])
def test_scenario_matches_expectation(key):
    r = scenarios.check(key)
    assert r["ok"], r["text"]


def test_conditional_approval_stops_only_the_group():
    r = scenarios.Run()
    r.base()
    eng = r.add(type="exec_conditional", req="REQ-1", condition=scenarios.COND)
    assert all(eng.items[rb]["status"] == "회계 확인 대기" for rb in scenarios.PSH)
    assert sum(1 for it in eng.items.values() if it["status"] == "지급 예정") == 37     # 나머지는 그대로 간다
    with pytest.raises(ValueError):
        Engine(r.ev + [{"type": "exec_approve", "req": "REQ-1"}])                        # 확인 중에는 다시 결재할 수 없다
    with pytest.raises(ValueError):
        Engine(r.ev + [{"type": "cond_reply", "req": "REQ-1", "ok": True, "note": ""}])  # 근거 없는 확인은 받지 않는다


def test_group_receivables_come_from_original_file():
    ar = extra.ar_by_agency()
    g = ["D-011", "D-024", "D-037"]
    assert sum(ar[a]["balance"] for a in g) == 69_252_881
    assert sum(ar[a]["over90_sum"] for a in g) == 37_355_270
    assert sum(1 for x in ar.values() if x["over90_n"]) == 23      # 연체는 그룹만의 특징이 아니다 → 규칙으로 쓰지 않는다


def test_unknown_request_has_due_date_and_answer_is_recorded():
    eng = Engine([{"type": "intake"}, {"type": "unknown_request", "id": "U1", "to": "거래처 정보 관리", "actor": "영업지원"}])
    assert eng.unknowns["U1"]["status"] == "요청 중" and eng.unknowns["U1"]["due"] == "2026-07-08"
    with pytest.raises(ValueError):
        Engine(eng.events + [{"type": "unknown_request", "id": "U1"}])
    eng = Engine(eng.events + [{"type": "unknown_answer", "id": "U1", "answer": "변경 이력 없음", "actor": "거래처 정보 관리"}])
    assert eng.unknowns["U1"]["status"] == "회신"


def test_raw_copies_match_original_hashes():
    assert extra.integrity()["ok"]


def test_payer_cannot_confirm_reconciliation():
    r = scenarios.Run()
    scenarios.s_sod(r)
    base = [x for x in r.ev if x["type"] != "recon_resolve"]
    with pytest.raises(ValueError):
        Engine(base + [{"type": "recon_resolve", "rb": "RB-00012", "evidence": "x", "actor": "회계 지급"}])
    assert Engine(base + [{"type": "recon_resolve", "rb": "RB-00012", "evidence": "x", "actor": "회계 대사"}]).items["RB-00012"]["status"] == "대사 완료"


def test_document_version_grows_each_time_it_returns():
    r = scenarios.Run()
    scenarios.s_cond_fail(r)
    vs = r.eng.reqs["REQ-1"]["versions"]
    assert [x["v"] for x in vs] == [1, 2] and "확인하지 못함" in vs[1]["why"]


def test_sensitivity_baseline_matches_engine():
    r = scenarios.Run()
    r.add(type="intake")
    s = extra.sensitivity(r.eng)
    assert s[0]["june_n"] == 3 and s[0]["past_n"] == 15            # 현재 기준 = 엔진 판정과 같다
    assert {x["name"]: x["same"] for x in s}["입금계좌 제외"] is True  # 이 그룹은 마스터만으로도 묶인다 → 결론이 버틴다
