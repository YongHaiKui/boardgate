// W2 探针2：legacy .eprj2 打开后能拿到什么（网表/DRC/文档源）
const out = { steps: [] };
const proj = await eda.dmt_Project.getCurrentProjectInfo();
out.project = proj ? Object.keys(proj).reduce((a, k) => (a[k] = proj[k], a), {}) : null;

const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const page = schs?.[0]?.page?.[0];
out.pageUuid = page?.uuid;

try {
  const opened = await eda.dmt_EditorControl.openDocument(page.uuid);
  out.openDocument = opened;
  const ready = await eda.dmt_EditorControl.waitForDocumentReady(page.uuid, 30000);
  out.docReady = ready;
  const consistent = await eda.sch_Document.waitForAllDocsConsistent();
  out.consistent = consistent?.ok ?? consistent;
} catch (e) { out.errOpen = e.message; }

async function netlist(tag) {
  const f = await eda.sch_ManufactureData.getNetlistFile(tag, 'Protel2');
  if (!f) return { ok: false, err: 'undefined' };
  const ab = await f.arrayBuffer();
  const text = new TextDecoder('utf-8').decode(ab);
  return { ok: true, size: f.size, lines: text.split('\n').length, head: text.slice(0, 300) };
}
try { out.netlist = await netlist('eprj2_probe'); } catch (e) { out.errNet = e.message; }

try {
  const drc = await eda.sch_Drc.check();
  out.drc = drc === undefined ? 'undefined' : (typeof drc === 'object' ? Object.keys(drc) : String(drc));
} catch (e) { out.errDrc = e.message; }

try {
  const bom = await eda.sch_ManufactureData.getBomFile('eprj2_bom');
  out.bom = bom ? { size: bom.size, name: bom.name } : 'undefined';
} catch (e) { out.errBom = e.message; }

return out;
