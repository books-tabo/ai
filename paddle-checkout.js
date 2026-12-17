/* Paddle's browser event navigates to status only; the signed server webhook
   and an authenticated provider read are the only path to paid downloads. */
(async function(){
    'use strict';
    const en=(localStorage.getItem('taboLanguage')||'ar')==='en';
    document.documentElement.lang=en?'en':'ar';document.documentElement.dir=en?'ltr':'rtl';
    const status=document.getElementById('paddleStatus'),amount=document.getElementById('paddleAmount');
    const back=document.getElementById('paddleReturn');
    const key=new URLSearchParams(location.search).get('key');
    const unavailable=()=>{status.textContent=en?'Paddle checkout is temporarily unavailable. Return to your cart or check your order status.':'الدفع عبر Paddle غير متاح مؤقتًا. ارجع للسلة أو تابع حالة طلبك.';};
    if(!/^[a-f0-9]{64}$/.test(key||'')){unavailable();return;}
    const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),10000);
    try{
        const response=await fetch('/api/paddle/session',{method:'POST',cache:'no-store',signal:controller.signal,
            headers:{'Content-Type':'application/json'},body:JSON.stringify({key})});
        const session=await response.json();
        if(!response.ok||session.ok!==true)throw Error();
        const target=new URL(session.returnUrl,location.origin);
        if(target.origin!==location.origin||target.pathname!=='/pending.html'||target.searchParams.get('key')!==key)throw Error();
        back.href=target.href;back.textContent=en?'Check order status':'متابعة حالة الطلب';back.hidden=false;
        if(session.paid===true){location.assign(target.href);return;}
        if(!['live','test'].includes(session.mode)||session.currency!=='USD'||
           !/^txn_[a-z0-9]{26}$/.test(session.transactionId)||typeof session.clientToken!=='string'||
           !session.clientToken.startsWith(session.mode==='test'?'test_':'live_')||
           !Number.isFinite(Number(session.total))||Number(session.total)<=0||!window.Paddle)throw Error();
        if(session.mode==='test'){
            if(['tabobooks.com','www.tabobooks.com','tabo-books-preview.onrender.com'].includes(location.hostname))throw Error();
            window.Paddle.Environment.set('sandbox');
        }
        amount.textContent=en?`Amount charged: USD ${Number(session.total).toFixed(2)}`:`المبلغ المطلوب: ${Number(session.total).toFixed(2)} دولار أمريكي`;
        window.Paddle.Initialize({token:session.clientToken,
            checkout:{settings:{displayMode:'overlay',theme:'dark',locale:en?'en':'ar',allowLogout:false,
                showAddDiscounts:false,allowedPaymentMethods:['card','paypal']}},
            eventCallback:event=>{
                if(event?.name==='checkout.completed')location.assign(target.href);
                if(event?.name==='checkout.closed')status.textContent=en?'You can check your order status or return to your cart.':'تقدر تتابع حالة طلبك أو ترجع للسلة.';
            }});
        const options={transactionId:session.transactionId};
        if(typeof session.email==='string'&&session.email.includes('@'))options.customer={email:session.email};
        window.Paddle.Checkout.open(options);
        status.textContent=en?'Complete your payment in the secure window.':'أكمل الدفع في النافذة الآمنة.';
    }catch(_){unavailable();}
    finally{clearTimeout(timeout);}
})();
