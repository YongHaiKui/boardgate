// 给 R3 接线：getGeometry 只认 primitiveId
const PID = 'f0680570c53c4c1b99aef5071ee38a17f9c0c5db333f589cd8e620cc5527c3b7';
const BASE = { projectId: PID, schematicName: 'Schematic1', pageName: 'P1' };
const out = {};
const geo = await eda.sch_SourcePin.getGeometry({ ...BASE, primitiveId: '4907327fb5037388' });
out.pins = Array.isArray(geo?.value) ? geo.value.map(p => ({ n: p.pinNumber, side: p.side, x: p.x, y: p.y })) : geo;
const pins = geo?.value || [];
const left = pins.find(p => p.side === 'left');
const right = pins.find(p => p.side === 'right');
if (left && right) {
  out.w1 = await eda.sch_SourcePrimitiveWire.add({ ...BASE, line: [left.x - 40, left.y, left.x, left.y], net: '3V3' });
  out.w2 = await eda.sch_SourcePrimitiveWire.add({ ...BASE, line: [right.x, right.y, right.x + 40, right.y], net: 'GND' });
  try { out.nl1 = await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...BASE, net: '3V3', x: left.x - 40, y: left.y }); } catch (e) { out.errNl1 = e.message; }
  try { out.nl2 = await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...BASE, net: 'GND', x: right.x + 40, y: right.y }); } catch (e) { out.errNl2 = e.message; }
}
return out;
