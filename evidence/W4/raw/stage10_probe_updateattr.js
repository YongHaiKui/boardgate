// 试探 updateAttribute 的参数形状（对 R3 做无副作用的写入：Value 仍写 10k）
const PID = 'f0680570c53c4c1b99aef5071ee38a17f9c0c5db333f589cd8e620cc5527c3b7';
const BASE = { projectId: PID, schematicName: 'Schematic1', pageName: 'P1' };
const out = { attempts: [] };
const variants = [
  { label: 'key/value', opts: { ...BASE, primitiveId: '4907327fb5037388', key: 'Value', value: '10k' } },
  { label: 'attrKey/attrValue', opts: { ...BASE, primitiveId: '4907327fb5037388', attrKey: 'Value', attrValue: '10k' } },
  { label: 'key+value+show', opts: { ...BASE, primitiveId: '4907327fb5037388', key: 'Value', value: '10k', keyVisible: false, valueVisible: true } },
];
for (const v of variants) {
  try { out.attempts.push({ label: v.label, r: await eda.sch_SourcePrimitiveComponent.updateAttribute(v.opts) }); }
  catch (e) { out.attempts.push({ label: v.label, err: e.message }); }
}
return out;
