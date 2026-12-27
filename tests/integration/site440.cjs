/* V440 / S20 — run: node tests/integration/site440.cjs [other index.html] (no network).
   A device whose stash (saved before V347) holds fm_tenant must not go back to the company after ?site=1 and a sign-in. */
const {chromium}=require('playwright');const http=require('http'),fs=require('fs'),path=require('path');
const ROOT=path.join(__dirname,'..','..'),IDX=process.argv[2]||path.join(ROOT,'index.html');
const srv=http.createServer((q,r)=>{const u=q.url.split('?')[0];if(u==='/blank'){r.writeHead(200,{'Content-Type':'text/html'});return r.end('x')}
 fs.readFile(u==='/index.html'?IDX:path.join(ROOT,u),(e,b)=>{if(e){r.writeHead(404);return r.end()}r.writeHead(200,{'Content-Type':u.endsWith('.js')?'text/javascript':'text/html'});r.end(b)})}).listen(8799);
const B='http://127.0.0.1:8799/',SITE='https://hjumfnwabrtexyenshkg.supabase.co',CO='https://tenantproject1.supabase.co';
let ok=0,bad=0;const t=(c,m)=>{c?ok++:bad++;console.log((c?'✅ ':'❌ ')+m)};
(async()=>{const b=await chromium.launch();
const mk=async()=>{const c=await b.newContext({viewport:{width:390,height:800},serviceWorkers:'block'});await c.route(u=>!u.href.startsWith(B),r=>r.abort());
 await c.addInitScript(`window.FMStartAPI={tenant:async()=>({code:'shalfa',status:'active',name:'X',url:'${CO}',key:'k'.repeat(40)}),session:async()=>null,me:async()=>null,routes:async()=>({})}`);
 const p=await c.newPage();await p.goto(B+'blank');return {c,p}};
const seed=(p,key)=>p.evaluate(async([key,CO])=>{const T=JSON.stringify({code:'shalfa',name:'X'});
 localStorage.setItem('fm_tenant',T);localStorage.setItem('fm_cloud_v136',JSON.stringify({url:CO,key:'k'.repeat(40)}));localStorage.setItem('fm347_project',CO);localStorage.setItem('fm165_data_owner','company-user');
 await new Promise(r=>{const q=indexedDB.open('fm165_stash',1);q.onupgradeneeded=()=>q.result.createObjectStore('s');q.onsuccess=()=>{const x=q.result.transaction('s','readwrite');x.objectStore('s').put({fm_tenant:T,fm_test_keep:'mine'},key);x.oncomplete=()=>{q.result.close();r()}}})},[key,CO]);
for(const [key,label] of [['site-user','account copy (V165)'],['p:'+SITE,'project copy (V347)']]){
 const {c,p}=await mk();await seed(p,key);await p.goto(B+'start.html');await p.waitForSelector('#l-e');
 if(key==='site-user'){t(await p.locator('#to-site').isVisible(),'button shown on a company device');if(process.env.SHOT)await p.screenshot({path:process.env.SHOT})}
 await p.click('#to-site');await p.waitForFunction(()=>!localStorage.getItem('fm_tenant')&&document.querySelector('#l-e'));
 t(await p.locator('#to-site').count()===0,'button gone on the site platform');
 await p.evaluate(()=>localStorage.setItem('fm-cloud-auth',JSON.stringify({user:{id:'site-user'}})));
 await p.goto(B+'index.html',{waitUntil:'commit'}).catch(()=>{});await p.waitForFunction(()=>localStorage.getItem('fm_test_keep')==='mine',null,{timeout:20000});await p.waitForTimeout(2500);
 const s=await p.evaluate(()=>({t:localStorage.getItem('fm_tenant'),u:JSON.parse(localStorage.getItem('fm_cloud_v136')).url}));
 t(s.t===null&&s.u===SITE,label+': own data restored, the company does not come back');await c.close()}
await b.close();srv.close();console.log(ok+' ok, '+bad+' bad');process.exit(bad?1:0)})().catch(e=>{console.error(e);process.exit(2)});
