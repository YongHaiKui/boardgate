// W1 探针 C：激活图页 → 导出网表两次 → 比对确定性
const out = { steps: [] };
async function main() {
  out.current = (await eda.dmt_Project.getCurrentProjectInfo())?.friendlyName ?? null;

  const pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
  out.pages = (pages || []).map(p => ({ name: p.name, uuid: p.uuid, sch: p.schematicName }));
  const page = (pages || [])[0];
  if (!page) throw new Error('no page');

  const od = await eda.dmt_EditorControl.openDocument(page.uuid);
  out.steps.push('openDocument:' + JSON.stringify(od));

  const ready = await eda.dmt_EditorControl.waitForDocumentReady(page.uuid, 30000);
  out.steps.push('waitForDocumentReady:' + ready);

  let consistent = null;
  try { consistent = await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 30000 }); }
  catch (e) { consistent = 'err:' + e.message; }
  out.steps.push('waitForAllDocsConsistent:' + JSON.stringify(consistent));

  async function grab(fileName) {
    const f = await eda.sch_ManufactureData.getNetlistFile(fileName, 'Protel2');
    if (!f) return { ok: false, err: 'undefined' };
    const ab = await f.arrayBuffer();
    const text = new TextDecoder('utf-8').decode(ab);
    return { ok: true, size: f.size, len: text.length, text };
  }

  const a = await grab('w1_a');
  const b = await grab('w1_b');
  out.netlistA = { ok: a.ok, size: a.size, err: a.err };
  out.netlistB = { ok: b.ok, size: b.size, err: b.err };
  if (a.ok && b.ok) {
    out.identical = a.text === b.text;
    out.headA = a.text.slice(0, 200);
  }

  try {
    const bom = await eda.sch_ManufactureData.getBomFile('w1_bom');
    out.bom = bom ? { size: bom.size, name: bom.name } : 'undefined';
  } catch (e) { out.bom = 'err:' + e.message; }
}
try { await main(); } catch (e) { out.error = e.message; }
return out;
