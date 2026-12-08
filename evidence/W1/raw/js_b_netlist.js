// W1 探针 B：建原理图 → 导出网表两次 → 比对确定性
const out = { steps: [] };
try {
  out.current = (await eda.dmt_Project.getCurrentProjectInfo())?.friendlyName ?? null;

  const schUuid = await eda.dmt_Schematic.createSchematic();
  out.steps.push('createSchematic:' + schUuid);
  await eda.dmt_Project.waitForReady();
  const schInfo = await eda.dmt_Schematic.getSchematicInfo(schUuid);
  out.schematic = { name: schInfo?.name, pages: (schInfo?.page || []).map(p => p.name) };

  async function grab(fileName) {
    const f = await eda.sch_ManufactureData.getNetlistFile(fileName, 'Protel2');
    if (!f) return { ok: false, err: 'undefined file' };
    let text = null;
    try {
      const ab = await f.arrayBuffer();
      text = new TextDecoder('utf-8').decode(ab);
    } catch (e) { return { ok: false, err: 'read:' + e.message, size: f.size }; }
    return { ok: true, size: f.size, len: text.length, text };
  }

  const a = await grab('w1_netlist_a');
  const b = await grab('w1_netlist_b');
  out.netlistA = { ok: a.ok, size: a.size, err: a.err };
  out.netlistB = { ok: b.ok, size: b.size, err: b.err };
  if (a.ok && b.ok) {
    out.identical = (a.text === b.text);
    out.lenEqual = (a.text.length === b.text.length);
    out.headA = a.text.slice(0, 240);
    out.headB = b.text.slice(0, 240);
  }

  // BOM 也试一次
  try {
    const bom = await eda.sch_ManufactureData.getBomFile('w1_bom');
    out.bom = bom ? { size: bom.size, name: bom.name } : 'undefined';
  } catch (e) { out.bom = 'err:' + e.message; }
} catch (e) {
  out.error = e.message;
}
return out;
