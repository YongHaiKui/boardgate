// W7 第二版 PCB：改细两条线 + 底层新增一条，落盘
const out = { steps: [] };
await eda.dmt_Project.waitForReady();
const info = await eda.dmt_Project.getCurrentProjectInfo();
const pcb = (info.data || []).map(b => b.pcb).filter(Boolean)[0];
await eda.dmt_EditorControl.openDocument(pcb.uuid);
out.docReady = await eda.dmt_EditorControl.waitForDocumentReady(pcb.uuid, 30000);

const all = await eda.pcb_PrimitiveLine.getAll();
out.before = all.map(l => ({ id: l.getState_PrimitiveId(), net: l.getState_Net(), w: l.getState_LineWidth() }));

// 3V3 由 6mil 改 4mil（低于工艺下限）；GND 由 10mil 改 8mil
for (const line of all) {
  const net = line.getState_Net();
  if (net === '3V3') await eda.pcb_PrimitiveLine.modify(line.getState_PrimitiveId(), { lineWidth: 4 });
  if (net === 'GND' && line.getState_Layer() === 1) await eda.pcb_PrimitiveLine.modify(line.getState_PrimitiveId(), { lineWidth: 8 });
}
// 底层新增一条 GND 走线（几何是新的 → 差分应报「新增走线」）
const added = await eda.pcb_PrimitiveLine.create('GND', 2, 2000, 4200, 3600, 4200, 12, false);
out.added = { id: added.getState_PrimitiveId(), width: added.getState_LineWidth() };

out.after = (await eda.pcb_PrimitiveLine.getAll()).map(l => ({
  id: l.getState_PrimitiveId(), net: l.getState_Net(), layer: l.getState_Layer(), w: l.getState_LineWidth(),
}));
await eda.pcb_Document.save();
out.steps.push('saved');
return out;
