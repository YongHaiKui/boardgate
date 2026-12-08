// W3 阶段6：删掉误建的空原理图 Schematic1_1，让夹具只保留一张含器件的图
const out = {};
const schUuid = '528ed292027bc959';
try { out.del = await eda.dmt_Schematic.deleteSchematic(schUuid); } catch (e) { out.errDel = e.message; }
const all = await eda.dmt_Schematic.getAllSchematicsInfo();
out.after = (all || []).map(s => ({ uuid: s.name === 'Schematic1' ? null : s.uuid, name: s.name, pages: (s.page || []).map(p => p.name) }));
return out;
