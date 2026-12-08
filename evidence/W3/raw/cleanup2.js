// 先载入再删除：内核似乎要求工程已加载才允许删
const out = { steps: [] };
const strays = [
  '3c432c320d48a2cc45ece02a2bca639611d95d8af1cd0065abdbf847b49d3b9f',
  '620a227ecea60be4ecaaa91a674b71a2a51ce8c13c352b3d4d8bee6e8465d33b',
];
for (const uuid of strays) {
  const rec = { uuid: uuid.slice(0, 8) };
  try { rec.open = await eda.dmt_Project.openProject(uuid); } catch (e) { rec.errOpen = e.message; }
  try { await eda.dmt_Project.waitForReady(); } catch (e) {}
  try { rec.del = await eda.dmt_Project.deleteProject(uuid); } catch (e) { rec.errDel = e.message; }
  out.steps.push(rec);
}
try { await eda.dmt_Project.waitForReady(); } catch (e) {}
try {
  const list = await eda.dmt_Project.getAllProjectsUuid('C:\\Users\\20679\\Documents\\LCEDA-Pro\\projects');
  out.left = list.filter(u => strays.includes(u));
  out.total = list.length;
} catch (e) { out.errList = e.message; }
return out;
