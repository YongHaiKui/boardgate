// W3 阶段2：按引脚绝对坐标连线并给导线命名网络
const out = { steps: [], errors: {} };
const PID = '3c432c320d48a2cc45ece02a2bca639611d95d8af1cd0065abdbf847b49d3b9f';
const BASE = { projectId: PID, schematicName: 'Schematic1', pageName: 'P1' };

const wires = [
  { line: [40, 100, 80, 100], net: '3V3', why: 'R1.pin1 引出电源' },
  { line: [120, 100, 280, 100], net: 'A', why: 'R1.pin2 → R2.pin1' },
  { line: [180, 40, 180, 100], net: 'A', why: 'C1.pin1 并入节点 A' },
  { line: [320, 100, 360, 100], net: 'GND', why: 'R2.pin2 接地' },
  { line: [220, 40, 220, 20], net: 'GND', why: 'C1.pin2 接地' },
];

out.wires = [];
for (const w of wires) {
  try {
    const r = await eda.sch_SourcePrimitiveWire.add({ ...BASE, line: w.line, net: w.net });
    out.wires.push({ net: w.net, result: r });
  } catch (e) { out.wires.push({ net: w.net, err: e.message }); }
}

await new Promise(r => setTimeout(r, 1500));

out.netlabels = [];
for (const nl of [
  { net: '3V3', x: 40, y: 100 },
  { net: 'A', x: 200, y: 100 },
  { net: 'GND', x: 360, y: 100 },
]) {
  try {
    const r = await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...BASE, net: nl.net, x: nl.x, y: nl.y });
    out.netlabels.push({ net: nl.net, result: r });
  } catch (e) { out.netlabels.push({ net: nl.net, err: e.message }); }
}

// 复核：源数据层读出所有器件（不依赖画布刷新）
try {
  const comps = await eda.sch_SourcePrimitiveComponent.get({ ...BASE });
  out.readback = Array.isArray(comps) ? comps.map(c => ({ id: c.id, designator: c.designator, value: c.properties?.Value })) : comps;
} catch (e) { out.errors.readback = e.message; }
return out;
