/* Exercises the actual storefront quote/payment scripts, with synthetic HTTP only. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const html=fs.readFileSync('index.html','utf8');
const core=fs.readFileSync('checkout-core.js','utf8');
const fields=core.split('/* Customer fields start */')[1].split('/* Customer fields end */')[0];
for(const match of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)){
    if(!/application\/ld\+json/.test(match[1]))new vm.Script(match[2]);
}
const quoteSource=core.split('/* EGP quote start */')[1].split('/* EGP quote end */')[0];
const checkoutSource=core.split('async function checkoutWithPaymentLink(){')[1].split('window.TABO_CHECKOUT_READY=false;')[0];
assert.match(fs.readFileSync("checkout.html","utf8"), /id="chargeCurrencyNote"[^>]*font-size:13px/);
function boot(){
    const nodes={
        chargeCurrencyNote:{style:{},textContent:''},checkoutBtn:{disabled:false},
        checkoutName:{value:'Synthetic Buyer'},checkoutEmail:{value:'synthetic@example.invalid'},
        checkoutPhone:{value:'01000000000'}
    };
    const calls=[],alerts=[],events=[],redirects=[];
    const c=vm.createContext({
        document:{getElementById:id=>nodes[id]},
        storeConfig:{paymentProvider:'kashier',currency:'USD',country:'SA',kashierAvailable:true,paypalAvailable:true,checkoutSupported:true},
        cart:[{id:'book1'}],currentLanguage:'ar',BACKEND_URL:'https://synthetic.invalid',
        window:{TABO_CHECKOUT_READY:true,TaboTracking:{track:(...a)=>events.push(a)},
                location:{assign:u=>redirects.push(u)}},
        location:{origin:'https://synthetic.invalid'},
        calculatePricing:()=>({final:9.99,count:c.cart.length}),
        Date,Intl,AbortController,URL,JSON,Number,
        setTimeout:()=>1,clearTimeout:()=>{},
        localStorage:{setItem:()=>{}},sessionStorage:{setItem:()=>{}},
        alert:m=>alerts.push(m),t:k=>k
    });
    const quote=()=>({chargeCurrency:'EGP',displayCurrency:'USD',displayTotal:'9.99',
                     chargeTotal:'541.16',expiresAt:Math.floor(Date.now()/1000)+300,token:'synthetic-signed'});
    c.fetch=async(url,options)=>{
        calls.push({url,options});
        return {ok:true,json:async()=>({ok:true,quote:quote()})};
    };
    vm.runInContext(fields+quoteSource+'\nfunction paypalUsdTotal(){'+core.split('function paypalUsdTotal(){')[1].split('async function checkoutWithPaymentLink(){')[0]+'\nasync function checkoutWithPaymentLink(){'+checkoutSource,c);
    return {c,nodes,calls,alerts,events,redirects,quote};
}
(async()=>{
    {
        const {c,nodes,calls}=boot();
        assert.equal(await c.refreshCheckoutQuote(),true);
        assert.match(nodes.chargeCurrencyNote.textContent,/541.16 جنيه/);
        assert.equal(nodes.chargeCurrencyNote.style.display,'block');
        assert.equal(nodes.checkoutBtn.disabled,false);
        await c.refreshCheckoutQuote();
        assert.equal(calls.length,1);
        c.currentLanguage='en';await c.refreshCheckoutQuote();
        assert.match(nodes.chargeCurrencyNote.textContent,/EGP 541.16/);
        c.storeConfig.currency='EGP';await c.refreshCheckoutQuote();
        assert.equal(nodes.chargeCurrencyNote.style.display,'none');
        assert.equal(calls.length,1);
    }
    {
        const {c,nodes}=boot();
        c.fetch=async()=>{throw Error('synthetic outage');};
        assert.equal(await c.refreshCheckoutQuote(),false);
        assert.equal(Boolean(c.currentCheckoutQuote()),false);
        assert.equal(nodes.checkoutBtn.disabled,false);
        assert.match(nodes.chargeCurrencyNote.textContent,/تعذر/);
    }
    {
        const {c,nodes,quote}=boot();let resolve;
        c.fetch=()=>new Promise(r=>{resolve=r;});
        const pending=c.refreshCheckoutQuote();
        c.cart=[{id:'book2'}];
        resolve({ok:true,json:async()=>({ok:true,quote:quote()})});
        assert.equal(await pending,false);
        assert.equal(Boolean(c.currentCheckoutQuote()),false);
        c.fetch=async()=>({ok:true,json:async()=>({ok:true,quote:quote()})});
        assert.equal(await c.refreshCheckoutQuote(),true);
        assert.match(nodes.chargeCurrencyNote.textContent,/541.16/);
    }
    {
        const {c,calls,events,redirects}=boot();
        // The first click gets a quote and requires review before creating an order.
        await c.checkoutWithPaymentLink();
        assert.equal(calls.length,1);assert.match(calls[0].url,/checkout-quote$/);assert.equal(events.length,0);assert.equal(redirects.length,0);
    }
    {
        const {c,nodes,quote}=boot();
        c.storeConfig.country='KW';
        c.fetch=async()=>({ok:true,json:async()=>({ok:true,quote:{...quote(),displayCurrency:'KWD'}})});
        assert.equal(c.needsEgpQuote(),true);
        assert.equal(await c.refreshCheckoutQuote(),false);
        c.fetch=async()=>({ok:true,json:async()=>({ok:true,quote:quote()})});
        assert.equal(await c.refreshCheckoutQuote(),true);
        assert.match(nodes.chargeCurrencyNote.textContent,/541.16 جنيه/);
        c.storeConfig.catalogRevision='updated-prices';
        assert.equal(Boolean(c.currentCheckoutQuote()),false);
    }
    console.log('5 quote groups passed; international Kashier requires a valid disclosed EGP quote before payment.');
})().catch(error=>{console.error(error);process.exitCode=1;});

require('./test_catalog_pricing.cjs');
require('./test_pending_prices.cjs');
