// 在 w7 工作副本的 PCB 上画三条真实走线，然后读回确认
const out = { steps: [] };
await eda.dmt_Project.waitForReady();
const info = await eda.dmt_Project.getCurrentProjectInfo();
const pcb = (info.data || []).map(b => b.pcb).filter(Boolean)[0];
out.pcbUuid = pcb?.uuid ?? null;
out.copperLayers = await eda.pcb_Layer.getTheNumberOfCopperLayers();
if (pcb?.uuid) {
  await eda.dmt_EditorControl.openDocument(pcb.uuid);
  out.docReady = await eda.dmt_EditorControl.waitForDocumentReady(pcb.uuid, 30000);
  out.steps.push('pcb doc opened');
}

const made = [];
// 三条不同线宽的顶层走线（单位 mil；层 1 = 顶层铜）
for (const [net, x, w] of [['3V3', 2000, 6], ['GND', 2600, 10], ['A', 3200, 20]]) {
  const line = await eda.pcb_PrimitiveLine.create(net, 1, x, 3000, x + 1200, 3000, w, false);
  made.push({
    net, width: w,
    id: line?.getState_PrimitiveId?.() ?? null,
  });
}
out.made = made;
out.allLines = (await eda.pcb_PrimitiveLine.getAll()).length;

await eda.dmt_EditorControl.waitForPersistReady?.();
out.persistDiff = (await eda.dmt_EditorControl.waitForPersistReady?.())?.ok ?? null;
return out;
