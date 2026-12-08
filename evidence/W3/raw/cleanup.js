// 清理建工程实验留下的两个单文件工程（.eprj2），只留真正的 eprj3 夹具
const out = {};
const stray = [
  { uuid: '3c432c320d48a2cc45ece02a2bca639611d95d8af1cd0065abdbf847b49d3b9f', why: 'createProject 传字符串 EPRJ3 落成 eprj2（实验残留）' },
  { uuid: '620a227ecea60be4ecaaa91a674b71a2a51ce8c13c352b3d4d8bee6e8465d33b', why: 'EPRJ3 大写字符串重复建工程（实验残留）' },
];
out.results = [];
for (const s of stray) {
  try { out.results.push({ uuid: s.uuid.slice(0, 8), del: await eda.dmt_Project.deleteProject(s.uuid) }); }
  catch (e) { out.results.push({ uuid: s.uuid.slice(0, 8), err: e.message }); }
}
out.projects = (await eda.dmt_Project.getAllProjectsUuid() || []).length;
return out;
