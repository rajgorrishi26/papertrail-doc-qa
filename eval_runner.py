# M7 eval runner: 12 questions against the user's northwind document,
# scored by expected-answer presence, written to the M7 Excel report.
import json
import time
import urllib.request

BASE = "http://localhost:8000/api"
token = open(r"C:\Users\SHREE\AppData\Local\Temp\pt_token.txt").read().strip()
HEADERS = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}

QUESTIONS = [
    ("What was the gross profit in FY2025 and FY2024?", "62.8 43.9", "table"),
    ("What was the total revenue in FY2025?", "94.0", "table"),
    ("What was the operating margin in FY2024?", "14.1", "table"),
    ("How much did revenue grow compared to FY2024?", "36.6", "table"),
    ("What was the net profit in FY2025?", "11.3", "table"),
    ("What was the earnings per share in FY2025 and FY2024?", "0.94 0.58", "table"),
    ("Which product line generated the highest revenue in FY2025?", "Insight Cloud", "table"),
    ("What is the revenue share of Forecast Pro?", "29.3", "table"),
    ("Who is the CTO of the company?", "Priya Raman", "text"),
    ("Which key customers are listed for DataBridge?", "Meridian Freight Okra Foods", "text"),
    ("What was the professional services revenue in FY2025?", "9.5", "table"),
    ("Who is the CEO of the company?", "REFUSE", "trap"),
]

results = []
for index, (question, expected, kind) in enumerate(QUESTIONS, start=1):
    started = time.time()
    body = json.dumps({"question": question}).encode("utf-8")
    request = urllib.request.Request(BASE + "/queries", data=body, headers=HEADERS, method="POST")
    answer_parts, route, degraded, refused, tokens_in, tokens_out, error = [], "", False, False, 0, 0, ""
    try:
        with urllib.request.urlopen(request, timeout=240) as response:
            event = None
            for raw in response:
                line = raw.decode("utf-8").rstrip("\n")
                if line.startswith("event:"):
                    event = line.split(":", 1)[1].strip()
                elif line.startswith("data:"):
                    data = line.split(":", 1)[1].strip()
                    try:
                        payload = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if event == "meta":
                        route, degraded = payload.get("route", ""), payload.get("degraded", False)
                    elif event == "delta":
                        answer_parts.append(payload.get("text", ""))
                    elif event == "error":
                        error = payload.get("message", "error")
                    elif event == "done":
                        refused = payload.get("refused", False)
                        tokens_in, tokens_out = payload.get("tokens_in", 0), payload.get("tokens_out", 0)
    except Exception as exc:
        error = str(exc)[:120]
    answer = "".join(answer_parts)
    latency = int((time.time() - started) * 1000)
    if kind == "trap":
        score = 1.0 if refused else 0.0
    else:
        flat = answer.replace(",", "").lower()
        wanted = [word for word in expected.replace(",", "").lower().split()]
        hits = sum(1 for word in wanted if word in flat)
        score = round(hits / max(len(wanted), 1), 2)
    results.append({
        "q": index, "question": question, "kind": kind, "route": route,
        "degraded": degraded, "refused": refused, "answer": answer[:400],
        "expected": expected, "score": score, "tokens_in": tokens_in,
        "tokens_out": tokens_out, "latency_ms": latency, "error": error,
    })
    print(f"q{index:>2} [{kind:5}] route={route:5} score={score} refused={refused} "
          f"{latency}ms | {question[:55]}")

total = sum(r["score"] for r in results)
print(f"\nTOTAL: {total}/{len(results)} = {round(total/len(results)*100, 1)}%")

json.dump(results, open(r"D:\Rishii\Projects\Multi-Modal Document ETL and Citation-Verified Q&A\tests\reports\m7_eval_results.json", "w"), indent=1)
print("results json written")
