// 把误改的网络标签改回 A（rename 只改标签不改导线 NET，留着一个孤立标签会把夹具弄脏）
const PID = 'f0680570c53c4c1b99aef5071ee38a17f9c0c5db333f589cd8e620cc5527c3b7';
const BASE = { projectId: PID, schematicName: 'Schematic1', pageName: 'P1' };
const out = {};
try { out.revert = await eda.sch_SourcePrimitiveAttribute.updateNetLabel({ ...BASE, primitiveId: '57032183d31a0cf0', net: 'A' }); } catch (e) { out.err = e.message; }
return out;
