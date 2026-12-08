// W2 探针3b：显式 --ext-uuid eda + 记录导入返回原始类型
const out = { steps: [] };
const src = 'C:\\Users\\20679\\DoubaoWork\\chats\\2026-12-08\\new-chat-4\\conv-test\\EIS Board.eprj2';
const dir = 'C:\\Users\\20679\\DoubaoWork\\chats\\2026-12-08\\new-chat-4\\conv-out';

const f = await eda.sys_FileSystem.readFileFromFileSystem(src);
out.fileRead = f ? { name: f.name, size: f.size, ctor: f.constructor && f.constructor.name } : 'undefined';

let r, err;
try {
  r = await eda.sys_FileManager.importProjectByProjectFile(
    f, 'EasyEDA Pro', undefined,
    { operation: 'Offline Client Local Path', folderPath: dir, fileFormat: 'eprj3' }
  );
} catch (e) { err = e.message || String(e); }
out.importReturnType = typeof r;
out.importReturn = r === undefined ? 'undefined' : (r === null ? 'null' : JSON.stringify(r));
out.importErr = err;

try { out.listed = (await eda.sys_FileSystem.listFilesOfFileSystem(dir)) || []; } catch (e) { out.errList = e.message; }

// 再查一次工程列表里是否多了转换出的工程
try { out.projects = await eda.sys_FileSystem.listFilesOfFileSystem(dir); } catch (e) {}
return out;
