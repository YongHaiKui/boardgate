// 探针：先确认 PCB 文档能否打开并就绪，再尝试一条线
const out = { steps: [] };
await eda.dmt_Project.waitForReady();
const info = await eda.dmt_Project.getCurrentProjectInfo();
out.data = (info.data || []).map(b => ({ itemType: b.itemType, name: b.name, pcb: b.pcb?.uuid ?? null, schematic: b.schematic ?? null }));
const pcb = (info.data || []).map(b => b.pcb).filter(Boolean)[0];
if (!pcb) { out.err = 'no pcb object'; return out; }
try { out.open = await eda.dmt_EditorControl.openDocument(pcb.uuid); out.steps.push('open ok'); }
catch (e) { out.steps.push('open ERR ' + String(e)); }
try {
  out.docReady = await eda.dmt_EditorControl.waitForDocumentReady(pcb.uuid, 30000);
  out.steps.push('docReady ' + JSON.stringify(out.docReady));
} catch (e) { out.steps.push('docReady ERR ' + String(e)); }
try { out.persist = await eda.dmt_EditorControl.waitForPersistReady(); out.steps.push('persist ok'); }
catch (e) { out.steps.push('persist ERR ' + String(e)); }
try {
  const l = await eda.pcb_PrimitiveLine.create('', 1, 2000, 3000, 3200, 3000, 10, false);
  out.lineId = l?.getState_PrimitiveId?.() ?? null;
  out.steps.push('create ok');
  await eda.pcb_PrimitiveLine.delete([out.lineId]);
  out.steps.push('cleaned');
} catch (e) { out.steps.push('create ERR ' + String(e)); }
return out;
