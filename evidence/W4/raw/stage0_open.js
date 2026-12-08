// 打开 W3 夹具工程
const pid = 'f0680570c53c4c1b99aef5071ee38a17f9c0c5db333f589cd8e620cc5527c3b7';
const out = {};
try { out.open = await eda.dmt_Project.openProject(pid); } catch (e) { out.err = e.message; }
try { await eda.dmt_Project.waitForReady(); } catch (e) {}
try { out.current = (await eda.dmt_Project.getCurrentProjectInfo())?.friendlyName; } catch (e) { out.errInfo = e.message; }
return out;
