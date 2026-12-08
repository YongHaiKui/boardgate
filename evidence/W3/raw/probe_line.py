import json, sys
sys.path.insert(0, r"C:\Users\20679\DoubaoWork\chats\2026-12-08\new-chat-4\boardgate\src")
from boardgate.parse.records import read_documents
from pathlib import Path
p = Path(r"C:\Users\20679\DoubaoWork\chats\2026-12-08\new-chat-4\boardgate\tests\fixtures\w3_sample\sch\Schematic1\P1.esch2")
page = [d for d in read_documents(p) if d.doc_type == "SCH_PAGE"][0]
for r in [x for x in page.records if x.type == "LINE"][:3]:
    print("LINE id=", r.id, json.dumps(r.payload, ensure_ascii=False)[:600])
print("--- 含 3V3 的行 ---")
for i, ln in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
    if "3V3" in ln or "netLabel" in ln.lower() or "NETLABEL" in ln:
        print(i, ln[:600])
