import sys, json
sys.path.insert(0, r"C:\Users\20679\DoubaoWork\chats\2026-12-08\new-chat-4\boardgate\src")
from boardgate.parse.records import read_documents
from pathlib import Path
for tag, p in (("v1", r"C:\Users\20679\DoubaoWork\chats\2026-12-08\new-chat-4\boardgate\tests\fixtures\w3_sample\sch\Schematic1\P1.esch2"),
               ("v2", r"C:\Users\20679\DoubaoWork\chats\2026-12-08\new-chat-4\boardgate\tests\fixtures\w3_changed\sch\Schematic1\P1.esch2")):
    page = [d for d in read_documents(Path(p)) if d.doc_type == "SCH_PAGE"][0]
    for r in page.records:
        if r.type == "ATTR" and (r.payload or {}).get("key") in ("Supplier Footprint","Footprint","3D Model Title","Value"):
            print(tag, (r.payload or {}).get("parentId"), (r.payload or {}).get("key"), repr((r.payload or {}).get("value"))[:40])
    print("---")
