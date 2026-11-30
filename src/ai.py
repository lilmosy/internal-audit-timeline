"""AI는 두 곳에서만 쓴다: 회신 판독, 상신서 초안 문장.

- 결과는 언제나 사람이 확인한 뒤에 반영된다 (영업지원팀 [반영] / 상신 전 수정).
- 키가 없거나 호출이 실패하면 data/mock 의 대체 응답을 쓰고 "AI 대체 응답 [모의]"로 표시한다.
- AI 결과는 사건 기록(events.json)에 그대로 저장한다 → 다시 돌려도 같은 화면이 나온다.
"""
import json
import os
import threading
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
try:
    from dotenv import load_dotenv
    load_dotenv(BASE / ".env")
except ImportError:      # 브라우저 데모에는 dotenv 가 없다 (키도 없다)
    pass

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5")
PROMPTS = BASE / "prompts"

_client = None


def client():
    global _client
    if _client is None and os.environ.get("ANTHROPIC_API_KEY"):
        import anthropic
        _client = anthropic.Anthropic(timeout=90.0, max_retries=1)
    return _client


def status():
    return {"enabled": bool(os.environ.get("ANTHROPIC_API_KEY")), "model": MODEL}


def _prompt(name):
    return (PROMPTS / name).read_text(encoding="utf-8")


NULLABLE_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}
CHANGE_SCHEMA = {
    "type": "object",
    "properties": {
        "change": {"type": "string", "enum": ["변경", "정정", "없음"]},
        "agency": {"type": "string"},
        "item": {"type": "string", "enum": ["대표자", "주소", "계좌", ""]},
        "target_value": {"type": "string"},
        "new_value": {"type": "string"},
        "fact_date": NULLABLE_STR,
        "known_date": NULLABLE_STR,
        "quote": {"type": "string"},
    },
    "required": ["change", "agency", "item", "target_value", "new_value", "fact_date", "known_date", "quote"],
    "additionalProperties": False,
}
REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "changes": {"type": "array", "items": CHANGE_SCHEMA},
        "evidence": {"type": "array", "items": {"type": "string"}},
        "evidence_ok": {"type": "boolean"},
        "missing": {"type": "array", "items": {"type": "string"}},
        "summary": {"type": "string"},
    },
    "required": ["changes", "evidence", "evidence_ok", "missing", "summary"],
    "additionalProperties": False,
}


# 공개 주소라 누구나 AI 버튼을 누를 수 있다. 서버 한 대가 하루에 부르는 횟수를 막아 둔다
# (실제 비용 상한은 Anthropic Console의 사용 한도로 건다).
DAILY_LIMIT = int(os.environ.get("AI_DAILY_LIMIT", "200"))
_quota = {"day": "", "n": 0}
_quota_lock = threading.Lock()


def _take_quota():
    today = date.today().isoformat()
    with _quota_lock:
        if _quota["day"] != today:
            _quota.update(day=today, n=0)
        if _quota["n"] >= DAILY_LIMIT:
            return False
        _quota["n"] += 1
        return True


def _call(system, user, schema=None, max_tokens=4000):
    """Claude 호출. 거절 시 서버 쪽 대체 모델(fallbacks)로 넘긴다. 실패하면 예외."""
    c = client()
    if c is None:
        raise RuntimeError("ANTHROPIC_API_KEY 없음")
    import anthropic
    if not _take_quota():
        raise RuntimeError(f"오늘 AI 호출 한도({DAILY_LIMIT}회)를 넘어 대체 응답을 씁니다")
    output_config = {"effort": "medium"}
    if schema:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    kwargs = dict(model=MODEL, max_tokens=max_tokens, system=system,
                  messages=[{"role": "user", "content": user}])
    # 설치된 SDK 버전과 상관없이 보내도록 요청 본문(extra_body)에 직접 넣는다
    try:
        resp = c.beta.messages.create(betas=["server-side-fallback-2026-07-01"],
                                      extra_body={"fallbacks": "default", "output_config": output_config}, **kwargs)
    except anthropic.BadRequestError:
        # fallbacks 를 받지 않는 환경이면 기본 호출
        resp = c.messages.create(extra_body={"output_config": output_config}, **kwargs)
    if resp.stop_reason == "refusal":
        raise RuntimeError("모델이 응답을 거절함")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    return text, getattr(resp, "model", MODEL)


def read_reply(text, context, fallback):
    """소명 회신 판독. returns (extraction, meta)."""
    user = (
        f"## 소명 요청 맥락\n{context}\n\n"
        f"## 회신 원문\n{text}\n\n"
        "위 회신을 규칙대로 JSON으로 판독하세요."
    )
    try:
        out, model = _call(_prompt("회신_판독.md"), user, schema=REPLY_SCHEMA)
        data = json.loads(out)
        return data, {"source": "claude", "model": model}
    except Exception as ex:  # noqa: BLE001 - 시연이 멈추지 않도록 어떤 실패든 대체 응답으로
        fb = fallback or {
            "changes": [], "evidence": [], "evidence_ok": False, "missing": [],
            "summary": "AI를 쓸 수 없어 자동 판독을 하지 못했습니다. [수정 후 반영]으로 직접 입력하세요.",
        }
        return fb, {"source": "대체", "error": str(ex)[:200]}


def draft_memo(facts_text, fallback_text):
    """상신서 '검토 의견' 다듬기 (편의 기능). 코드 양식 문장(fallback_text)을 같은 내용으로 공문 문장으로 다듬는다.
    실패하면 양식 문장을 그대로 돌려준다. returns (text, meta)."""
    user = (f"## 사실표 (시스템 계산, 잠김)\n{facts_text}\n\n"
            f"## 지금 검토 의견 (시스템 양식, 영업지원팀이 고쳤을 수 있음)\n{fallback_text}\n\n"
            "위 검토 의견을 같은 내용·같은 숫자로 공문 문장으로 다듬으세요. 내용을 더하거나 빼지 마세요.")
    try:
        out, model = _call(_prompt("상신서_초안.md"), user, max_tokens=3000)
        return out.strip(), {"source": "claude", "model": model}
    except Exception as ex:  # noqa: BLE001
        return fallback_text, {"source": "대체", "error": str(ex)[:200]}
