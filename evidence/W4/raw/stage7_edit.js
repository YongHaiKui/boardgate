// W4 准备：把夹具工程改出「第二版」，用真实 API 做设计演进（不手改文本）
const out = { steps: [] };
const PID = 'f0680570c53c4c1b99aef5071ee38a17f9c0c5db333f589cd8e620cc5527c3b7';
const SCH = 'Schematic1';
const PAGE = 'P1';
const BASE = { projectId: PID, schematicName: SCH, pageName: PAGE };

// 1) R2 改值 10k -> 4.7k（properties 是整表覆盖，必须先读全再替换，排除内部维护键）
const INTERNAL = new Set(['Symbol', 'SymbolName', 'Device', 'DeviceName', 'Devices', 'Footprint', 'FootprintName', 'Footprints', 'Unique ID']);
const r2 = await eda.sch_SourcePrimitiveComponent.get({ ...BASE, designator: 'R2' });
const r2v = r2.value || r2;
const props = {};
for (const [k, v] of Object.entries(r2v.properties || {})) {
  if (!INTERNAL.has(k)) props[k] = v;
}
props['Value'] = '4.7k';
const upd = await eda.sch_SourcePrimitiveComponent.update({ ...BASE, primitiveId: r2v.id || r2v.primitiveId, properties: props });
out.steps.push({ step: 'R2 改值', result: upd });
await new Promise(r => setTimeout(r, 1200));

// 2) 删掉去耦电容 C1，连带删它的两段导线
const c1 = await eda.sch_SourcePrimitiveComponent.get({ ...BASE, designator: 'C1' });
const c1v = c1.value || c1;
const rem = await eda.sch_SourcePrimitiveComponent.remove({ ...BASE, primitiveId: c1v.id || c1v.primitiveId, withWires: true });
out.steps.push({ step: '删除 C1', result: rem });
await new Promise(r => setTimeout(r, 1200));

// 3) 网络 A 改名 SENSE（改的是那个网络标签图元）
const nl = await eda.sch_SourcePrimitiveAttribute.updateNetLabel({ ...BASE, primitiveId: '57032183d31a0cf0', net: 'SENSE' });
out.steps.push({ step: 'A -> SENSE', result: nl });
await new Promise(r => setTimeout(r, 1200));

// 4) 新增 R3（10k，0603），接 3V3 与 GND
const r3 = await eda.sch_SourcePrimitiveComponent.add({
  ...BASE, libraryUuid: '0819f05c4eef4c71ace90d822a990e87', name: 'Res_0603',
  x: 200, y: 200, designator: 'R3', properties: { Value: '10k' },
});
out.steps.push({ step: '放 R3', result: r3 });
await new Promise(r => setTimeout(r, 800));
const geo = await eda.sch_SourcePin.getGeometry({ ...BASE, designator: 'R3' });
out.r3pins = geo;
const pins = (geo.value || geo);
const pinLeft = pins.find(p => p.side === 'left');
const pinRight = pins.find(p => p.side === 'right');
if (pinLeft && pinRight) {
  out.w302 = await eda.sch_SourcePrimitiveWire.add({ ...BASE, line: [pinLeft.x - 40, pinLeft.y, pinLeft.x, pinLeft.y], net: '3V3' });
  out.w3r3 = await eda.sch_SourcePrimitiveWire.add({ ...BASE, line: [pinRight.x, pinRight.y, pinRight.x + 40, pinRight.y], net: 'GND' });
  try { out.nl1 = await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...BASE, net: '3V3', x: pinLeft.x - 40, y: pinLeft.y }); } catch (e) { out.errNl1 = e.message; }
  try { out.nl2 = await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...BASE, net: 'GND', x: pinRight.x + 40, y: pinRight.y }); } catch (e) { out.errNl2 = e.message; }
}

// 5) 复核：器件清单
out.components = [];
for (const d of ['R1', 'R2', 'R3']) {
  const g = await eda.sch_SourcePrimitiveComponent.get({ ...BASE, designator: d });
  const gv = g.value || g;
  out.components.push({ designator: d, ok: !!gv?.properties, value: gv?.properties?.Value, id: gv?.id || gv?.primitiveId });
}
const c1again = await eda.sch_SourcePrimitiveComponent.get({ ...BASE, designator: 'C1' });
out.c1gone = !(c1again.ok === true) ? c1again.error?.code : 'still there';
return out;
