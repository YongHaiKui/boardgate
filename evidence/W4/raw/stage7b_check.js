// 检查上一步改动落地情况 + 用正确结构拿 R3 引脚
const PID = 'f0680570c53c4c1b99aef5071ee38a17f9c0c5db333f589cd8e620cc5527c3b7';
const BASE = { projectId: PID, schematicName: 'Schematic1', pageName: 'P1' };
const out = { comps: {}, geom: null, wires: [] };

for (const d of ['R1', 'R2', 'C1', 'R3']) {
  const g = await eda.sch_SourcePrimitiveComponent.get({ ...BASE, designator: d });
  const okFlag = g?.ok;
  const v = g?.value ?? g;
  out.comps[d] = okFlag === false
    ? { missing: g.error?.code }
    : { ok: okFlag, id: v?.id ?? v?.primitiveId, value: v?.properties?.Value };
}

const geo = await eda.sch_SourcePin.getGeometry({ ...BASE, designator: 'R3' });
out.geomRaw = geo;
const pins = Array.isArray(geo) ? geo : (Array.isArray(geo?.value) ? geo.value : null);
out.geom = pins ? pins.map(p => ({ pinNumber: p.pinNumber, side: p.side, x: p.x, y: p.y })) : 'unexpected shape';
return out;
