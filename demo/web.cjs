// From the repository root with frontend dependencies already installed.
const fs = require('node:fs')
const path = require('node:path')
const {spawnSync} = require('node:child_process')
const root = path.resolve(__dirname, '..')
const frontend = path.join(root, 'frontend')
const tmp = path.join(root,'out')
fs.mkdirSync(tmp,{recursive:true})
const cwd = fs.mkdtempSync(path.join(tmp, 'presentation-'))
for (const item of ['src','package.json','package-lock.json','next.config.js','tsconfig.json']) {
  fs.cpSync(path.join(frontend,item),path.join(cwd,item),{recursive:true})
}
fs.symlinkSync(path.join(frontend,'node_modules'),path.join(cwd,'node_modules'),'junction')
fs.mkdirSync(path.join(cwd,'public'))
const source = process.argv[2] || __dirname
const traces = JSON.parse(fs.readFileSync(path.join(source,'traces.json'),'utf8'))
if (traces.length !== 22 || traces.some(t=>t.source !== 'Synthetic service / live ASGI broker')) throw Error('Expected workshop traces')
fs.writeFileSync(path.join(cwd,'public/workshop-traces.json'),JSON.stringify(traces))
const env={...process.env,NEXT_TELEMETRY_DISABLED:'1',NEXT_PUBLIC_SCAB_DEMO:'1',NEXT_PUBLIC_API_BASE_URL:'http://127.0.0.1:39811'}
delete env.SCAP_STANDALONE
for (const args of [['build'],['start','-H','127.0.0.1','-p','39812']]) {
  const r=spawnSync(process.execPath,[path.join(frontend,'node_modules/next/dist/bin/next'),...args],{cwd,env,stdio:'inherit'})
  if(r.status!==0) process.exit(r.status || 1)
  if(process.env.WORKSHOP_BUILD_ONLY==='1') break
}
