// W7 夹具：在 PCB1 上画三条不同线宽的真实走线并落盘
const out = { steps: [] };
await eda.dmt_Project.waitForReady();
const info = await eda.dmt_Project.getCurrentProjectInfo();
const pcb = (info.data || []).map(b => b.pcb).filter(Boolean)[0];
await eda.dmt_EditorControl.openDocument(pcb.uuid);
out.docReady = await eda.dmt_EditorControl.waitForDocumentReady(pcb.uuid, 30000);
out.copperLayers = await eda.pcb_Layer.getTheNumberOfCopperLayers();

const made = [];
for (const [net, x, w] of [['3V3', 2000, 6], ['GND', 2600, 10], ['A', 3200, 20]]) {
  try {
    const line = await eda.pcb_PrimitiveLine.create(net, 1, x, 3000, x + 1200, 3000, w, false);
    made.push({ net, width: w, id: line.getState_PrimitiveId(), gotWidth: line.getState_LineWidth() });
  } catch (e) { made.push({ net, width: w, err: String(e) }); }
}
out.made = made;
out.total = (await eda.pcb_PrimitiveLine.getAll()).length;
await eda.pcb_Document.save();
out.steps.push('saved');
return out;
