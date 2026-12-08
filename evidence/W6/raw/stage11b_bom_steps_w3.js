// 分步定位：打开图页 → 等就绪 → 导出 BOM，每一步都把结果带出来
const out = { steps: [] };
try { await eda.dmt_Project.waitForReady(); out.steps.push('ready:true'); }
catch (e) { out.steps.push('ready:ERR ' + String(e)); }

const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
out.schCount = (schs || []).length;
const target = (schs || []).find(s => s.name === 'Schematic1') || (schs || [])[0];
out.targetName = target?.name ?? null;
out.pageCount = (target?.page || []).length;
const page = (target?.page || [])[0];
out.pageUuid = page?.uuid ?? null;
if (!page || !page.uuid) { out.steps.push('page missing'); return out; }

await eda.dmt_EditorControl.openDocument(page.uuid);
out.steps.push('opened');
out.docReady = await eda.dmt_EditorControl.waitForDocumentReady(page.uuid, 30000);
out.steps.push('docReady:' + JSON.stringify(out.docReady));
try { out.consistent = (await eda.sch_Document.waitForAllDocsConsistent())?.ok ?? null; out.steps.push('consistent:' + out.consistent); }
catch (e) { out.steps.push('consistent:ERR ' + String(e)); }

let f = null;
try { f = await eda.sch_ManufactureData.getBomFile('w6_bom', 'csv'); out.steps.push('bom:' + (f ? 'got' : 'null')); }
catch (e) { out.steps.push('bom:ERR ' + String(e)); }
if (f) {
  out.size = f.size ?? null;
  out.type = f.type ?? null;
  const buf = await f.arrayBuffer();
  const head = new Uint8Array(buf.slice(0, 8));
  out.headHex = Array.from(head).map(b => b.toString(16).padStart(2, '0')).join(' ');
  out.text = new TextDecoder('utf-8').decode(buf);
}
return out;

