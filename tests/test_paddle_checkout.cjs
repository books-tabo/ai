/* Real storefront/return scripts in a VM; all providers and requests synthetic. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const core=fs.readFileSync('checkout-core.js','utf8');
const fields=core.split('/* Customer fields start */')[1].split('/* Customer fields end */')[0];
const quote=core.split('/* EGP quote start */')[1].split('/* EGP quote end */')[0];
const choice='function paypalUsdTotal(){'+core.split('function paypalUsdTotal(){')[1].split('async function checkoutWithPaymentLink(){')[0];
const checkout='async function checkoutWithPaymentLink(){'+core.split('async function checkoutWithPaymentLink(){')[1].split('window.TABO_CHECKOUT_READY=false;')[0];
const key='2'.repeat(64),transaction='txn_'+'a'.repeat(26),flush=()=>new Promise(resolve=>setImmediate(resolve));
function boot(){
 const nodes={checkoutBtn:{},paypalCheckoutBtn:{},paypalCheckoutNote:{},paddleCheckoutBtn:{},paddleCheckoutNote:{},chargeCurrencyNote:{style:{}},checkoutName:{value:'Synthetic buyer'},checkoutEmail:{value:'fixture@example.invalid'},checkoutPhone:{value:'01000000000'}};
 const calls=[],redirects=[],alerts=[];
 const context={document:{getElementById:id=>nodes[id]},storeConfig:{paymentProvider:'kashier',kashierAvailable:true,paypalAvailable:true,paddleAvailable:true,paddleBooks:['book25'],country:'SA',currency:'USD',checkoutSupported:true},
  cart:[{id:'book25'}],currentLanguage:'ar',calculatePricing:()=>({final:4.99,count:1}),BACKEND_URL:'',
  location:{origin:'https://synthetic.invalid',search:''},window:{TABO_CHECKOUT_READY:true,location:{assign:url=>redirects.push(url)}},
  localStorage:{setItem(){}},sessionStorage:{setItem(){}},alert:value=>alerts.push(value),t:value=>value,
  URL,JSON,Date,Number,Intl,AbortController,setTimeout:()=>1,clearTimeout(){}};
 context.fetch=async(url,options)=>{calls.push({url,options});return {ok:true,json:async()=>({ok:true,order:{id:'TABO-0000000000000002',paymentMethod:'Paddle',total:4.99,currency:'USD',items:[{id:'book25'}]},payment_url:'https://synthetic.invalid/paddle-checkout.html?key='+key,tracking_url:'/pending.html?key='+key})}};
 vm.createContext(context);vm.runInContext(fs.readFileSync('offer-pricing.js','utf8'),context);vm.runInContext(fields+quote+choice+checkout,context);
 return {context,nodes,calls,redirects,alerts};
}
async function page(changes={},options={}){
 const nodes=new Map(),calls=[],redirects=[],initialized=[],opened=[],environments=[];
 const node=id=>{if(!nodes.has(id))nodes.set(id,{textContent:'',hidden:true});return nodes.get(id)};
 const session={ok:true,paid:false,mode:'test',currency:'USD',total:4.99,clientToken:'test_synthetic_client_token',transactionId:transaction,email:'fixture@example.invalid',returnUrl:'/pending.html?key='+key,...changes};
 const replaced=[];
 const location={origin:'https://synthetic.invalid',hostname:options.host||'synthetic.invalid',pathname:'/paddle-checkout.html',search:options.search??('?key='+(options.key||key)),assign:url=>redirects.push(url)};
 const context={document:{documentElement:{},getElementById:node},localStorage:{getItem:()=> 'ar'},location,
  URL,URLSearchParams,AbortController,setTimeout:()=>1,clearTimeout(){},history:{replaceState:(_,__,url)=>replaced.push(url)},
  fetch:async(url,init)=>{calls.push({url,init});return {ok:true,json:async()=>session}},
  window:{Paddle:options.noSdk?undefined:{Environment:{set:name=>environments.push(name)},Initialize:config=>initialized.push(config),Checkout:{open:config=>opened.push(config)}}}};
 vm.createContext(context);vm.runInContext(fs.readFileSync('paddle-checkout.js','utf8'),context);await flush();await flush();
 return {nodes,calls,redirects,initialized,opened,environments,node,replaced};
}
(async()=>{
 {
  const {context:c,nodes}=boot();c.renderPayPalChoice();
  assert.equal(nodes.paddleCheckoutBtn.hidden,false);assert.equal(nodes.paddleCheckoutBtn.disabled,false);
  assert.match(nodes.paddleCheckoutNote.textContent,/4\.99.*دولار/);
  c.storeConfig.paddleAvailable=false;c.renderPayPalChoice();
  assert.equal(nodes.paddleCheckoutBtn.hidden,true);assert.equal(nodes.checkoutBtn.disabled,false);assert.equal(nodes.paypalCheckoutBtn.disabled,false);
 }
 {
  const {context:c,nodes,calls}=boot();c.cart=[{id:'book20'}];c.renderPayPalChoice();
  assert.equal(nodes.paddleCheckoutBtn.hidden,true);await c.checkoutWithPaymentLink('paddle');assert.equal(calls.length,0);
 }
 {
  const {context:c,calls,redirects}=boot();await c.checkoutWithPaymentLink('paddle');
  assert.equal(calls.length,1);assert.equal(calls[0].url,'/api/orders');
  const body=JSON.parse(calls[0].options.body);assert.equal(body.paymentProvider,'paddle');assert(!body.quoteToken);
  assert.deepEqual(redirects,['https://synthetic.invalid/paddle-checkout.html?key='+key]);
 }
 {
  const {context:c,nodes,redirects}=boot();c.fetch=async()=>({ok:true,json:async()=>({ok:true,order:{total:1,currency:'USD'}})});
  await c.checkoutWithPaymentLink('paddle');assert.equal(redirects.length,0);assert.equal(nodes.paddleCheckoutBtn.disabled,false);
 }
 {
  const {context:c,nodes,calls}=boot();let resolve;
  c.fetch=(url,options)=>{calls.push({url,options});return new Promise(r=>resolve=r)};
  const pending=c.checkoutWithPaymentLink('paddle');await flush();
  await c.checkoutWithPaymentLink('paypal');await c.checkoutWithPaymentLink('paddle');
  assert.equal(calls.length,1);assert.equal(nodes.paddleCheckoutBtn.disabled,true);assert.equal(nodes.paypalCheckoutBtn.disabled,true);
  resolve({ok:false,json:async()=>({error:'Synthetic failure'})});await pending;
  assert.equal(nodes.paddleCheckoutBtn.disabled,false);assert.equal(nodes.paypalCheckoutBtn.disabled,false);
 }
 {
  const {context:c,nodes}=boot();c.cart=[{id:'book20'},{id:'book21'}];c.storeConfig.paddleBooks=['book20','book21'];
  c.storeConfig.country='EG';c.storeConfig.currency='EGP';
  c.storeConfig.paddlePricing={currency:'USD',prices:{1:4.99,2:8.98},bookPolicies:{book20:{price:4.99,bundleEligible:true},book21:{price:4.99,bundleEligible:true}},offers:[{id:'sigma-couple',books:['book20','book21'],price:7.99}]};
  c.calculatePricing=()=>({final:279.99,count:2});c.renderPayPalChoice();
  assert.equal(c.paddleUsdTotal(),7.99);assert.match(nodes.paddleCheckoutBtn.textContent,/7\.99/);
  assert.match(nodes.paddleCheckoutNote.textContent,/7\.99.*دولار/);assert(!nodes.paddleCheckoutNote.textContent.includes('279.99'));
 }
 {
  const p=await page();assert.equal(p.calls.length,1);assert.equal(p.calls[0].url,'/api/paddle/session');
  assert.equal(JSON.parse(p.calls[0].init.body).key,key);assert.equal(p.opened[0].transactionId,transaction);
  assert.equal(p.opened[0].customer.email,'fixture@example.invalid');assert.equal(p.initialized[0].checkout.settings.locale,'ar');
  assert.equal(p.initialized[0].checkout.settings.showAddDiscounts,false);
  p.initialized[0].eventCallback({name:'checkout.completed'});
  assert.deepEqual(p.redirects,['https://synthetic.invalid/pending.html?key='+key]);
  assert.equal(p.calls.length,1); // A browser completion cannot issue downloads or mark an order paid.
 }
 {
  const p=await page({}, {search:'?_ptxn='+transaction});
  assert.equal(JSON.parse(p.calls[0].init.body).transactionId,transaction);
  assert.deepEqual(p.replaced,['/paddle-checkout.html?key='+key]);
  assert.equal(p.initialized.length,1);assert.equal(p.opened.length,1);
  const invalid=await page({}, {search:'?_ptxn='+transaction+'&key='+key});assert.equal(invalid.calls.length,0);
  const mismatch=await page({transactionId:'txn_'+'b'.repeat(26)}, {search:'?_ptxn='+transaction});
  assert.equal(mismatch.initialized.length,0);assert.equal(mismatch.opened.length,0);
 }
 {
  for(const changes of [{returnUrl:'https://evil.invalid/pending.html?key='+key},{transactionId:'txn_invalid'},
                        {mode:'live',clientToken:'test_synthetic'},{currency:'EGP'},{total:0}]){
   const p=await page(changes);assert.equal(p.opened.length,0);assert.equal(p.redirects.length,0);assert.match(p.node('paddleStatus').textContent,/غير متاح/);
  }
  const invalid=await page({}, {key:'invalid'});assert.equal(invalid.calls.length,0);
  const production=await page({}, {host:'tabobooks.com'});assert.equal(production.opened.length,0);assert.equal(production.environments.length,0);
  const noSdk=await page({}, {noSdk:true});assert.equal(noSdk.opened.length,0);
  const paid=await page({paid:true});assert.equal(paid.opened.length,0);assert.equal(paid.redirects.length,1);
 }
 for(const name of ['checkout.html','sigma-quiz.html','sigma-king.html','love-court.html']){
  const html=fs.readFileSync(name,'utf8');assert.match(html,/id="paddleCheckoutBtn"/);assert.match(html,/id="paddleCheckoutNote"/);
 }
 console.log('Paddle UI passed: approval gating, USD/EGP disclosure, cart integrity, duplicate-click protection and safe return.');
})().catch(error=>{console.error(error);process.exitCode=1});
