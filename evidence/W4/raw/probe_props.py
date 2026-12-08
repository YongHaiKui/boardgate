import json, sys
sys.path.insert(0, r"C:\Users\20679\DoubaoWork\chats\2026-12-08\new-chat-4\boardgate\src")
from boardgate.parse.records import read_documents
from pathlib import Path
for tag, p in (("v1", r"C:\Users\20679\DoubaoWork\chats\2026-12-08\new-chat-4\boardgate\tests\fixtures\w3_sample\sch\Schematic1\P1.esch2"),
               ("v2", r"C:\Users\20679\DoubaoWork\chats\2026-12-08\new-chat-4\boardgate\tests\fixtures\w3_changed\sch\Schematic1\P1.esch2")):
    page = [d for d in read_documents(Path(p)) if d.doc_type == "SCH_PAGE"][0]
    comps = [r for r in page.records if r.type == "COMPONENT" and r.payload]
    k0 = sorted(k for k in (comps[1].payload.get("attrs") or {}).keys())
    print(tag, "COMPONENT payload attrs keys:", k0)
    keys = [(r.payload or {}).get("key") for r in page.records if r.type == "ATTR" and (r.payload or {}).get("parentId") == str(comps[1].id)]
    print(tag, "该器件 ATTR keys:", keys)
