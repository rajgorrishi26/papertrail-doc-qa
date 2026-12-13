# Diagnose the Z.ai SQL-gen empty-content failure:
# replicates the service's EXACT SQL-gen prompt (from qa_service.py) and
# reports where the model's answer lands (content vs reasoning) + usage.
import json
import re
import urllib.request

source = open(r"D:\Rishii\Projects\Multi-Modal Document ETL and Citation-Verified Q&A\backend\app\services\qa_service.py", encoding="utf-8").read()
m = re.search(r'SQL_SYSTEM_PROMPT = """(.*?)"""', source, re.S)
system_prompt = m.group(1)
print("system prompt chars:", len(system_prompt))

key = None
for line in open(r"D:\Rishii\Projects\Multi-Modal Document ETL and Citation-Verified Q&A\.env", encoding="utf-8"):
    if line.startswith("ZAI_API_KEY="):
        key = line.split("=", 1)[1].strip()

body = {
    "model": "glm-5.3-flash",
    "max_tokens": 1500,
    "reasoning": {"effort": "low"},
    "messages": [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": (
            "View vw_qa_cells(table_id, table_title, document_id, doc_filename, page_number, "
            "row_index, col_index, column_name, value_text, value_numeric). Question: What was "
            "Alpha Corp operating expense in 2022? Data: table_title 'Operating Expenses', rows "
            "Alpha Corp/Beta Industries/Gamma LLC, columns Company/2021/2022/2023."
        )},
    ],
}
req = urllib.request.Request(
    "https://api.z.ai/api/paas/v4/chat/completions",
    data=json.dumps(body).encode("utf-8"),
    headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    method="POST",
)
try:
    resp = json.loads(urllib.request.urlopen(req, timeout=120).read().decode("utf-8"))
    choice = resp["choices"][0]
    msg = choice["message"]
    print("finish_reason:", choice.get("finish_reason"))
    print("message keys:", list(msg.keys()))
    content = msg.get("content")
    print("content is None:", content is None, "| len:", len(content or ""))
    print("content preview:", (content or "")[:400].replace("\n", " / "))
    rc = msg.get("reasoning_content")
    print("reasoning_content len:", len(rc or ""))
    if resp.get("usage"):
        print("usage:", resp["usage"])
except Exception as e:
    print("REQUEST FAILED:", type(e).__name__, str(e)[:300])
    try:
        print("error body:", e.read().decode("utf-8")[:300])
    except Exception:
        pass
