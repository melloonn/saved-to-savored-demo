import {loadPyodide} from 'https://cdn.jsdelivr.net/pyodide/v0.29.3/full/pyodide.mjs'

const modules = ['core','server','records','case_studies','demo_catalog','agent_engine','planner','seed','importer','integrations']
const writes = new Set(['/api/preferences','/api/feedback','/api/plans','/api/plan/status',
  '/api/check','/api/simulate','/api/notices/read','/api/restaurants','/api/import','/api/restaurant/update'])

async function start(database) {
  const py = await loadPyodide({indexURL:'https://cdn.jsdelivr.net/pyodide/v0.29.3/full/'})
  await py.loadPackage(['sqlite3','ssl','hashlib','lzma','tzdata'])
  py.FS.mkdir('/meal')
  await Promise.all(modules.map(async name => {
    const url = new URL(name+'.py',import.meta.url)
    url.search = new URL(import.meta.url).search
    const response = await fetch(url)
    if (!response.ok) throw new Error('Application module missing: '+name)
    py.FS.writeFile('/meal/'+name+'.py',await response.text())
  }))
  if (database) py.FS.writeFile('/meal/demo.sqlite3',Uint8Array.from(atob(database),c=>c.charCodeAt(0)))
  py.runPython(`
import sys, os, json
sys.path.insert(0, "/meal")
os.environ.update(MEAL_CASE_DEMO="1", MEAL_DB="/meal/demo.sqlite3")
import server
from records import validate_restaurant
from importer import preview_archive
server.init_db()
def dispatch(path, payload, archive):
    if path == "/api/state":
        value = server.snapshot(all_restaurants=True)
        value["config"]["public_demo"] = True
    elif path == "/api/import/archive":
        value = preview_archive(archive.to_bytes())
        value["restaurants"] = [validate_restaurant(r) for r in value["restaurants"]]
    elif path == "/api/import/links":
        raise ValueError("公開試用版不連 Google 解析短網址，請使用檔案匯入或在自用版本解析")
    else:
        value = server.Handler.action(path, json.loads(payload))
    return server.encode(value)
`)
  return py
}

let ready
self.onmessage = async ({data}) => {
  if (!data.id) {
    ready = start(data.database)
    ready.catch(error=>console.error(error))
    return
  }
  const {id,path,payload} = data
  try {
    const py = await ready
    const dispatch = py.globals.get('dispatch')
    try {
      const archive = payload instanceof ArrayBuffer ? new Uint8Array(payload) : null
      const value = JSON.parse(dispatch(path,JSON.stringify(archive?{}:payload??{}),archive))
      let database
      if (writes.has(path)) {
        const bytes = py.FS.readFile('/meal/demo.sqlite3')
        if (bytes.length <= 2_500_000) {
          database = btoa(Array.from(bytes,byte=>String.fromCharCode(byte)).join(''))
        }
      }
      self.postMessage({id,value,database})
    } finally {
      dispatch.destroy()
    }
  } catch (error) {
    console.error(error)
    const message = String(error.message).match(/ValueError: ([^\n]+)\s*$/)?.[1]
    self.postMessage({id,error:message || '公開試用操作未完成，請重新整理或改用本機版。'})
  }
}
