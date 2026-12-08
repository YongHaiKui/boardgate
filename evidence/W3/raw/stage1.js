// W3 阶段1：建 EPRJ3 工程 → 建原理图 → 放 3 个真实库器件 → 读引脚几何
const out = { steps: [], errors: {} };
const LIB = '0819f05c4eef4c71ace90d822a990e87'; // 系统库

let pid = null;
for (const fmt of ['EPRJ3', 'eprj3', undefined]) {
  try {
    pid = await eda.dmt_Project.createProject(
      'boardgate_w3_sample', undefined, undefined, undefined,
      'W3 器件与网络夹具', undefined, fmt
    );
    if (pid) { out.steps.push('createProject:' + fmt + '->' + pid); break; }
  } catch (e) { out.errors['create_' + String(fmt)] = e.message; }
}

if (pid) {
  try { const r = await eda.dmt_Project.openProject(pid); out.steps.push('openProject:' + JSON.stringify(r)); }
  catch (e) { out.errors.openProject = e.message; }
  try { await eda.dmt_Project.waitForReady(); out.steps.push('ready'); }
  catch (e) { out.errors.waitReady = e.message; }

  let info = null;
  try { info = await eda.dmt_Project.getCurrentProjectInfo(); out.current = info ? info.friendlyName : null; }
  catch (e) { out.errors.current = e.message; }

  let schUuid = null;
  try { schUuid = await eda.dmt_Schematic.createSchematic(); out.steps.push('createSchematic:' + schUuid); }
  catch (e) { out.errors.createSchematic = e.message; }

  if (schUuid) {
    try {
      const si = await eda.dmt_Schematic.getSchematicInfo(schUuid);
      out.schematicName = si?.name;
      out.pages = (si?.page || []).map(p => p.name);
    } catch (e) { out.errors.schInfo = e.message; }
  }

  const plc = [];
  const plan = [
    { name: 'Res_0603', designator: 'R1', value: '10k', x: 100, y: 100 },
    { name: 'Res_0603', designator: 'R2', value: '10k', x: 300, y: 100 },
    { name: 'CAP_0402', designator: 'C1', value: '100nF', x: 200, y: 40 },
  ];
  for (const p of plan) {
    try {
      const r = await eda.sch_SourcePrimitiveComponent.add({
        projectId: pid, schematicName: out.schematicName, pageName: out.pages?.[0],
        libraryUuid: LIB, name: p.name, x: p.x, y: p.y,
        designator: p.designator, properties: { Value: p.value },
      });
      plc.push({ designator: p.designator, result: r });
    } catch (e) { plc.push({ designator: p.designator, err: e.message }); }
  }
  out.placed = plc;
  await new Promise(r => setTimeout(r, 1200));

  const geo = [];
  for (const p of plc) {
    const id = p.result?.value?.primitiveId || p.result?.primitiveId || p.result?.value?.id;
    if (!id) { geo.push({ designator: p.designator, skipped: 'no primitiveId' }); continue; }
    try {
      const g = await eda.sch_SourcePin.getGeometry({
        projectId: pid, schematicName: out.schematicName, pageName: out.pages?.[0], primitiveId: id,
      });
      geo.push({ designator: p.designator, id, geometry: g });
    } catch (e) { geo.push({ designator: p.designator, id, err: e.message }); }
  }
  out.pinGeometry = geo;
  out.projectId = pid;
}
return out;
