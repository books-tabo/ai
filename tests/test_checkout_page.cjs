/* Real shared checkout/page scripts with independent, synthetic HTTP fixtures. */
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const {execFileSync}=require('node:child_process');
const html=fs.readFileSync('checkout.html','utf8'),core=fs.readFileSync('checkout-core.js','utf8');
const fixtures=JSON.parse(execFileSync('python3',['-c',`import json,catalog,localization,seo
print(json.dumps({'books':[{'id':key,**{k:b[k] for k in ('name','enName','fixedPrices','bundleEligible','previewEnabled') if k in b}} for key,b in seo.BOOKS.items()], 'usd':localization.pricing_for_country(catalog.PRICES,'SA'),'egp':localization.pricing_for_country(catalog.PRICES,'EG')}))`],{encoding:'utf8'}));
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function node(){return {textContent:'',hidden:false,disabled:false,value:'',style:{},attributes:{},parentElement:{},classList:{toggle(){},add(){}},events:{},setAttribute(key,value){this.attributes[key]=value;},focus(){this.focused=true;},addEventListener(name,callback){this.events[name]=callback;}};}
async function boot(saved=JSON.stringify([{id:'book20'},{id:'book21'}]),reminders=false){
 const nodes=Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map(match=>[match[1],node()]));
 nodes['checkout-catalog'].textContent=JSON.stringify(fixtures.books);
 nodes.checkoutName.value='Synthetic Buyer';nodes.checkoutEmail.value='fixture@example.invalid';nodes.checkoutPhone.value='01000000000';
 const values=new Map([['taboBooksCart',saved],['taboLanguage','ar'],['taboCountry','SA']]);
 const calls=[],redirects=[],events=[],alerts=[],session=new Map(),handlers={};
 const c={document:{documentElement:{},getElementById:id=>nodes[id]},navigator:{language:'ar-KW'},
  localStorage:{getItem:key=>values.get(key)||null,setItem:(key,value)=>values.set(key,value)},
  sessionStorage:{setItem:(key,value)=>session.set(key,value)},location:{origin:'https://synthetic.invalid',search:'?utm_source=instagram&fbclid=synthetic'},
  window:{addEventListener:(name,callback)=>{handlers[name]=callback;},location:{assign:value=>redirects.push(value)},TaboTracking:{track:(...args)=>events.push(args)}},
  Date,Intl,Number,JSON,URL,URLSearchParams,AbortController,setTimeout:()=>1,clearTimeout(){},alert:message=>alerts.push(message)};
 c.fetch=async(url,options)=>{
  calls.push({url,options});
  if(url.startsWith('/api/store-config')){
   const egp=new URL(url,c.location.origin).searchParams.get('country')==='EG';
   return {ok:true,json:async()=>({...fixtures[egp?'egp':'usd'],checkoutEnabled:true,checkoutSupported:true,paymentProvider:'kashier',kashierAvailable:true,paypalAvailable:true,...(egp?{paypalPricing:fixtures.usd}:{}),recoveryEmailEnabled:reminders})};
  }
  if(url==='/api/checkout-quote'){
   const quartet=JSON.parse(options.body).items.some(x=>x.id==='book23');
   return {ok:true,json:async()=>({ok:true,quote:{displayCurrency:'USD',displayTotal:quartet?'13.99':'7.99',chargeCurrency:'EGP',chargeTotal:quartet?'699.50':'399.50',expiresAt:Date.now()/1000+300,token:'synthetic-quote'}})};
  }

  if(url==='/api/orders'){
   const paypal=JSON.parse(options.body).paymentProvider==='paypal';
   return {ok:true,json:async()=>({ok:true,order:{id:'TABO-0000000000000001',items:[{id:'book20'},{id:'book21'}],total:paypal?7.99:JSON.parse(options.body).country==='EG'?279.99:399.50,currency:paypal?'USD':'EGP'},payment_url:paypal?'https://www.sandbox.paypal.com/checkoutnow?token=PAYPALORDER1234567':'https://payments.kashier.io/session/synthetic',tracking_url:'/pending.html?key='+'a'.repeat(64)})};
  }
  throw Error('Unexpected synthetic request');
 };
 vm.createContext(c);vm.runInContext(fs.readFileSync('offer-pricing.js','utf8')+'\n'+core+'\n'+fs.readFileSync('checkout-page.js','utf8'),c);
 await flush();await flush();await flush();return {c,nodes,calls,redirects,events,alerts,values,session,handlers};
}
async function pendingCase(status,ready,activationFails=false){
 const source=fs.readFileSync('pending.html','utf8').match(/<script>([\s\S]*?)<\/script>/)[1];
 const nodes=new Map(),calls=[],redirects=[],timers=[];let failed=false;
 const c={document:{documentElement:{},getElementById:id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id)}},localStorage:{getItem:()=> 'ar'},
  sessionStorage:{getItem:()=>null,removeItem(){}},location:{search:'?key='+'a'.repeat(64),replace:value=>redirects.push(value)},
  URLSearchParams,encodeURIComponent,Intl,Number,Math,setTimeout:(callback,delay)=>{timers.push({callback,delay});return 1;},
  fetch:async(url,options)=>{
   calls.push({url,options});if(url.startsWith('/api/order-status'))return {ok:true,json:async()=>({status,ready,order_id:'TABO-0000000000000001',books:['Synthetic Book'],pricing:{displayCurrency:'USD',displayTotal:'20',chargeCurrency:'USD',chargeTotal:'20'}})};
   assert.equal(url,'/api/download-session');if(activationFails&&!failed){failed=true;return {ok:false,json:async()=>({error:'Temporary synthetic outage'})};}
   return {ok:true,json:async()=>({ok:true,success_url:'/success.html?order=TABO-0000000000000001'})};
  }};
 vm.createContext(c);vm.runInContext(source,c);await flush();await flush();
 if(status!=='PAID'||!ready){assert.equal(calls.length,1);assert.equal(redirects.length,0);return;}
 assert.equal(nodes.get('payment').hidden,true);
 if(activationFails){assert.equal(redirects.length,0);assert.equal(timers.length,1);assert(timers[0].delay>=10000);timers[0].callback();await flush();await flush();}
 assert.deepEqual(redirects,['/success.html?order=TABO-0000000000000001']);
 assert(calls.some(call=>call.url==='/api/download-session'&&call.options.method==='POST'));
}
(async()=>{
 for(const file of ['checkout.html','sigma-quiz.html','sigma-king.html','love-court.html']){
  const page=fs.readFileSync(file,'utf8');
  for(const id of ['checkoutBtn','paypalCheckoutBtn','kashierPaymentBrands','paypalPaymentBrands','applePayAvailability']){
   const tag=page.match(new RegExp('<[^>]+id="'+id+'"[^>]*>'));
   assert(tag&&/\bhidden\b/.test(tag[0]),file+': '+id+' stays hidden until trusted configuration loads');
  }
 }
 {
  const r=await boot();let resolve;
  r.c.fetch=()=>new Promise(value=>resolve=value);
  const loading=r.c.loadStoreConfig('EG');
  assert.equal(r.nodes.checkoutBtn.hidden,true);assert.equal(r.nodes.paypalCheckoutBtn.hidden,true);
  assert.equal(r.nodes.kashierPaymentBrands.hidden,true);assert.equal(r.nodes.paypalPaymentBrands.hidden,true);
  resolve({ok:false,json:async()=>({})});await loading;
  assert.equal(r.nodes.checkoutBtn.hidden,true);assert.equal(r.nodes.paypalCheckoutBtn.hidden,true);
  assert.equal(r.nodes.kashierPaymentBrands.hidden,true);
 }

 for(const consent of [false,true]){
  const r=await boot(undefined,true);r.nodes.recoveryConsent.checked=consent;
  await r.nodes.paypalCheckoutBtn.events.click();await flush();await flush();
  const payload=JSON.parse(r.calls.find(x=>x.url==='/api/orders').options.body);
  assert.equal(payload.recoveryConsent,consent);
 }

 {
  const {c,nodes,calls}=await boot();await c.loadStoreConfig('EG');
  nodes.checkoutPhone.value='٠٠٩٦٦ (٥٠) ١٢٣-٤٥٦٧';nodes.checkoutPhone.events.blur({target:nodes.checkoutPhone});
  assert.equal(nodes.checkoutPhone.value,'+966501234567');
  await nodes.checkoutBtn.events.click();
  const request=calls.find(call=>call.url==='/api/orders');
  assert.equal(JSON.parse(request.options.body).customer.phone,'+966501234567');
 }
 {
  const {nodes,calls,alerts}=await boot();
  nodes.checkoutName.value='م';nodes.checkoutEmail.value='bad';nodes.checkoutPhone.value='abc';
  await nodes.paypalCheckoutBtn.events.click();
  assert(!calls.some(call=>call.url==='/api/orders'));assert.equal(alerts.length,0);
  for(const key of ['Name','Email','Phone']){assert.equal(nodes['checkout'+key+'Error'].hidden,false);assert.equal(nodes['checkout'+key].attributes['aria-invalid'],'true');}
  assert.equal(nodes.checkoutName.focused,true);
  nodes.checkoutEmail.events.input();assert.equal(nodes.checkoutEmailError.hidden,true);
 }
 for(const country of ['EG','SA'])for(const method of ['card','paypal']){
  const {c,nodes,calls,redirects,events,session}=await boot();
  await c.loadStoreConfig(country);
  assert.equal(nodes.checkoutContent.hidden,false);assert.equal(nodes.emptyCart.hidden,true);
  assert.match(nodes.cartFinal.textContent,country==='EG'?/279[.,]99/:/7[.,]99/);
  assert.equal(nodes.paypalCheckoutBtn.hidden,false);assert.equal(nodes.checkoutBtn.hidden,false);
  assert.equal(calls.filter(call=>call.url==='/api/orders').length,0);
  await nodes[method==='card'?'checkoutBtn':'paypalCheckoutBtn'].events.click();
  assert.deepEqual(redirects,[method==='card'?'https://payments.kashier.io/session/synthetic':'https://www.sandbox.paypal.com/checkoutnow?token=PAYPALORDER1234567']);
  assert.equal(events.filter(event=>event[0]==='InitiateCheckout').length,1);assert(!events.some(event=>event[0]==='Purchase'));
  assert.equal(session.size,1);
 }
 {
  const {c,nodes,calls}=await boot();await c.loadStoreConfig('EG');
  assert.equal(nodes.paypalCheckoutBtn.hidden,false);assert.match(nodes.paypalCheckoutNote.textContent,/7\.99.*دولار/);assert.match(nodes.cartFinal.textContent,/279[.,]99/);
  nodes.checkoutEmail.value='';await nodes.checkoutBtn.events.click();assert(!calls.some(call=>call.url==='/api/orders'));
  nodes.languageToggle.events.click();assert.equal(c.document.documentElement.lang,'en');
 }
 {
  const {c,nodes,calls}=await boot(JSON.stringify(['book20','book21','book22','book23'].map(id=>({id}))));
  assert.match(nodes.cartFinal.textContent,/13[.,]99/);
  assert.match(nodes.cartOfferSummary.textContent,/السيجما/);
  assert(calls.some(x=>x.url==='/api/checkout-quote'));
  assert.equal(nodes.checkoutBtn.hidden,false);assert.equal(nodes.kashierPaymentBrands.hidden,false);assert.equal(nodes.applePayAvailability.hidden,false);assert.equal(nodes.paypalPaymentBrands.hidden,false);
  await c.loadStoreConfig('EG');assert.match(nodes.cartFinal.textContent,/539[.,]99/);
  assert.match(nodes.cartOfferSummary.textContent,/السيجما/);
  assert.equal(nodes.paypalCheckoutBtn.hidden,false);
  assert(!calls.some(x=>x.url==='/api/orders'));
 }
 for(const saved of ['not-json','null','{}','[]']){const {nodes,calls}=await boot(saved);assert.equal(nodes.emptyCart.hidden,false);assert.equal(nodes.checkoutContent.hidden,true);assert(!calls.some(call=>call.url==='/api/orders'));}
 {
  const {c,nodes,values,handlers,calls}=await boot();vm.runInContext('checkoutInFlight=true',c);nodes.checkoutName.disabled=true;
  values.set('taboBooksCart','[]');handlers.pageshow({persisted:true});await flush();await flush();
  assert.equal(nodes.checkoutName.disabled,false);assert.equal(nodes.emptyCart.hidden,false);assert(!calls.some(call=>call.url==='/api/orders'));
 }
 {
  const source=fs.readFileSync('index.html','utf8').split('/* Cart restoration start */')[1].split('/* Cart restoration end */')[0];
  const handlers={};let saved=JSON.stringify([{id:'book1'},{id:'book1'}]),updates=0;
  const c={BOOKS:fixtures.books,BOOK_IDS:{},cart:[{id:'book20'}],localStorage:{getItem:()=>saved},updateCart:()=>updates++,window:{addEventListener:(name,callback)=>{handlers[name]=callback;}}};
  vm.createContext(c);vm.runInContext(source,c);handlers.pageshow({persisted:true});assert.deepEqual(JSON.parse(JSON.stringify(c.cart)),[{type:'book',id:'book1'}]);assert.equal(updates,1);
  saved='not-json';handlers.pageshow({persisted:true});assert.equal(c.cart.length,0);
 }
 {
  const source=fs.readFileSync('index.html','utf8').split('/* Checkout navigation start */')[1].split('/* Checkout navigation end */')[0];
  const redirects=[];const c={URLSearchParams,location:{search:'?cart=1&offer=sigma-couple&utm_source=facebook&utm_campaign=checkout&fbclid=a%2Bb&utm_term=one&utm_term=two'},window:{location:{assign:url=>redirects.push(url)}}};
  vm.createContext(c);vm.runInContext(source,c);c.openCartFromQuery();assert.equal(redirects.length,0);c.openCart();const url=new URL(redirects[0],'https://synthetic.invalid');
  assert.equal(url.pathname,'/checkout');assert.equal(url.searchParams.get('fbclid'),'a+b');assert.equal(url.searchParams.get('utm_source'),'facebook');assert.deepEqual(url.searchParams.getAll('utm_term'),['one','two']);assert(!url.searchParams.has('offer'));assert(!url.searchParams.has('cart'));
 }
 await pendingCase('PENDING',false);await pendingCase('PENDING',true);await pendingCase('PAID',false);await pendingCase('PAID',true);await pendingCase('PAID',true,true);
 console.log('Checkout page: both direct gateways, exact shared pack prices, both gateways in Egypt and abroad, preserved ad params, empty carts, no premature Purchase and automatic device-bound paid delivery/retry passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
