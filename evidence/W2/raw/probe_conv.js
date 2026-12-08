// W2 探针：.eprj2 工程被无头打开后的实际状态
const out = { steps: [] };
const S = eda.dmt_Project;
try {
  const cur = await S.getCurrentProjectInfo();
  out.current = cur ? { friendlyName: cur.friendlyName, uuid: cur.uuid, format: cur.format, path: cur.path } : null;
} catch (e) { out.errCurrent = e.message; }
try {
  const list = await S.getAllProjectsUuid();
  out.allProjects = Array.isArray(list) ? list.length : list;
  out.projects = list;
} catch (e) { out.errAll = e.message; }
try {
  const info = await S.getProjectInfo();
  out.projectInfo = info;
} catch (e) { out.errInfo = e.message; }
try {
  const schematics = await eda.dmt_Schematic.getAllSchematicsInfo();
  out.schematics = (schematics || []).map(s => ({ name: s.name, uuid: s.uuid, pages: (s.page || []).map(p => p.name) }));
} catch (e) { out.errSch = e.message; }
return out;
