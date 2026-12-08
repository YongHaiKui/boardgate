// 导出第二版网表
const out = {};
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const target = (schs || []).find(s => s.name === 'Schematic1') || schs?.[0];
const page = target?.page?.[0];
await eda.dmt_EditorControl.openDocument(page.uuid);
out.docReady = await eda.dmt_EditorControl.waitForDocumentReady(page.uuid, 30000);
out.consistent = (await eda.sch_Document.waitForAllDocsConsistent())?.ok ?? null;
const f = await eda.sch_ManufactureData.getNetlistFile('w4_netlist', 'Protel2');
if (!f) { out.err = 'no file'; return out; }
const text = new TextDecoder('utf-8').decode(await f.arrayBuffer());
out.size = f.size;
out.text = text;
return out;
