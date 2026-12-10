"""Both payment gateways in both price regions, with synthetic payment clients."""
import copy
import json
from decimal import Decimal
from unittest.mock import patch

import app
from support import HTTPCase


class DualPaymentTests(HTTPCase):
    def setUp(self):
        super().setUp();self.install()
        for target,name,value in ((app,'checkout_ready',True),(app,'paypal_ready',True),
                (app.checkout_pricing,'usd_egp_rate',(Decimal('50'),'2026-12-10'))):
            p=patch.object(target,name,return_value=value);p.start();self.addCleanup(p.stop)
        def insert(value):self.db.orders[value['id']]=copy.deepcopy(value)
        p=patch.object(app.store,'insert',side_effect=insert);self.insert=p.start();self.addCleanup(p.stop)
        self.customer={'name':'Synthetic Buyer','email':'buyer@example.invalid','phone':'+96598726788'}
        self.paypal_link=('https://www.sandbox.paypal.com/checkoutnow?token=PAYPALORDER1234567','PAYPALORDER1234567')
        self.kashier_link=('https://payments.kashier.io/session/synthetic','session-synthetic')

    def config(self,country='SA'):
        with self.opener.open(self.base+'/api/store-config?country='+country) as response:return json.load(response)

    def test_both_gateways_are_allowed_in_every_region_without_changing_trusted_prices(self):
        for ip,requested,currency,unit in [('41.32.1.1','KW','EGP',149.99),
                ('8.8.8.8','EG','USD',4.99),('8.8.8.8','KW','USD',4.99)]:
            with patch.object(app.Handler,'client_id',return_value=ip):
                data=self.config(requested)
                self.assertEqual(data['paymentProvider'],'kashier')
                self.assertEqual(data['allowedPaymentProviders'],['kashier','paypal'])
                self.assertEqual(data['currency'],currency);self.assertEqual(data['chargeCurrency'],'EGP')
                self.assertTrue(data['checkoutEnabled']);self.assertTrue(data['kashierAvailable']);self.assertTrue(data['paypalAvailable'])
                self.assertTrue(all(p['price']==unit for p in data['bookPolicies'].values()))
                if currency=='EGP':
                    self.assertEqual(data['paypalPricing']['currency'],'USD')
                    self.assertEqual(data['paypalPricing']['offers'],self.config('EG')['paypalPricing']['offers'])
                    self.assertTrue(all(p['price']==4.99 for p in data['paypalPricing']['bookPolicies'].values()))
                else:self.assertNotIn('paypalPricing',data)
                with self.opener.open(self.base+'/api/config') as response:
                    self.assertEqual(json.load(response),{'paymentProvider':'kashier','checkoutEnabled':True})

    def test_unknown_providers_are_rejected_before_side_effects(self):
        with patch.object(app,'payment_checkout') as kashier,patch.object(app.paypal_checkout,'create') as paypal, \
             patch.object(app.checkout_pricing,'issue') as quote:
            for ip in ['8.8.8.8','41.32.1.1']:
                with patch.object(app.Handler,'client_id',return_value=ip):
                    for provider in ['paymob','other']:
                        for path in ['/api/orders','/api/checkout-quote']:
                            code,body,_=self.post(path,{'paymentProvider':provider,'items':[{'id':'book20'}],
                                'customer':self.customer})
                            self.assertEqual((code,body['code']),(403,'PAYMENT_PROVIDER_NOT_ALLOWED'))
            self.insert.assert_not_called();kashier.assert_not_called();paypal.assert_not_called();quote.assert_not_called()

    def test_paypal_uses_exact_usd_prices_in_both_regions_and_does_not_need_fx(self):
        cases=[(['book20'],4.99,149.99),(['book20','book21'],7.99,279.99),
               (['book20','book21','book22','book23'],13.99,539.99),(list(app.BOOKS),90.85,3535.85)]
        with patch.object(app.paypal_checkout,'create',return_value=self.paypal_link) as paypal, \
             patch.object(app,'payment_checkout') as kashier,patch.object(app.checkout_pricing,'issue') as issue, \
             patch.object(app.checkout_pricing,'verify') as verify:
            for ip in ['8.8.8.8','41.32.1.1']:
                with patch.object(app.Handler,'client_id',return_value=ip):
                    for ids,usd,egp in cases:
                        app.RATE_LIMITER=app.SlidingWindowLimiter()
                        request={'country':'EG' if ip=='8.8.8.8' else 'KW','paymentProvider':'paypal',
                                 'items':[{'id':bid,'price':0.01} for bid in ids],
                                 'customer':self.customer,'total':1,'currency':'EGP','paypalPricing':{'total':0.01}}
                        code,body,_=self.post('/api/checkout-quote',request)
                        self.assertEqual((code,body['quote']),(200,None))
                        code,body,_=self.post('/api/orders',request)
                        self.assertEqual(code,201)
                        self.assertEqual((body['order']['total'],body['order']['currency']),(usd,'USD'))
                        saved=paypal.call_args.args[0]
                        self.assertEqual(saved['paymentMethod'],'PayPal')
                        self.assertEqual(saved['country'],'EG' if ip=='41.32.1.1' else 'SA')
                        if ip=='41.32.1.1':
                            self.assertEqual(app.payment_price_summary(saved),{'displayCurrency':'EGP','displayTotal':f'{egp:.2f}',
                                'chargeCurrency':'USD','chargeTotal':f'{usd:.2f}'})
                        else:self.assertIsNone(saved['pricingQuote'])
            kashier.assert_not_called();issue.assert_not_called();verify.assert_not_called()

    def test_kashier_is_default_outside_egypt_with_a_frozen_disclosed_egp_charge(self):
        with patch.object(app.Handler,'client_id',return_value='8.8.8.8'), \
             patch.object(app,'payment_checkout',return_value=self.kashier_link) as kashier, \
             patch.object(app.paypal_checkout,'create') as paypal:
            request={'country':'EG','items':[{'id':'book20'}],'customer':self.customer,'total':1,'currency':'USD'}
            code,body,_=self.post('/api/checkout-quote',request)
            self.assertEqual(code,200)
            q=body['quote'];self.assertEqual((q['displayTotal'],q['chargeTotal']),('4.99','249.50'))
            with patch.object(app.checkout_pricing,'usd_egp_rate',side_effect=AssertionError('reuse frozen quote')):
                code,body,_=self.post('/api/orders',{**request,'quoteToken':q['token']})
            self.assertEqual(code,201)
            self.assertEqual((body['order']['total'],body['order']['currency']),(249.50,'EGP'))
            saved=kashier.call_args.args[0]
            self.assertEqual(saved['paymentMethod'],'Kashier');self.assertEqual(saved['country'],'SA')
            self.assertNotIn('token',saved['pricingQuote']);paypal.assert_not_called()

    def test_egypt_kashier_price_cannot_be_changed_by_country_or_currency_headers(self):
        with patch.object(app.Handler,'client_id',return_value='41.32.1.1'), \
             patch.object(app,'payment_checkout',return_value=self.kashier_link) as kashier, \
             patch.object(app.paypal_checkout,'create') as paypal:
            code,body,_=self.post('/api/orders',{'country':'KW','items':[{'id':'book20'}],
                'customer':self.customer,'total':1,'currency':'USD'},
                {'CF-IPCountry':'KW','X-Country':'KW','X-Forwarded-For':'8.8.8.8'})
            self.assertEqual(code,201)
            self.assertEqual((body['order']['total'],body['order']['currency']),(149.99,'EGP'))
            self.assertEqual(kashier.call_args.args[0]['paymentMethod'],'Kashier');paypal.assert_not_called()

    def test_unavailable_gateway_does_not_disable_the_other_or_switch_a_submitted_choice(self):
        for down,up in [('paypal','kashier'),('kashier','paypal')]:
            app.RATE_LIMITER=app.SlidingWindowLimiter()
            with patch.object(app.Handler,'client_id',return_value='41.32.1.1'), \
                 patch.object(app,'paypal_ready',return_value=down!='paypal'), \
                 patch.object(app,'checkout_ready',return_value=down!='kashier'), \
                 patch.object(app,'payment_checkout',return_value=self.kashier_link) as kashier, \
                 patch.object(app.paypal_checkout,'create',return_value=self.paypal_link) as paypal:
                config=self.config()
                self.assertTrue(config['checkoutEnabled']);self.assertFalse(config[down+'Available']);self.assertTrue(config[up+'Available'])
                request={'paymentProvider':down,'items':[{'id':'book20'}],'customer':self.customer}
                count=self.insert.call_count
                self.assertEqual(self.post('/api/orders',request)[0],503)
                self.assertEqual(self.insert.call_count,count);kashier.assert_not_called();paypal.assert_not_called()
                self.assertEqual(self.post('/api/orders',{**request,'paymentProvider':up})[0],201)

    def test_old_regional_pages_must_refresh_before_either_gateway_creates_an_order(self):
        config=self.config()
        old=config['catalogRevision'].replace('dual-payments-v2','regional-payments-v1')
        with patch.object(app,'payment_checkout') as kashier,patch.object(app.paypal_checkout,'create') as paypal:
            for provider in ['paypal','kashier']:
                code,body,_=self.post('/api/orders',{'catalogRevision':old,'paymentProvider':provider,
                    'items':[{'id':'book20'}],'customer':self.customer})
                self.assertEqual((code,body['code']),(409,'CATALOG_REFRESH_REQUIRED'))
            self.insert.assert_not_called();kashier.assert_not_called();paypal.assert_not_called()
