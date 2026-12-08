import json, sys
sys.path.insert(0, r"C:\Users\20679\DoubaoWork\chats\2026-12-08\new-chat-4\boardgate\src")
from boardgate.parse.records import read_documents
from pathlib import Path
p = Path(r"C:\Users\20679\Documents\LCEDA-Pro\projects\boardgate_w3_eprj3_eprj3\sch\Schematic1\P1.esch2")
page = [d for d in read_documents(p) if d.doc_type == "SCH_PAGE"][0]
attrs = {}
for r in page.records:
    if r.type == "ATTR":
        attrs.setdefault((r.payload or {}).get("parentId"), {})[(r.payload or {}).get("key")] = (r.payload or {}).get("value")
for r in page.records:
    if r.type == "COMPONENT":
        a = attrs.get(str(r.id), {})
        if not a.get("Designator"):
            print("COMPONENT", r.id, json.dumps(r.payload, ensure_ascii=False)[:300])
            print("   attrs:", json.dumps({k:v for k,v in a.items() if k in ('Symbol','Device','Designator','Value','Name','Description')}, ensure_ascii=False))
    if r.type == "WIRE":
        a = attrs.get(str(r.id), {})
        if "NET" not in a:
            print("WIRE(no NET)", r.id, json.dumps(r.payload, ensure_ascii=False)[:200])
