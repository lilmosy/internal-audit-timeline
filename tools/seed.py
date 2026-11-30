"""캡처·시연용 상태 파일 만들기: python tools/seed.py <이름> <출력 파일>
사건을 엔진에 그대로 쌓아 state 파일로 저장한다 (AI 호출 없음, 모의 회신은 presets의 대체 응답)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.load import mock_presets  # noqa: E402
from src.workflow import Engine  # noqa: E402

P = mock_presets()
PSH = ["RB-00054", "RB-00120", "RB-00180"]
PJH = ["RB-00168", "RB-00198"]


def build(name):
    if name.startswith("scn:"):          # 재현 시나리오 그대로
        from src import scenarios
        return scenarios.build(name[4:])
    ev = []

    def add(**e):
        ev.append(e)
        return Engine(ev)

    if name == "empty":
        return ev
    eng = add(type="intake")
    if name == "intake":
        return ev
    jeon = [rb for rb, it in eng.items.items() if it["status"] == "전결 가능"]
    add(type="approve_batch", rbs=jeon)
    add(type="submit", rbs=PSH, memo="관련자 3곳 합산 3,739,064원으로 한도 초과. 결재 요청드립니다.")
    if name == "submitted":
        return ev
    add(type="unknown_request", id="U1", to="거래처 정보 관리", title="대리점 정보가 언제 바뀌었나", actor="영업지원")
    add(type="unknown_request", id="U12", to="운영진 (규정)", title="임원 결재 기준 금액", actor="영업지원")
    add(type="unknown_answer", id="U9", answer="은행 이체 내역으로 확인: 6월까지 모두 정산계좌로 지급됨", actor="회계·자금")
    if name == "asked":
        return ev
    add(type="exec_conditional", req="REQ-1", condition="회계가 미수금 회수 계획을 확인한 뒤 지급")
    if name == "cond":
        return ev
    return ev


if __name__ == "__main__":
    out = Path(sys.argv[2])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(build(sys.argv[1]), ensure_ascii=False, indent=1), encoding="utf-8")
    print(sys.argv[1], "→", out)
