/* S19 start.html?site=1 — run: node tests/integration/start_s19.cjs (mocked FMStartAPI, no network) */
const {chromium}=require('playwright');const http=require('http'),fs=require('fs'),path=require('path');
const srv=http.createServer((q,r)=>{fs.readFile(path.join(__dirname,'..','..',q.url.split('?')[0]),(e,b)=>{if(e){r.writeHead(404);return r.end()}r.writeHead(200,{'Content-Type':'text/html'});r.end(b)})}).listen(8798);
let ok=0,bad=0;const t=(c,m)=>{c?ok++:bad++;console.log((c?'✅ ':'❌ ')+m)};
(async()=>{const b=await chromium.launch();
async function go(url,check){const c=await b.newContext();await c.route(u=>!u.href.startsWith('http://127.0.0.1:8798'),r=>r.abort());
await c.addInitScript(`if(!sessionStorage.s){sessionStorage.s=1;localStorage.setItem('fm_tenant',JSON.stringify({code:'shalfa',name:'X'}));localStorage.setItem('fm_cloud_v136',JSON.stringify({url:'https://tenantproject1.supabase.co',key:'k'.repeat(40)}));localStorage.setItem('fm-cloud-auth','{"a":1}')}
window.__tc=0;window.FMStartAPI={tenant:async()=>{__tc++;return {code:'shalfa',status:'active',name:'X',url:'https://tenantproject1.supabase.co',key:'k'.repeat(40)}},session:async()=>localStorage.getItem('fm-cloud-auth')?{user:{id:1}}:null,me:async()=>({id:1,role:'admin',job_title:'sysadmin',active:true}),routes:async()=>({})}`);
const p=await c.newPage();await p.goto('http://127.0.0.1:8798/'+url);await p.waitForTimeout(800);await check(p);await c.close()}
await go('start.html?site=1',async p=>{const s=await p.evaluate(()=>({t:localStorage.getItem('fm_tenant'),c:JSON.parse(localStorage.getItem('fm_cloud_v136')).url,a:localStorage.getItem('fm-cloud-auth'),tc:__tc,u:location.href}));
 t(s.t===null,'fm_tenant removed');t(s.c==='https://hjumfnwabrtexyenshkg.supabase.co','site default project');t(s.a===null,'company session removed');t(s.tc===0,'company not looked up');t(!/site=/.test(s.u),'URL cleaned');t(await p.locator('#l-e').count()===1,'login shown')});
await go('start.html',async p=>{const s=await p.evaluate(()=>({t:localStorage.getItem('fm_tenant'),tc:__tc}));t(!!s.t&&s.tc===1,'without ?site the saved company is used as before')});
await b.close();srv.close();console.log(ok+' ok, '+bad+' bad');process.exit(bad?1:0)})();
