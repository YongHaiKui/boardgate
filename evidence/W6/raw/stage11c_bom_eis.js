// 在带 PCB 的真实工程上导出 BOM（csv），摸清列结构
const out = { steps: [] };
try { await eda.dmt_Project.waitForReady(); out.steps.push('ready'); } catch (e) { out.steps.push('ready ERR ' + String(e)); }
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
out.schCount = (schs || []).length;
const target = (schs || [])[0];
out.targetName = target?.name ?? null;
out.pageCount = (target?.page || []).length;
const page = (target?.page || [])[0];
out.pageUuid = page?.uuid ?? null;
if (page?.uuid) {
  await eda.dmt_EditorControl.openDocument(page.uuid);
  out.docReady = await eda.dmt_EditorControl.waitForDocumentReady(page.uuid, 30000);
  out.consistent = (await eda.sch_Document.waitForAllDocsConsistent())?.ok ?? null;
}
let f = null;
try { f = await eda.sch_ManufactureData.getBomFile('eis_bom', 'csv'); out.steps.push('bom ' + (f ? 'got' : 'null')); }
catch (e) { out.steps.push('bom ERR ' + String(e)); }
if (f) {
  out.size = f.size ?? null;
  const buf = await f.arrayBuffer();
  out.headHex = Array.from(new Uint8Array(buf.slice(0, 6))).map(b => b.toString(16).padStart(2, '0')).join(' ');
  const text = new TextDecoder('utf-8').decode(buf);
  out.lines = text.split(/\r?\n/).length;
  out.text = text;
}
return out;
