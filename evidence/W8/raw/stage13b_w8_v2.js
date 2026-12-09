// W8 v2：改焊盘网络、改小过孔外径、加一个过孔、删掉覆铜
const out = { steps: [] };
await eda.dmt_Project.waitForReady();
const info = await eda.dmt_Project.getCurrentProjectInfo();
const pcb = (info.data || []).map(b => b.pcb).filter(Boolean)[0];
await eda.dmt_EditorControl.openDocument(pcb.uuid);
out.docReady = await eda.dmt_EditorControl.waitForDocumentReady(pcb.uuid, 30000);

// 1) 焊盘 1 从 3V3 改挂 GND（几何不变 → 应识别为「网络变更」而不是删+增）
const pads = await eda.pcb_PrimitivePad.getAll();
const pad1 = pads.find(p => p.getState_PadNumber() === '1');
await eda.pcb_PrimitivePad.modify(pad1.getState_PrimitiveId(), { net: 'GND' });
out.pad = (await eda.pcb_PrimitivePad.getAll()).map(p => ({
  id: p.getState_PrimitiveId(), num: p.getState_PadNumber(), net: p.getState_Net(),
}));

// 2) 已有 GND 过孔外径 40 → 28 mil（环宽 10 → 4 mil，低于工艺下限）
const vias = await eda.pcb_PrimitiveVia.getAll();
const gndVia = vias.find(v => v.getState_Net() === 'GND');
await eda.pcb_PrimitiveVia.modify(gndVia.getState_PrimitiveId(), { diameter: 28 });
// 3) 新增一个 3V3 过孔（孔径 20、外径 40，环宽 10 mil 正常）
const newVia = await eda.pcb_PrimitiveVia.create('3V3', 4600, 3600, 20, 40);
out.via = (await eda.pcb_PrimitiveVia.getAll()).map(v => ({
  id: v.getState_PrimitiveId(), net: v.getState_Net(), hole: v.getState_HoleDiameter(), d: v.getState_Diameter(),
}));
out.newVia = newVia.getState_PrimitiveId();

// 4) 删掉顶层 GND 覆铜
const pours = await eda.pcb_PrimitivePour.getAll();
out.pourDeleted = await eda.pcb_PrimitivePour.delete(pours.map(p => p.getState_PrimitiveId()));
out.pours = (await eda.pcb_PrimitivePour.getAll()).length;

await eda.pcb_Document.save();
out.steps.push('saved');
return out;
