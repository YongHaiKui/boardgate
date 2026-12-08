import json, sys
sys.path.insert(0, r"C:\Users\20679\DoubaoWork\chats\2026-12-08\new-chat-4\boardgate\src")
from boardgate.parse.records import read_documents
from pathlib import Path
p = Path(r"C:\Users\20679\DoubaoWork\chats\2026-12-08\new-chat-4\boardgate\tests\fixtures\w3_sample\sch\Schematic1\P1.esch2")
docs = read_documents(p)
page = [d for d in docs if d.doc_type == "SCH_PAGE"][0]
types = {}
for r in page.records:
    types[r.type] = types.get(r.type, 0) + 1
print("record types:", json.dumps(types, ensure_ascii=False))
for t in ("COMPONENT", "WIRE", "NETLABEL", "NET_LABEL", "ATTR"):
    for s in [r for r in page.records if r.type == t][:2]:
        print(t, "id=", s.id, "payload=", json.dumps(s.payload, ensure_ascii=False)[:800])
