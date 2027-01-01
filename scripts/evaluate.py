import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app import access, journal
from app.gateway import CACHE
from app.main import app


def main() -> None:
    journal.DB = Path("reports/evaluation.sqlite3")
    journal.DB.parent.mkdir(exist_ok=True)
    client = TestClient(app, base_url="http://127.0.0.1")
    client.post("/access/pair", json={"code":access.pair_code()}).raise_for_status()
    passed = 0
    rows = []
    for line in Path("evals/requests.jsonl").read_text(encoding="utf-8").splitlines():
        case = json.loads(line)
        CACHE.clear()
        request = {k: v for k, v in case.items() if k not in {"id", "expected_model", "expected_region"}}
        request["user_id"] = "eval-user"
        response = client.post("/v1/chat/completions", json=request)
        result = response.json()
        ok = True
        if response.status_code != 200:
            ok = False
            actual = f"HTTP {response.status_code}"
        else:
            actual = f"{result['model']} / {result['provider_region']}"
        if "expected_model" in case and response.status_code == 200:
            ok = ok and result["model"] == case["expected_model"]
        if "expected_region" in case and response.status_code == 200:
            ok = ok and result["provider_region"] == case["expected_region"]
        passed += ok
        rows.append(f"| {case['id']} | {case.get('expected_model', case.get('expected_region'))} | {actual} | {'PASS' if ok else 'FAIL'} |")
    report = "# Gateway cost-quality evaluation\n\nThe deterministic regression set validates economy routing, EU residency, and cascade fallback.\n\n| Case | Expected | Actual | Result |\n|---|---|---|---|\n" + "\n".join(rows) + f"\n\n**Route contract match:** {passed}/6 ({passed / 6:.0%})\n\n## Portfolio boundary\n\nThe demo reports configured pricing and estimated cost. A production report should join these traces with real project evals, quality scores, provider invoices, p95 latency, and cache hit distributions before claiming savings.\n"
    Path("reports").mkdir(exist_ok=True)
    Path("reports/latest-eval.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
