"""원본 복사본과 접수·모의 데이터를 읽는다. CSV 구분자는 |."""
import csv
import json
from functools import lru_cache
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
RAW = BASE / "data" / "raw"
INTAKE = BASE / "data" / "intake"
MOCK = BASE / "data" / "mock"


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="|"))


@lru_cache(maxsize=1)
def raw():
    agencies = {}
    for i, r in enumerate(read_csv(RAW / "agencies.csv")):
        agencies[r["agency_id"]] = {
            "id": r["agency_id"],
            "name": r["agency_name"],
            "rep": r["representative_name"],
            "address": r["address"],
            "account": r["bank_account_no"],
            "eligible": r["rebate_eligible"] == "True",
            "row": i + 2,
        }
    deposits = []
    for i, r in enumerate(read_csv(RAW / "collections.csv")):
        deposits.append({
            "id": r["deposit_id"], "agency": r["agency_id"], "date": r["deposit_date"],
            "amount": int(r["amount_krw"]), "account": r["bank_account_no"], "row": i + 2,
        })
    rebates = []
    for i, r in enumerate(read_csv(RAW / "rebates.csv")):
        rebates.append({
            "rb": r["rebate_id"], "agency": r["agency_id"], "period": r["period_ym"],
            "perf": int(r["sales_performance_krw"]), "amount": int(r["rebate_amount_krw"]),
            "status": r["approval_status"], "approver": r["approver"],
            "pay_date": None if r["payment_date"] == "NONE" else r["payment_date"],
            "row": i + 2,
        })
    return {"agencies": agencies, "deposits": deposits, "rebates": rebates}


@lru_cache(maxsize=1)
def intake():
    return read_csv(INTAKE / "2026-06_정산요청.csv")


def mock_presets():
    with open(MOCK / "presets.json", encoding="utf-8") as f:
        return json.load(f)
