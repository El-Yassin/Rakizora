/* S18 start.html boot timeouts. Run: node tests/integration/start_s18.cjs [old start.html to compare the normal views with]
   Serves the repository itself; every network call of the page is replaced by window.FMStartAPI (no Supabase). */
const {chromium}=require('playwright');const fs=require('fs'),http=require('http'),path=require('path');
const ROOT=path.join(__dirname,'..','..');const PORT=8000+Math.floor(Math.random()*900);const BASE='http://127.0.0.1:'+PORT+'/';
const OLD=process.argv[2]?fs.readFileSync(process.argv[2],'utf8'):null;
const srv=http.createServer((q,r)=>{const f=path.join(ROOT,decodeURIComponent(q.url.split('?')[0]).replace(/^\/+/,''));fs.readFile(f,(e,b)=>{if(e){r.writeHead(404);return r.end()}r.writeHead(200,{'Content-Type':/\.html$/.test(f)?'text/html; charset=utf-8':'application/octet-stream'});r.end(b)})}).listen(PORT);
let pass=0,fail=0;const ok=(c,m)=>{c?pass++:fail++;console.log((c?'✅ ':'❌ ')+m)};
const mock=(sc)=>`(()=>{window.FM_START_TO=${sc.to||1200};const H=()=>new Promise(()=>{});const late=v=>new Promise(r=>setTimeout(()=>r(v),${sc.late||0}));
const P={id:'u1',email:'s@x.test',full_name:'مشرف تجريبي',role:'supervisor',job_title:'supervisor',regions:['riyadh'],active:true};
const has=()=>!!localStorage.getItem('fm-cloud-auth');
window.FMStartAPI={
 session:()=>${sc.session==='hang'?'H()':sc.session==='late'?"late(has()?{user:{id:'u1'}}:null)":"Promise.resolve(has()?{user:{id:'u1'}}:null)"},
 me:()=>${sc.me==='hang'?'H()':'Promise.resolve(P)'},
 routes:()=>${sc.routes==='hang'?'H()':'Promise.resolve({})'},
 tenant:()=>${sc.tenant==='hang'?'H()':"Promise.resolve({code:'acme',status:'active',name:'شركة',url:'https://abcdefghijkl.supabase.co',key:'k'.repeat(40)})"},
 signOut:async()=>{localStorage.removeItem('fm-cloud-auth')},signIn:async()=>{},reset:async()=>{},signUp:async()=>{},setPassword:async()=>true};
})()`;
(async()=>{const br=await chromium.launch();
async function run(sc,path,ls,fn){const ctx=await br.newContext();await ctx.route(u=>!u.href.startsWith(BASE),r=>r.abort());
 if(OLD)await ctx.route('**/start_s17.html',r=>r.fulfill({body:OLD,contentType:'text/html'}));
 await ctx.addInitScript(mock(sc));
 if(ls)await ctx.addInitScript(`(()=>{if(!sessionStorage.getItem('_s')){sessionStorage.setItem('_s','1');const o=${JSON.stringify(ls)};for(const k in o)localStorage.setItem(k,o[k])}})()`);
 const pg=await ctx.newPage();const errs=[];pg.on('pageerror',e=>errs.push(e.message));const t0=Date.now();await pg.goto(BASE+path);
 try{await fn(pg,t0)}catch(e){ok(false,'exception '+e.message)}ok(!errs.length,'  no page errors '+errs.join('|'));await ctx.close()}
const AUTH={'fm-cloud-auth':'{"x":1}'};
const h2=pg=>pg.locator('#app h2').first().textContent();
// A session hangs
await run({session:'hang'},'start.html',AUTH,async(pg,t0)=>{await pg.waitForSelector('#t-re',{timeout:5000});const dt=Date.now()-t0;
 ok(dt>=1000,'A: timeout view after the timeout ('+dt+' ms)');ok((await h2(pg)).includes('تعذّر الاتصال'),'A: title');
 ok(await pg.locator('#t-new').count()===1&&await pg.locator('#t-last').count()===0,'A: retry + fresh session, no last-app button');
 ok(await pg.locator('#app').getAttribute('data-fm-to')==='session','A: step = session')});
// B me hangs + last app
await run({me:'hang'},'start.html',Object.assign({fm_last_app:'field.html'},AUTH),async pg=>{await pg.waitForSelector('#t-last',{timeout:5000});
 ok(await pg.locator('#app').getAttribute('data-fm-to')==='me','B: step = me');ok((await pg.locator('#t-last').textContent()).includes('تطبيق الميدان'),'B: last app label');
 await Promise.all([pg.waitForURL(/field\.html/,{timeout:5000}),pg.click('#t-last')]);ok(/field\.html/.test(pg.url()),'B: opens field.html')});
// C routes hang
await run({routes:'hang'},'start.html',AUTH,async pg=>{await pg.waitForSelector('#t-re',{timeout:5000});ok(await pg.locator('#app').getAttribute('data-fm-to')==='routes','C: step = routes')});
// D tenant hang with ?c and nothing saved
await run({tenant:'hang'},'start.html?c=acme',AUTH,async pg=>{await pg.waitForSelector('#t-re',{timeout:5000});ok(await pg.locator('#app').getAttribute('data-fm-to')==='tenant','D: step = tenant')});
// D2 tenant hang, saved company, no ?c -> falls back to saved company (unchanged behaviour)
await run({tenant:'hang'},'start.html',Object.assign({fm_tenant:JSON.stringify({code:'acme',name:'شركة'})},AUTH),async pg=>{await pg.waitForSelector('#w-go',{timeout:5000});ok(true,'D2: saved company used, welcome shown')});
// E fresh session button
await run({session:'hang'},'start.html',Object.assign({fm_last_app:'index.html',fm_tenant:JSON.stringify({code:'acme',name:'شركة'}),fm_lang:'ar'},AUTH),async pg=>{await pg.waitForSelector('#t-new',{timeout:5000});
 await Promise.all([pg.waitForEvent('load'),pg.click('#t-new')]);const ls=await pg.evaluate(()=>({a:localStorage.getItem('fm-cloud-auth'),l:localStorage.getItem('fm_last_app'),t:localStorage.getItem('fm_tenant'),g:localStorage.getItem('fm_lang')}));
 ok(ls.a===null,'E: fm-cloud-auth removed');ok(ls.l==='index.html'&&!!ls.t&&ls.g==='ar','E: other keys kept');await pg.waitForSelector('#t-re',{timeout:5000});ok(true,'E: page reloaded (session mock still hangs → timeout again)')});
// F ?logout=1
await run({},'start.html?logout=1&c=acme',Object.assign({fm_last_app:'field.html'},AUTH),async pg=>{await pg.waitForSelector('#l-e',{timeout:5000});
 ok((await h2(pg)).includes('تسجيل الدخول'),'F: login view');ok(await pg.evaluate(()=>localStorage.getItem('fm-cloud-auth'))===null,'F: fm-cloud-auth removed');
 ok(/\?c=acme$/.test(pg.url())&&!/logout/.test(pg.url()),'F: URL keeps ?c, drops logout: '+pg.url().replace(BASE,''));ok(await pg.evaluate(()=>localStorage.getItem('fm_last_app'))==='field.html','F: last app kept')});
// G late answer ignored
await run({session:'late',late:2500,to:800},'start.html',AUTH,async pg=>{await pg.waitForSelector('#t-re',{timeout:5000});await pg.waitForTimeout(2500);ok(await pg.locator('#t-re').count()===1,'G: late session answer does not replace the timeout view')});
// H slow but within timeout -> normal
await run({session:'late',late:600,to:3000},'start.html',AUTH,async pg=>{await pg.waitForSelector('#w-go',{timeout:5000});ok(true,'H: slow answer within the timeout → normal welcome')});
// I normal flow identical to S17 (welcome + login)
if(OLD)for(const [nm,ls] of [['welcome',AUTH],['login',{}]]){const get=async path=>{let html='';await run({},path,ls,async pg=>{await pg.waitForSelector(nm==='welcome'?'#w-go':'#l-e',{timeout:5000});html=await pg.locator('#app').innerHTML()});return html};
 const a=await get('start.html'),b=await get('start_s17.html');ok(a===b&&a.length>50,'I: '+nm+' view identical to S17 ('+a.length+' chars)')}
// J normal welcome auto-opens field app as before
await run({},'start.html',AUTH,async pg=>{await pg.waitForURL(/field\.html/,{timeout:6000});ok(true,'J: supervisor opens field.html by itself')});
await br.close();srv.close();console.log(`\n${pass} passed, ${fail} failed`);process.exit(fail?1:0)})();
