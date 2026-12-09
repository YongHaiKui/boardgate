// W8 v1：在 w7 工程上加焊盘 / 过孔 / 覆铜
const out = { steps: [] };
await eda.dmt_Project.waitForReady();
const info = await eda.dmt_Project.getCurrentProjectInfo();
const pcb = (info.data || []).map(b => b.pcb).filter(Boolean)[0];
await eda.dmt_EditorControl.openDocument(pcb.uuid);
out.docReady = await eda.dmt_EditorControl.waitForDocumentReady(pcb.uuid, 30000);

// 1) 顶层贴片焊盘 60x60 圆，挂 3V3
const smd = await eda.pcb_PrimitivePad.create(1, '1', 4000, 3000, 0, ['ELLIPSE', 60, 60], '3V3', null);
out.pad_smd = { id: smd.getState_PrimitiveId(), layer: smd.getState_Layer(), net: smd.getState_Net() };

// 2) 多层通孔焊盘 80x80，孔径 35 mil，金属化
const thru = await eda.pcb_PrimitivePad.create(12, '2', 5000, 3000, 0, ['ELLIPSE', 80, 80], 'GND', ['ROUND', 35], 0, 0, 0, true);
out.pad_thru = { id: thru.getState_PrimitiveId(), layer: thru.getState_Layer(), net: thru.getState_Net() };

// 3) 过孔：孔径 20 mil、外径 40 mil（环宽 10 mil），挂 GND
const via = await eda.pcb_PrimitiveVia.create('GND', 4000, 3600, 20, 40);
out.via = { id: via.getState_PrimitiveId(), hole: via.getState_HoleDiameter(), diameter: via.getState_Diameter() };

// 4) 顶层 GND 覆铜：实心、不保留孤岛、优先级 5、线宽 10 mil
const polygon = eda.pcb_MathPolygon.createPolygon(['R', 3800, 2800, 1600, 1200, 0, 0]);
const pour = await eda.pcb_PrimitivePour.create('GND', 1, polygon, 'solid', false, 'GND_TOP', 5, 10, false);
out.pour = {
  id: pour.getState_PrimitiveId(), net: pour.getState_Net(), layer: pour.getState_Layer(),
  method: pour.getState_PourFillMethod(), priority: pour.getState_PourPriority(),
  name: pour.getState_PourName(),
};

out.pads = (await eda.pcb_PrimitivePad.getAll()).map(p => ({
  id: p.getState_PrimitiveId(), num: p.getState_PadNumber(), layer: p.getState_Layer(), net: p.getState_Net(),
}));
out.vias = (await eda.pcb_PrimitiveVia.getAll()).map(v => ({
  id: v.getState_PrimitiveId(), net: v.getState_Net(), hole: v.getState_HoleDiameter(), d: v.getState_Diameter(),
}));
out.pours = (await eda.pcb_PrimitivePour.getAll()).map(p => ({
  id: p.getState_PrimitiveId(), net: p.getState_Net(), layer: p.getState_Layer(),
}));

await eda.pcb_Document.save();
out.steps.push('saved');
return out;
