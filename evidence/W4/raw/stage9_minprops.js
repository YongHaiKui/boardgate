// 把 R2 的属性表恢复成「最小集 + 新值」，避免整表覆盖把库默认值（0603 / 3D 模型）写进工程，
// 那样会在差分里造出一条假的「封装 None → 0603」变更
const PID = 'f0680570c53c4c1b99aef5071ee38a17f9c0c5db333f589cd8e620cc5527c3b7';
const BASE = { projectId: PID, schematicName: 'Schematic1', pageName: 'P1' };
const out = {};
const r2 = await eda.sch_SourcePrimitiveComponent.get({ ...BASE, designator: 'R2' });
const v = r2.value || r2;
out.upd = await eda.sch_SourcePrimitiveComponent.update({
  ...BASE,
  primitiveId: v.id || v.primitiveId,
  properties: { Designator: 'R2', Value: '4.7k', Name: '={Value}', 'Add into BOM': 'yes', 'Convert to PCB': 'yes' },
});
await new Promise(r => setTimeout(r, 1000));
const again = await eda.sch_SourcePrimitiveComponent.get({ ...BASE, designator: 'R2' });
const v2 = again.value || again;
out.after = { value: v2?.properties?.Value, fp: v2?.properties?.['Supplier Footprint'], title: v2?.properties?.['3D Model Title'] };
return out;
