// W3 阶段5b：打开「器件所在的那张图页」再导出网表（W1 约束 C2：导出只作用于当前打开的页）
const out = { steps: [] };
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
out.all = (schs || []).map(s => ({ name: s.name, pages: (s.page || []).map(p => ({ name: p.name, uuid: p.uuid })) }));

const target = (schs || []).find(s => s.name === 'Schematic1') || schs?.[0];
const page = target?.page?.[0];
out.target = { schematic: target?.name, page: page?.name, uuid: page?.uuid };

await eda.dmt_EditorControl.openDocument(page.uuid);
out.docReady = await eda.dmt_EditorControl.waitForDocumentReady(page.uuid, 30000);
out.consistent = (await eda.sch_Document.waitForAllDocsConsistent())?.ok ?? null;

const f = await eda.sch_ManufactureData.getNetlistFile('w3_netlist', 'Protel2');
if (!f) { out.err = 'no file'; return out; }
const text = new TextDecoder('utf-8').decode(await f.arrayBuffer());
out.size = f.size;
out.lineCount = text.split('\n').length;
out.head = text.slice(0, 300);
out.text = text;
return out;
