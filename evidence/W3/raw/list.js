// 核对工程列表与残留工程是否仍登记在内核里
const out = {};
try {
  const proj = await eda.dmt_Project.getCurrentProjectInfo();
  out.teamUuid = proj?.teamUuid;
  out.pid = proj?.uuid;
} catch (e) { out.errInfo = e.message; }
try {
  const teams = await eda.dmt_Team.getAllTeamsInfo();
  out.teams = (teams || []).map(t => ({ uuid: t.uuid, name: t.name }));
} catch (e) { out.errTeams = e.message; }
try {
  const list = await eda.dmt_Project.getAllProjectsUuid(out.teamUuid);
  out.projectUuids = list;
  out.hasStray = {
    a: (list || []).includes('3c432c320d48a2cc45ece02a2bca639611d95d8af1cd0065abdbf847b49d3b9f'),
    b: (list || []).includes('620a227ecea60be4ecaaa91a674b71a2a51ce8c13c352b3d4d8bee6e8465d33b'),
    fixture: (list || []).includes('f0680570c53c4c1b99aef5071ee38a17f9c0c5db333f589cd8e620cc5527c3b7'),
  };
} catch (e) { out.errList = e.message; }
return out;
