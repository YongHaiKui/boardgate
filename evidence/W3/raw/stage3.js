// W3 阶段3：用内核值 'eprj3' 建文件夹格式工程，确认落盘形态
const out = { tried: [] };
let pid = null;
for (const fmt of ['eprj3', 'EPRJ3']) {
  try {
    const r = await eda.dmt_Project.createProject(
      'boardgate_w3_eprj3_' + fmt.toLowerCase(), undefined, undefined, undefined,
      'W3 器件与网络夹具（eprj3）', undefined, fmt
    );
    out.tried.push({ fmt, pid: r });
    if (r && !pid) pid = r;
  } catch (e) { out.tried.push({ fmt, err: e.message }); }
}
if (pid) {
  try { out.open = await eda.dmt_Project.openProject(pid); } catch (e) { out.errOpen = e.message; }
  try { await eda.dmt_Project.waitForReady(); } catch (e) {}
  try {
    const info = await eda.dmt_Project.getProjectInfo(pid);
    out.info = info ? { friendlyName: info.friendlyName, name: info.name, uuid: info.uuid } : null;
  } catch (e) { out.errInfo = e.message; }
  try { out.current = await eda.dmt_Project.getCurrentProjectInfo().then(i => i?.friendlyName); } catch (e) {}
  try { out.schUuid = await eda.dmt_Schematic.createSchematic(); } catch (e) { out.errSch = e.message; }
  if (out.schUuid) {
    const si = await eda.dmt_Schematic.getSchematicInfo(out.schUuid);
    out.schematicName = si?.name;
    out.pages = (si?.page || []).map(p => p.name);
  }
  out.projectId = pid;
}
return out;
