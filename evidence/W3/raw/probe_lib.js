// W3 探针 A：离线客户端里到底有没有可用的系统库器件
const out = { steps: [] };
try { out.sysLib = await eda.lib_LibrariesList.getSystemLibraryUuid(); } catch (e) { out.errSysLib = e.message; }
try { out.personal = await eda.lib_LibrariesList.getPersonalLibraryUuid(); } catch (e) { out.errPersonal = e.message; }
try { out.all = await eda.lib_LibrariesList.getAllLibrariesList(); out.libCount = Array.isArray(out.all) ? out.all.length : 'n/a'; } catch (e) { out.errAll = e.message; }
try { out.ready = await eda.lib_LibrariesList.getLibrariesReadyState(); } catch (e) { out.errReady = e.message; }

async function trySearch(key) {
  try {
    const r = await eda.lib_Device.search(key, undefined, undefined, undefined, 10, 1);
    if (!Array.isArray(r)) return { key, type: typeof r, raw: String(r).slice(0, 120) };
    return {
      key,
      count: r.length,
      first: r.slice(0, 5).map(d => ({
        name: d.name,
        uuid: d.uuid,
        libraryUuid: d.libraryUuid,
        symbol: d.symbol && d.symbol.name,
        footprint: d.footprint && d.footprint.name,
      })),
    };
  } catch (e) { return { key, err: e.message }; }
}
out.searches = [];
for (const k of ['电阻', 'Resistor', 'R0603', '10k', '电容', 'Capacitor']) {
  out.searches.push(await trySearch(k));
}
return out;
