// Offline regression: actual HTML/CSS/JS, synthetic API fixtures, no real WS.
// Run through WSL node.exe: probe.cjs WINDOWS_ROOT PLAYWRIGHT_PACKAGE OUTPUT_JSON
const fs = require('node:fs'), path = require('node:path');
const crypto = require('node:crypto'), assert = require('node:assert/strict');
const [root, packagePath, output] = process.argv.slice(2);
if (!root || !packagePath || !output) throw new Error('ROOT PLAYWRIGHT_PACKAGE OUTPUT_JSON required');
const {chromium} = require(packagePath);
const base = path.join(root, 'quant/dashboard');
const syms = ['CRWV','AMD','KORU','NBIS','NET'];
const history = Object.fromEntries(syms.map(s=>[s,Array.from({length:48},(_,i)=>100+i)]));
const prices = Object.fromEntries(syms.map(s=>[s,{last:120,change_24h:1,venue:'synthetic'}]));
const pm = {valid:true,equity:1000,base_capital:1000,position_count:0,details:{},prices,price_age_s:0};
const signals = Array.from({length:25},(_,i)=>({record_id:i+1,display_date:'2026-11-01',display_ts:'12:00:00',symbol:syms[i%5],signal:'FLAT',status:'FLAT'}));
const factors = syms.map(symbol=>({symbol,signal:'FLAT',bar:'2026-11-01 11:00:00'}));
const radar = syms.map(symbol=>({symbol,price:120,ret_24h:1,badge:'neutral'}));
const trades = Array.from({length:8},(_,i)=>({ts:'2026-11-01 12:00:00',symbol:syms[i%5],direction:'LONG',entry_price:100,exit_price:101,pnl_pct:.01,pnl:1,fee:.1,exit_reason:'timeout'}));
const responses = {
 '/api/position_monitor':pm,'/api/factors':factors,'/api/signals':signals,
 '/api/market_radar':radar,'/api/fast_poll':{position_monitor:pm,factors,signals,signals_valid:true,market_radar:radar},
 '/api/trades':trades,'/api/equity':Array.from({length:2000},(_,i)=>({equity:1000+Math.sin(i/100)})),
 '/api/trade_stats':{valid:true,total_trades:28,wins:14,losses:14,avg_win:2,avg_loss:-4,today_pnl:0},
 '/api/risk_status':{valid:false,error:'synthetic fixture'},
 '/api/pool':{pool:syms.map(symbol=>({symbol,weight:.2,session:'US'})),production:[],rotation:{},stock_perp:{},alpha_freshness:[]},
 '/api/engine_config':{valid:false,status:'unavailable'},'/api/price_history':history,
 '/api/data_center':[],'/api/data_freshness':[],'/api/system_status':{services:[]}
};
function deferred(){let release;const promise=new Promise(r=>release=r);return {promise,release};}
async function open(browser, options={}) {
 const context=await browser.newContext({reducedMotion:'no-preference',viewport:options.mobile?{width:390,height:844}:{width:1440,height:900},deviceScaleFactor:options.mobile?2:1});
 const page=await context.newPage();
 await page.addInitScript(()=>{
  window.__audit={requests:[],intervals:[],retries:[],timers:[],sockets:[],raf:0,active:0,maxActive:0};
  const a=__audit,fetch0=fetch.bind(window),timeout0=setTimeout.bind(window),raf0=requestAnimationFrame.bind(window);
  window.fetch=(...args)=>{a.requests.push(String(args[0]));a.maxActive=Math.max(a.maxActive,++a.active);return fetch0(...args).finally(()=>a.active--);};
  // Explicit timer driving tests scheduling logic without making wall-time claims.
  window.setInterval=(fn,delay)=>{a.intervals.push({fn,delay});return a.intervals.length;};
  window.clearInterval=()=>{};
  window.setTimeout=(fn,delay,...args)=>{
   if(delay>=3000&&delay<32000&&delay!==8000){a.retries.push({fn,delay});return 90000+a.retries.length;}
   if(delay===0||delay===300||delay===600||delay===2000||delay===10000||delay===30000){a.timers.push({fn,delay});return 80000+a.timers.length;}
   return timeout0(fn,delay,...args);
  };
  window.requestAnimationFrame=fn=>raf0(t=>{a.raf++;fn(t);});
  class OfflineSocket {
   static CONNECTING=0;static OPEN=1;static CLOSED=3;
   constructor(url){this.url=url;this.readyState=1;this.sent=[];a.sockets.push(this);timeout0(()=>this.onopen?.(),0);}
   send(x){this.sent.push(x);}
   close(){this.readyState=3;this.onclose?.();}
  }
  window.WebSocket=OfflineSocket;
 });
 const state={holds:options.holds||new Map(),responses:new Map(),blocked:[],errors:[]};page.on('pageerror',e=>state.errors.push(String(e)));
 await page.route('**/*',async route=>{
  const u=new URL(route.request().url());
  if(u.hostname!=='audit.invalid'){
   state.blocked.push(u.hostname);
   if(options.fontHold&&u.hostname==='fonts.googleapis.com'){await options.fontHold.promise;return route.fulfill({contentType:'text/css',body:''});}
   return route.abort();
  }
  if(u.pathname==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync(path.join(base,'templates/terminal_v6.html'),'utf8')});
  if(u.pathname.startsWith('/static/')){
   const local=path.join(base,u.pathname.slice(1));if(!fs.existsSync(local))return route.fulfill({status:404,body:''});
   const type=u.pathname.endsWith('.js')?'application/javascript':u.pathname.endsWith('.css')?'text/css':u.pathname.endsWith('.jpg')?'image/jpeg':'application/json';
   return route.fulfill({contentType:type,body:fs.readFileSync(local)});
  }
  const hold=state.holds.get(u.pathname);if(hold)await hold.promise;
  const response=state.responses.get(u.pathname) ?? responses[u.pathname] ?? [];
  if(response && response.__httpError)return route.fulfill({status:response.__httpError,body:'fixture failure'});
  return route.fulfill({contentType:'application/json',body:JSON.stringify(response)});
 });
 await page.goto('http://audit.invalid/',{waitUntil:options.fontHold?'commit':'domcontentloaded'});
 return {context,page,state};
}
async function ready(page){await page.waitForFunction(()=>document.querySelector('#matrix-tbody tr')&&DATA.positionValid);await page.waitForTimeout(100);}
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--disable-background-networking','--disable-component-update','--no-first-run']});
 const result={schema_version:1,scope:'offline synthetic API and socket fixtures; no production data or credentials',browser:browser.version(),cases:{},hashes:{}};
 try {
  for(const f of ['static/js/panel.js','static/css/panel.css','templates/terminal_v6.html'])result.hashes[f]=crypto.createHash('sha256').update(fs.readFileSync(path.join(base,f))).digest('hex');
  const main=await open(browser);await ready(main.page);const page=main.page;
  const requestHold = deferred();
  const delayedPaths = ['/api/equity?limit=2000','/api/data_center','/api/system_status?details=0','/api/trades'];
  const pathOnly = url => url.split('?')[0];
  for (const route of delayedPaths) main.state.holds.set(pathOnly(route), requestHold);
  const offset = await page.evaluate(paths => {
   const n = __audit.requests.length;
   window.__delayed = paths.map(api);
   return n;
  }, delayedPaths);
  await page.waitForFunction(({paths,offset}) => paths.slice(0,3).every(p => __audit.requests.slice(offset).includes(p)), {paths:delayedPaths,offset});
  const queued = path => page.evaluate(({path,offset}) => !__audit.requests.slice(offset).includes(path), {path,offset});
  assert.equal(await queued(delayedPaths[3]), true);
  const release = setTimeout(requestHold.release, 6000);
  try {
   main.state.responses.set('/api/risk_status', {valid:true,drawdown_pct:1.5,is_stopped:false});
   result.cases.critical_lane = await page.evaluate(async () => {
    const start = performance.now();
    await pollFast();
    await fetchRisk();renderRisk();
    return {account:DATA.positionValid,risk:DATA.risk.valid,
     rendered:!!document.querySelector('#risk-body .risk-grid'),elapsed:performance.now()-start};
   });
   assert.equal(result.cases.critical_lane.account,true);
   assert.equal(result.cases.critical_lane.risk,true);
   assert.equal(result.cases.critical_lane.rendered,true);
   assert.equal(await queued(delayedPaths[3]),true);
   await page.evaluate(() => Promise.all(window.__delayed));
  } finally {
   clearTimeout(release);
   requestHold.release();
   for (const route of delayedPaths) main.state.holds.delete(pathOnly(route));
   main.state.responses.delete('/api/risk_status');
  }
  const specs = page.getByRole('tab', {name:'策略执行规范'});
  await specs.focus();
  await specs.press('ArrowRight');
  const system = page.getByRole('tab', {name:'系统与存储监控'});
  assert.equal(await system.getAttribute('aria-selected'), 'true');
  assert.equal(await system.evaluate(el => el === document.activeElement), true);
  result.cases.safe_render = await page.evaluate(() => {
   const payload = '<img src=x onerror="window.__injected=true">';
   DATA.system = {services:[{name:'breadth-gate',status:'unexpected',gate_b:payload},
    {name:payload,status:null}]};
   DATA.dataCenter = [{name:payload,size_mb:-8,tables:3,rows:12}];
   renderSystemInfo();renderDataCenter();
   const systemBody = document.querySelector('#audit-tab-system');
   const gateUnknown = systemBody.textContent.includes('未知') && !systemBody.textContent.includes('仅此门禁放行');
   const storageCount = systemBody.textContent.includes('3 tbls');
   const systemMarkup = systemBody.querySelectorAll('img').length;

   const poolTab = document.querySelector('[data-audit-tab="pool"]');
   poolTab.click();
   const symbol = 'XYZ"[]<&';
   DATA.pool = {pool:[{symbol,source:payload}],rotation:{next:payload}};
   marketRadarData = [{symbol,badge:payload}];
   DATA.priceHistory[symbol] = [100,101];
   renderPool();renderMarkets();showToast('info', payload, payload);
   const poolRow = document.querySelector('#pool-body tr');
   renderPool();
   const stable = poolRow === document.querySelector('#pool-body tr');
   const displayed = Array.from(document.querySelectorAll('#markets-signals-body [data-sym]'), el => el.dataset.sym);
   const gradient = document.querySelector('#matrix-tbody linearGradient');
   const safeGradient = /^mktGrad_[0-9a-f-]+$/.test(gradient?.id);
   const injected = document.querySelectorAll('#pool-body img,#pool-meta-grid img,#markets-signals-body img,#toast-container img').length;
   return {gateUnknown,storageCount,systemMarkup,stable,displayed,safeGradient,injected};
  });
  assert.deepEqual(result.cases.safe_render, {
   gateUnknown:true,storageCount:true,systemMarkup:0,stable:true,displayed:['XYZ"[]<&','XYZ"[]<&'],safeGradient:true,injected:0
  });
  await specs.click();
  await page.evaluate(async()=>{await fetchPool();renderMarkets();});
  const hold=deferred();main.state.holds.set('/api/position_monitor',hold);
  result.cases.pending_monitor=await page.evaluate(async()=>{
   window.__pending=Promise.all([fetchPositionMonitor(),fetchPositionMonitor()]);await Promise.resolve();renderEquity();renderPositions();
   return {position_valid:DATA.positionValid,equity:DATA.equity,display:document.querySelector('#eq-val').textContent};
  });
  assert.equal(result.cases.pending_monitor.position_valid,true);hold.release();main.state.holds.delete('/api/position_monitor');
  await page.evaluate(()=>window.__pending);assert.equal(await page.evaluate(()=>DATA.positionValid),true);
  await page.evaluate(()=>{
   window.__calls={};for(const name of ['renderMarkets','buildSparkSVG','renderTrades','renderSignals','renderEquityChart']){
    const original=window[name];window[name]=function(...args){__calls[name]=(__calls[name]||0)+1;return original.apply(this,args);};
   }
  });
  result.cases.fast_render=await page.evaluate(async()=>{
   const signalNode=document.querySelector('#siglog').firstChild,tradeNode=document.querySelector('#trades-body').firstChild;
   const display=getComputedStyle(document.querySelector('#audit-tab-siglog')).display;
   await pollFast();return {calls:{...__calls},signal_tab_display:display,
    signal_node_replaced:signalNode!==document.querySelector('#siglog').firstChild,trade_node_replaced:tradeNode!==document.querySelector('#trades-body').firstChild,
    desktop_rows:document.querySelectorAll('#matrix-tbody tr').length,hidden_mobile_rows:document.querySelectorAll('#matrix-cards .mkt-card-mobile').length};
  });assert.equal(result.cases.fast_render.calls.renderMarkets||0,0);assert.equal(result.cases.fast_render.calls.renderSignals||0,0);assert.equal(result.cases.fast_render.calls.buildSparkSVG||0,0);assert.equal(result.cases.fast_render.signal_node_replaced,false);assert.equal(result.cases.fast_render.trade_node_replaced,false);
  result.cases.same_length_history=await page.evaluate(()=>{
   const before=document.querySelector('.mkt-col-spark').innerHTML,old=buildSparkSVG('CRWV',DATA.priceHistory.CRWV,poolColor('CRWV'));
   DATA.priceHistory.CRWV=DATA.priceHistory.CRWV.slice();DATA.priceHistory.CRWV[47]=300;renderMarkets();
   return {generated_markup_changed:old!==buildSparkSVG('CRWV',DATA.priceHistory.CRWV,poolColor('CRWV')),displayed_markup_unchanged:before===document.querySelector('.mkt-col-spark').innerHTML};
  });assert.equal(result.cases.same_length_history.generated_markup_changed,true);assert.equal(result.cases.same_length_history.displayed_markup_unchanged,false);
  result.cases.equity_rebuild=await page.evaluate(()=>{const old=document.querySelector('#eq-hover-zone');renderEquityChart();return {unchanged_data_points:DATA.equityHistory.length,hover_node_replaced:old!==document.querySelector('#eq-hover-zone')};});
  assert.equal(result.cases.equity_rebuild.hover_node_replaced,false);
  await page.evaluate(()=>{const mids={};for(let i=0;i<600;i++)mids['UNRELATED'+i]='100';for(const k of poolSyms())mids['xyz:'+k]='120';_liveWsObj.onmessage({data:JSON.stringify({channel:'allMids',data:{mids}})});});await page.waitForTimeout(250);
  result.cases.quote_scope=await page.evaluate(()=>({pool_symbols:poolSyms().length,cached_quotes:Object.keys(LIVE_WS_PRICES).length,display_price_keys:Object.keys(DATA.prices).length}));
  assert.equal(result.cases.quote_scope.cached_quotes,5);assert.equal(result.cases.quote_scope.display_price_keys,5);
  result.cases.late_socket_close=await page.evaluate(()=>{const old=_liveWsObj;old.onerror();__audit.retries.at(-1).fn();const current=_liveWsObj;old.onclose();return {new_socket_was_created:current!==old,new_socket_not_closed:current.readyState!==WebSocket.CLOSED,current_reference_lost:_liveWsObj===null};});assert.equal(result.cases.late_socket_close.current_reference_lost,false);assert.equal(result.cases.late_socket_close.new_socket_was_created,true);
  // Cross actual rendering frames after changing the media preference. A quiet
  // wall-clock window can occur before a pending frame ever had a chance to run.
  assert.equal(await page.evaluate(()=>matchMedia('(prefers-reduced-motion: reduce)').matches),false);
  await page.emulateMedia({reducedMotion:'reduce'});
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  const frames=await page.evaluate(()=>__audit.raf);await page.waitForTimeout(100);
  result.cases.reduced_motion=await page.evaluate(start=>({requested:matchMedia('(prefers-reduced-motion: reduce)').matches,snow_frames_continue:__audit.raf>start}),frames);
  assert.equal(result.cases.reduced_motion.snow_frames_continue,false);
  result.cases.hidden_document=await page.evaluate(async()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'));const before=__audit.requests.length;await pollFast();await pollMarket();await pollMedium();await pollSlow();return {poll_fast_ran_when_hidden:__audit.requests.length>before};});
  assert.equal(result.cases.hidden_document.poll_fast_ran_when_hidden,false);
  result.cases.concurrency=await page.evaluate(()=>({max:__audit.maxActive}));assert(result.cases.concurrency.max<=4);
  await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});});
  main.state.responses.set('/api/fast_poll',{__httpError:503});
  result.cases.real_failure=await page.evaluate(async()=>{await pollFast();return {valid:DATA.positionValid,equity:DATA.equity};});
  assert.equal(result.cases.real_failure.valid,false);assert.equal(result.cases.real_failure.equity,null);
  main.state.responses.delete('/api/fast_poll');await page.evaluate(()=>pollFast());assert.equal(await page.evaluate(()=>DATA.positionValid),true);
  result.cases.browser_errors=main.state.errors;assert.deepEqual(main.state.errors,[]);await main.context.close();
  const barrier=deferred(),delayed=await open(browser,{holds:new Map([['/api/engine_config',barrier]])});await delayed.page.waitForTimeout(250);
  result.cases.initial_barrier=await delayed.page.evaluate(async()=>{
   const accountTimer=__audit.timers.find(x=>x.delay===2000);
   const assertTimer=Boolean(accountTimer);
   if(accountTimer)await accountTimer.fn();
   return {equity_loaded:DATA.positionValid,equity_display:document.querySelector('#eq-val').textContent,
    account_timer_started:assertTimer,account_requests:__audit.requests.filter(u=>u==='/api/fast_poll?account=1').length};
  });
  assert.equal(result.cases.initial_barrier.equity_loaded,true);assert.match(result.cases.initial_barrier.equity_display,/1,?000/);
  assert.equal(result.cases.initial_barrier.account_timer_started,true);assert.equal(result.cases.initial_barrier.account_requests,1);
  barrier.release();delayed.state.holds.clear();await ready(delayed.page);await delayed.context.close();
  const factorHold=deferred(),factorPage=await open(browser,{holds:new Map([['/api/factors',factorHold]])});await ready(factorPage.page);
  factorPage.state.responses.set('/api/fast_poll',{position_monitor:{...pm,equity:1234}});
  result.cases.slow_factor_account=await factorPage.page.evaluate(async()=>{
   const accountTimer=__audit.timers.find(x=>x.delay===2000);
   if(accountTimer)await accountTimer.fn();
   return {equity:DATA.equity,account_valid:DATA.positionValid,
    hidden_signal_requested:__audit.requests.some(u=>u==='/api/signals'),
    compact_pool_requested:__audit.requests.some(u=>u==='/api/pool?details=0')};
  });
  assert.equal(result.cases.slow_factor_account.equity,1234);assert.equal(result.cases.slow_factor_account.account_valid,true);
  assert.equal(result.cases.slow_factor_account.hidden_signal_requested,false);assert.equal(result.cases.slow_factor_account.compact_pool_requested,true);
  factorHold.release();factorPage.state.holds.clear();await factorPage.context.close();
  const fonts=deferred(),font=await open(browser,{fontHold:fonts});await font.page.waitForTimeout(250);
  result.cases.font_dependency=await font.page.evaluate(()=>({panel_started:typeof api==='function',api_requests:__audit.requests.length,ready_state:document.readyState}));
  assert.equal(result.cases.font_dependency.panel_started,true);assert(result.cases.font_dependency.api_requests>0);
  fonts.release();await ready(font.page);await font.context.close();
  const mobile=await open(browser,{mobile:true});await ready(mobile.page);
  result.cases.mobile=await mobile.page.evaluate(()=>({viewport:innerWidth,desktop_hidden:getComputedStyle(document.querySelector('.desktop-only')).display==='none',desktop_rows_still_exist:document.querySelectorAll('#matrix-tbody tr').length,mobile_rows:document.querySelectorAll('#matrix-cards .mkt-card-mobile').length}));
  assert.deepEqual(mobile.state.errors,[]);await mobile.context.close();
  result.status='completed';fs.mkdirSync(path.dirname(output),{recursive:true});fs.writeFileSync(output,JSON.stringify(result,null,2)+'\n');
  console.log(JSON.stringify({status:result.status,browser:result.browser,cases:Object.keys(result.cases),output}));
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
