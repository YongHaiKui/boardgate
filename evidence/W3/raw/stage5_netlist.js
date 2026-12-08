// W3 阶段5：导出 Protel2 网表当作连通性真值
const out = { steps: [] };
const proj = await eda.dmt_Project.getCurrentProjectInfo();
out.current = proj?.friendlyName;
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
out.schematics = (schs || []).map(s => ({ name: s.name, pages: (s.page || []).map(p => p.name) }));

const page = schs?.[0]?.page?.[0];
if (page) {
  await eda.dmt_EditorControl.openDocument(page.uuid);
  out.docReady = await eda.dmt_EditorControl.waitForDocumentReady(page.uuid, 30000);
  out.consistent = (await eda.sch_Document.waitForAllDocsConsistent())?.ok ?? null;
}

const f = await eda.sch_ManufactureData.getNetlistFile('w3_netlist', 'Protel2');
if (!f) { out.err = 'no file'; return out; }
const text = new TextDecoder('utf-8').decode(await f.arrayBuffer());
out.size = f.size;
out.head = text.slice(0, 400);
out.text = text;
return out;
