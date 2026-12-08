// W1 探针 A：创建 EPRJ3 工程并回读基本信息
const name = 'boardgate_w1_' + Date.now();
const uuid = await eda.dmt_Project.createProject(name, undefined, undefined, undefined, 'W1 探针工程');
await new Promise(r => eda.sys_Timer.setTimeoutTimer('d_' + Math.random(), 1500, r));
const info = await eda.dmt_Project.getProjectInfo(uuid);
const all = await eda.dmt_Project.getAllProjectsUuid();
return { uuid, name, info, projectCount: all ? all.length : null };
