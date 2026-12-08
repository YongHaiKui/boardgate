// W3 阶段4：在 eprj3 工程里放器件 + 连线 + 网络标签
const PID = 'f0680570c53c4c1b99aef5071ee38a17f9c0c5db333f589cd8e620cc5527c3b7';
const SCH = 'Schematic1';
const PAGE = 'P1';
const LIB = '0819f05c4eef4c71ace90d822a990e87';
const BASE = { projectId: PID, schematicName: SCH, pageName: PAGE };
const out = { placed: [], wires: [], netlabels: [], errors: {} };

const plan = [
  { name: 'Res_0603', designator: 'R1', value: '10k', x: 100, y: 100 },
  { name: 'Res_0603', designator: 'R2', value: '10k', x: 300, y: 100 },
  { name: 'CAP_0402', designator: 'C1', value: '100nF', x: 200, y: 40 },
];
for (const p of plan) {
  try {
    const r = await eda.sch_SourcePrimitiveComponent.add({
      ...BASE, libraryUuid: LIB, name: p.name, x: p.x, y: p.y,
      designator: p.designator, properties: { Value: p.value },
    });
    out.placed.push({ designator: p.designator, r });
  } catch (e) { out.placed.push({ designator: p.designator, err: e.message }); }
}
await new Promise(r => setTimeout(r, 1200));

for (const w of [
  { line: [40, 100, 80, 100], net: '3V3' },
  { line: [120, 100, 280, 100], net: 'A' },
  { line: [180, 40, 180, 100], net: 'A' },
  { line: [320, 100, 360, 100], net: 'GND' },
  { line: [220, 40, 220, 20], net: 'GND' },
]) {
  try { out.wires.push({ net: w.net, r: await eda.sch_SourcePrimitiveWire.add({ ...BASE, line: w.line, net: w.net }) }); }
  catch (e) { out.wires.push({ net: w.net, err: e.message }); }
}
await new Promise(r => setTimeout(r, 800));

for (const nl of [{ net: '3V3', x: 40, y: 100 }, { net: 'A', x: 200, y: 100 }, { net: 'GND', x: 360, y: 100 }]) {
  try { out.netlabels.push({ net: nl.net, r: await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...BASE, net: nl.net, x: nl.x, y: nl.y }) }); }
  catch (e) { out.netlabels.push({ net: nl.net, err: e.message }); }
}

// 源数据回读（按 designator 查单个器件，验证属性落库）
out.readback = [];
for (const d of ['R1', 'R2', 'C1']) {
  try {
    const c = await eda.sch_SourcePrimitiveComponent.get({ ...BASE, designator: d });
    const v = c?.ok ? c.value : c;
    out.readback.push({ designator: d, id: v?.id || v?.primitiveId, props: v?.properties || null });
  } catch (e) { out.readback.push({ designator: d, err: e.message }); }
}
return out;
