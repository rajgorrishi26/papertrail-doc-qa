# Re-run of the 4 eval failures after the tuning fixes (max_tokens 8000 +
# router signals), with q12's expectation CORRECTED: the document
# legitimately names the CEO — the original "REFUSE" expectation was wrong.
import json
import time
import urllib.request

BASE = "http://localhost:8000/api"
token = open(r"C:\Users\SHREE\AppData\Local\Temp\pt_token.txt").read().strip()
HEADERS = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}

QUESTIONS = [
    ("How much did revenue grow compared to FY2024?", "36.6 43.9", "table"),
    ("Which product line generated the highest revenue in FY2025?", "Insight Cloud 41.2", "table"),
    ("Which key customers are listed for DataBridge?", "Meridian Freight Okra Foods", "table"),
    ("Who is the CEO of the company?", "Maria Santos", "text"),
]

results = []
for index, (question, expected, kind) in enumerate(QUESTIONS, start=1):
    started = time.time()
    body = json.dumps({"question": question}).encode("utf-8")
    request = urllib.request.Request(BASE + "/queries", data=body, headers=HEADERS, method="POST")
    answer_parts, route, refused, error = [], "", False, ""
    try:
        with urllib.request.urlopen(request, timeout=240) as response:
            event = None
            for raw in response:
                line = raw.decode("utf-8").rstrip("\n")
                if line.startswith("event:"):
                    event = line.split(":", 1)[1].strip()
                elif line.startswith("data:"):
                    try:
                        payload = json.loads(line.split(":", 1)[1].strip())
                    except json.JSONDecodeError:
                        continue
                    if event == "delta":
                        answer_parts.append(payload.get("text", ""))
                    elif event == "error":
                        error = payload.get("message", "error")
                    elif event == "done":
                        refused = payload.get("refused", False)
    except Exception as exc:
        error = str(exc)[:120]
    answer = "".join(answer_parts)
    latency = int((time.time() - started) * 1000)
    flat = answer.replace(",", "").lower()
    wanted = expected.replace(",", "").lower().split()
    hits = sum(1 for word in wanted if word in flat)
    score = round(hits / max(len(wanted), 1), 2)
    results.append({"question": question, "route": route, "refused": refused,
                    "answer": answer[:300], "score": score, "latency_ms": latency, "error": error})
    print(f"[{kind:5}] route={route:5} score={score} refused={refused} {latency}ms | {question[:50]}")
    print(f"        answer: {answer[:200]}")
    if error:
        print(f"        error: {error}")

total = sum(r["score"] for r in results)
print(f"\nRE-RUN TOTAL: {total}/4")
json.dump(results, open(r"D:\Rishii\Projects\Multi-Modal Document ETL and Citation-Verified Q&A\tests\reports\m7_eval_rerun.json", "w"), indent=1)
