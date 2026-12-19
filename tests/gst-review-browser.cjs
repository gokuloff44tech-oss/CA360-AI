// Run against npm run preview -- --port 4179 with Playwright and Chromium installed.
const {chromium} = require('playwright')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const sample = JSON.parse(fs.readFileSync(__dirname+'/reviewFullDemo.json','utf8'))
;(async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {})})
 try {
  const page=await browser.newPage({viewport:{width:1280,height:820}})
  const errors=[]
  page.on('pageerror',e=>errors.push(String(e)))
  let saved=null, next='ok', run=0
  await page.route('**/api/**',async route=>{
   const {pathname}=new URL(route.request().url())
   let body={}
   if (pathname==='/api/health') body={status:'ok'}
   if (pathname==='/api/clients') body={clients:[{id:'C001',name:'Synthetic client',status:'Active'}]}
   if (pathname==='/api/documents') body={documents:[]}
   if (pathname==='/api/regulations') body={regulations:[]}
   if (pathname==='/api/dashboard') body={latest_reconciliation:saved}
   if (pathname==='/api/reconciliation/run') {
    await new Promise(r=>setTimeout(r,350))
    if(next==='error') return route.fulfill({status:400,json:{detail:'Synthetic upload failure'}})
    const rec=structuredClone(sample)
    rec.id=rec.run_id='rec-test-'+(++run)
    if(next==='wrong') rec.client_id='OTHER'
    if(next==='empty') {
     rec.findings=[];rec.rows=rec.rows.filter(r=>r.status==='Matched')
     rec.summary={...rec.summary,matched:1,mismatched:0,missing_in_2b:0,unique_exceptions:0,difference:'0.00',purchase_total:'10000.00',gstr2b_total:'10000.00'}
    }
    const {findings,...persisted}=rec
    if(next!=='wrong') saved=persisted
    body={reconciliation:rec}
   }
   await route.fulfill({json:body})
  })
  await page.goto((process.env.CA360_TEST_URL || 'http://127.0.0.1:4179')+'/app/gst')
  await page.getByText('Backend connected',{exact:false}).waitFor()
  const panel=page.getByRole('region',{name:'Reconciliation review'})
  const start=()=>page.getByRole('button',{name:'Run Reconciliation',exact:true}).first().click()
  await start(); await panel.waitFor()
  await panel.getByText('₹23,000.00',{exact:true}).waitFor()
  await panel.getByText('₹5,500.00',{exact:true}).waitFor()
  assert.equal(await panel.getByRole('button',{name:/Review INV-/}).count(),2)
  await panel.getByRole('combobox',{name:'Filter by status'}).selectOption('MISSING_IN_2B')
  assert.equal(await panel.getByRole('button',{name:/Review INV-/}).count(),1)
  await panel.getByText('Unavailable',{exact:true}).first().waitFor()
  const select=panel.getByRole('button',{name:/Review INV-003/})
  await select.focus();await page.keyboard.press('Enter')
  await page.getByText('Exception — INV-003',{exact:true}).waitFor()
  await page.getByRole('button',{name:'Close'}).click()
  await start(); await page.getByText('Running reconciliation…',{exact:true}).waitFor()
  assert.equal(await panel.count(),0)
  await panel.waitFor()
  assert.equal(await panel.getByRole('combobox',{name:'Filter by status'}).inputValue(),'')
  // Snapshot data has no raw findings, but the same-run cache survives reload.
  await page.reload();await panel.waitFor()
  assert.equal(await panel.getByRole('button',{name:/Review INV-/}).count(),2)
  await page.setViewportSize({width:360,height:800})
  const overflow=await panel.evaluate(el=>el.scrollWidth>el.clientWidth+1)
  assert.equal(overflow,false,'Review panel must not horizontally overflow at 360px')
  next='error';await start();await page.getByText('Synthetic upload failure',{exact:false}).waitFor()
  assert.equal(await panel.count(),0)
  next='wrong';await start();await page.getByText('Client or period mismatch',{exact:false}).waitFor()
  assert.equal(await panel.count(),0)
  next='empty';await start();await panel.getByText('No findings returned for this run.').waitFor()
  assert.equal(await panel.getByRole('button',{name:/Review INV-/}).count(),0)
  assert.deepEqual(errors,[])
  console.log('PASS: desktop totals, filter, exact finding keyboard selection, rerun reset, reload, 360px layout, error and wrong-client rejection, zero findings')
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
