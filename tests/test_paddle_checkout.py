"""Synthetic Paddle fixtures only: no merchant, checkout, or payment is contacted."""
import copy
import hashlib
import hmac
import io
import json
import os
import time
import unittest
from unittest.mock import MagicMock, Mock, patch
from urllib.error import HTTPError

import app
import paddle_checkout as paddle
from support import HTTPCase

PID = 'txn_' + 'a' * 26
PRODUCTS = {'book20': 'pro_' + '1' * 26, 'book21': 'pro_' + '2' * 26, 'book25': 'pro_' + '3' * 26}
ENV = {'PADDLE_MODE': 'test', 'TABO_ENV': 'paddle-sandbox',
       'TABO_PUBLIC_URL': 'https://paddle-sandbox.example', 'TABO_PADDLE_ENABLED': '1',
       'TABO_PADDLE_CAPABILITY_VERIFIED': '1', 'TABO_PADDLE_SCHEMA_READY': '1',
       'PADDLE_SANDBOX_API_KEY': 'synthetic_paddle_api_key',
       'PADDLE_SANDBOX_CLIENT_TOKEN': 'test_synthetic_client_token',
       'PADDLE_SANDBOX_WEBHOOK_SECRET': 'synthetic_paddle_webhook_secret',
       'PADDLE_SANDBOX_PRODUCT_IDS': json.dumps(PRODUCTS)}


def order(**changes):
    return {'id': 'TABO-0000000000000002', 'status': 'PENDING', 'items': [{'id': 'book25'}],
            'total': 4.99, 'currency': 'USD', 'country': 'SA', 'paymentMethod': 'Paddle', 'paymentMode': 'test',
            'statusKey': '2' * 64, 'paymobOrderId': PID, 'transactionId': None,
            'buyer': {'name': 'Synthetic buyer', 'email': 'fixture@example.invalid', 'phone': '01000000000'},
            'checkoutSessionHash': app.hash_secret('synthetic-browser-secret'),
            'pricingQuote': {'paddleProducts': {'book25': PRODUCTS['book25']}}, **changes}


def remote(o=None, status='completed'):
    o = o or order()
    return {'id': PID, 'status': status, 'currency_code': 'USD', 'collection_mode': 'automatic',
            'subscription_id': None, 'discount_id': None, 'adjustments': [],
            'custom_data': {'tabo_order_id': o['id'], 'tabo_cart_sha256': paddle.cart_digest(o)},
            'items': [{'quantity': 1, 'price': {'product_id': pid, 'billing_cycle': None,
                'trial_period': None, 'tax_mode': 'internal',
                'unit_price': {'amount': str(amount), 'currency_code': 'USD'}}}
                      for _, pid, amount in paddle.priced_products(o)],
            'details': {'totals': {'total': str(paddle.amount_minor(o['total'])), 'currency_code': 'USD', 'discount': '0',
                                   'credit': '0', 'grand_total': str(paddle.amount_minor(o['total'])),
                                   'balance': '0', 'credit_to_balance': '0'},
                        'line_items': [{'product': {'id': pid, 'tax_category': 'ebooks'}}
                                       for _, pid, _ in paddle.priced_products(o)]},
            'payments': [{'payment_attempt_id': 'synthetic-capture', 'status': 'captured',
                          'amount': str(paddle.amount_minor(o['total']))}]}


def event(**changes):
    return {'event_id': 'evt_' + 'b' * 26, 'event_type': 'transaction.completed', 'data': {'id': PID}, **changes}


def signed(body, at=None):
    stamp = str(int(time.time()) if at is None else at)
    raw = json.dumps(body).encode()
    digest = hmac.new(ENV['PADDLE_SANDBOX_WEBHOOK_SECRET'].encode(), stamp.encode() + b':' + raw,
                      hashlib.sha256).hexdigest()
    return raw, {'Paddle-Signature': 'ts=' + stamp + ';h1=' + digest}


class PaddleClientTests(unittest.TestCase):
    def setUp(self):
        p = patch.dict(os.environ, ENV, clear=True); p.start(); self.addCleanup(p.stop)

    def test_optional_activation_and_test_account_cannot_accept_production_buyers(self):
        self.assertTrue(paddle.available('USD')); self.assertFalse(paddle.available('EGP'))
        for name in ('TABO_PADDLE_ENABLED', 'TABO_PADDLE_CAPABILITY_VERIFIED', 'TABO_PADDLE_SCHEMA_READY',
                     'PADDLE_SANDBOX_API_KEY', 'PADDLE_SANDBOX_WEBHOOK_SECRET', 'PADDLE_SANDBOX_PRODUCT_IDS'):
            with patch.dict(os.environ, {name: ''}): self.assertFalse(paddle.available('USD'))
        for origin in ('https://tabobooks.com', 'https://www.tabobooks.com', 'https://tabo-books-preview.onrender.com',
                       'http://unsafe.example', 'https://safe.example:invalid', 'https://user:secret@safe.example', 'https://safe.example/path'):
            with patch.dict(os.environ, {'TABO_PUBLIC_URL': origin}): self.assertFalse(paddle.configured())
        with patch.dict(os.environ, {'TABO_PADDLE_ENABLED': '0'}):
            self.assertFalse(paddle.available('USD')); self.assertTrue(paddle.configured())

    def test_product_approval_map_rejects_duplicates_invalid_ids_and_unapproved_books(self):
        self.assertTrue(paddle.eligible(['book25']))
        self.assertFalse(paddle.eligible(['book1'])); self.assertFalse(paddle.eligible(['book25', 'book25']))
        for value in ('[]', '{}', 'broken', json.dumps({'book25': 'https://evil.invalid'}),
                      json.dumps({'book1': PRODUCTS['book25'], 'book25': PRODUCTS['book25']})):
            with patch.dict(os.environ, {'PADDLE_SANDBOX_PRODUCT_IDS': value}): self.assertFalse(paddle.available('USD'))

    def test_create_uses_server_prices_one_time_approved_products_and_local_return_only(self):
        o = order(items=[{'id': 'book20'}, {'id': 'book21'}], total=7.99,
                  pricingQuote={'paddleProducts': {bid: PRODUCTS[bid] for bid in ('book20', 'book21')}})
        response = remote(o, 'draft'); response['checkout'] = {'url': 'https://evil.invalid'}
        with patch.object(paddle, 'api', return_value=response) as api:
            link, identifier = paddle.create(o)
        self.assertEqual(identifier, PID)
        self.assertEqual(link, ENV['TABO_PUBLIC_URL'] + '/paddle-checkout.html?key=' + o['statusKey'])
        payload = api.call_args.args[2]
        self.assertEqual(sum(int(x['price']['unit_price']['amount']) for x in payload['items']), 799)
        self.assertEqual([x['price']['unit_price']['amount'] for x in payload['items']], ['400', '399'])
        self.assertTrue(all(x['price']['billing_cycle'] is None and x['price']['tax_mode'] == 'internal' for x in payload['items']))
        self.assertNotIn(o['statusKey'], json.dumps(payload)); self.assertNotIn('email', json.dumps(payload))

    def test_every_binding_and_actual_payment_proof_must_match(self):
        mutations = [lambda d: d.update(currency_code='EGP'), lambda d: d.update(id='txn_' + 'z' * 26),
                     lambda d: d.update(discount_id='dsc_' + 'a' * 26), lambda d: d.update(subscription_id='sub_' + 'a' * 26),
                     lambda d: d['custom_data'].update(tabo_order_id='TABO-0000000000000003'),
                     lambda d: d['items'][0].update(quantity=2), lambda d: d['items'][0].update(quantity=True),
                     lambda d: d['items'][0]['price'].update(billing_cycle={'interval': 'month', 'frequency': 1}),
                     lambda d: d['items'][0]['price'].update(tax_mode='external'),
                     lambda d: d['items'][0]['price']['unit_price'].update(amount='1'),
                     lambda d: d['details']['totals'].update(total='1'),
                     lambda d: d['details']['line_items'][0]['product'].update(tax_category='saas'),
                     lambda d: d.update(payments=[]), lambda d: d['payments'][0].update(status='failed'),
                     lambda d: d['payments'].append(copy.deepcopy(d['payments'][0]))]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                data = remote(); mutate(data)
                with patch.object(paddle, 'api', return_value=data):
                    with self.assertRaises(paddle.PaymentMismatch): paddle.reconcile(order())
        with patch.object(paddle, 'api', return_value=remote()):
            self.assertEqual(paddle.reconcile(order()), {'transaction': PID, 'kind': 'paid', 'amount': 4.99})

    def test_credit_balance_and_cash_captures_must_settle_the_full_saved_total(self):
        for credit in (200, 499):
            data = remote(); cash_due = 499 - credit
            data['details']['totals'].update(credit=str(credit), grand_total=str(cash_due))
            data['payments'] = ([{**data['payments'][0], 'amount': str(cash_due)}] if cash_due else [])
            with patch.object(paddle, 'api', return_value=data):
                self.assertEqual(paddle.reconcile(order())['kind'], 'paid')
        for change in ({'credit': '500'}, {'credit': '-1'}, {'credit': 'NaN'}, {'credit': '1'},
                       {'grand_total': '0'}, {'balance': '1'}, {'credit_to_balance': '1'}):
            data = remote(); data['details']['totals'].update(change)
            with patch.object(paddle, 'api', return_value=data):
                with self.assertRaises(paddle.PaymentMismatch): paddle.reconcile(order())

    def test_saved_product_binding_survives_configuration_changes(self):
        with patch.dict(os.environ, {'PADDLE_SANDBOX_PRODUCT_IDS': json.dumps({'book25': 'pro_' + '9' * 26})}), \
                patch.object(paddle, 'api', return_value=remote()):
            self.assertEqual(paddle.reconcile(order())['kind'], 'paid')
            with self.assertRaises(paddle.PaymentMismatch): paddle.create(order())

    def test_adjustments_are_terminal_review_and_missing_adjustment_check_never_grants(self):
        for status in ('approved', 'pending_approval'):
            data = remote(); data['adjustments'] = [{'action': 'refund', 'status': status}]
            with patch.object(paddle, 'api', return_value=data):
                self.assertEqual(paddle.reconcile(order())['kind'], 'review_notice')
        data = remote(); del data['adjustments']
        with patch.object(paddle, 'api', return_value=data):
            with self.assertRaises(paddle.PaddleUnavailable): paddle.reconcile(order())
        with patch.object(paddle, 'api', return_value=remote(status='paid')):
            self.assertIsNone(paddle.reconcile(order()))

    def test_signature_requires_exact_raw_body_fresh_timestamp_and_supports_key_rotation(self):
        raw, headers = signed(event(), 1700000000); signature = headers['Paddle-Signature']
        self.assertTrue(paddle.verify_webhook(raw, signature, at=1700000000))
        self.assertTrue(paddle.verify_webhook(raw, signature + ';h1=' + '0' * 64, at=1700000000))
        for body, sig, at in ((raw + b' ', signature, 1700000000), (raw, signature, 1700000301),
                              (raw, signature, 1699999699), (raw, signature + ';ts=1700000000', 1700000000),
                              (raw, 'ts=1700000000;h1=bad', 1700000000)):
            self.assertFalse(paddle.verify_webhook(body, sig, at=at))

    def test_only_completed_transactions_and_relevant_signed_adjustments_are_supported(self):
        self.assertEqual(paddle.event_transaction(event()), PID)
        self.assertIsNone(paddle.event_transaction(event(event_type='transaction.paid')))
        adjustment = event(event_type='adjustment.created', data={'id': 'adj_' + 'c' * 26,
                           'transaction_id': PID, 'action': 'refund', 'status': 'approved'})
        self.assertEqual(paddle.event_transaction(adjustment), PID)
        adjustment['data']['status'] = 'rejected'
        self.assertIsNone(paddle.event_transaction(adjustment))

    def test_transport_no_redirects_bounded_reads_timeouts_and_sanitized_errors(self):
        response = Mock(); response.read.return_value = b'{"data":{"id":"synthetic"}}'
        opener = MagicMock(); opener.open.return_value.__enter__.return_value = response
        with patch.object(paddle, 'build_opener', return_value=opener):
            self.assertEqual(paddle.api('/transactions/' + PID), {'id': 'synthetic'})
        self.assertEqual(opener.open.call_args.kwargs['timeout'], 4)
        self.assertEqual(response.read.call_args.args[0], paddle.MAX_RESPONSE + 1)
        self.assertIsNone(paddle.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://evil.invalid'))
        for path in ('https://evil.invalid', '//evil.invalid', '/transactions/../customers', '/transactions/' + PID + '?x=secret'):
            with self.assertRaises(paddle.PaddleUnavailable): paddle.api(path)
        error = HTTPError('https://synthetic.invalid', 503, 'failure', {}, io.BytesIO(b'PRIVATE SECRET'))
        opener.open.side_effect = error
        with patch.object(paddle, 'build_opener', return_value=opener):
            with self.assertRaises(paddle.PaddleUnavailable) as caught: paddle.api('/transactions/' + PID)
        self.assertNotIn('PRIVATE', str(caught.exception)); self.assertEqual(caught.exception.status, 503)


class PaddleHTTPTests(HTTPCase):
    def setUp(self):
        super().setUp()
        p = patch.dict(os.environ, ENV); p.start(); self.addCleanup(p.stop)

    def test_disabled_provider_rejects_before_orders_and_existing_gateways_remain(self):
        with patch.object(app.store, 'insert') as insert:
            self.assertEqual(self.post('/api/orders', {'paymentProvider': 'paddle'})[0], 403)
            insert.assert_not_called()
        with self.opener.open(self.base + '/api/store-config?country=SA') as response:
            config = json.loads(response.read())
        self.assertEqual(config['allowedPaymentProviders'], ['kashier', 'paypal'])
        self.assertFalse(config['paddleAvailable']); self.assertEqual(config['paddleBooks'], [])

    def test_server_prices_and_snapshots_approved_books_with_existing_bundle_and_egypt_prices(self):
        for country in ('SA', 'EG'):
            saved = []
            with patch.object(app, 'paddle_ready', return_value=True), \
                    patch.object(app.Handler, 'pricing_country', return_value=country), \
                    patch.object(app.store, 'insert', side_effect=lambda value: saved.append(copy.deepcopy(value))), \
                    patch.object(app.store, 'patch', return_value=order()), \
                    patch.object(paddle, 'create', return_value=(ENV['TABO_PUBLIC_URL'] + '/paddle-checkout.html?key=' + '2' * 64, PID)), \
                    patch.object(app.checkout_pricing, 'issue') as quote:
                body = {'paymentProvider': 'paddle', 'items': [{'id': 'book20'}, {'id': 'book21'}],
                        'total': 1, 'currency': 'EGP', 'customer': {
                            'name': 'Synthetic buyer', 'email': 'fixture@example.invalid', 'phone': '01000000000'}}
                status, result, _ = self.post('/api/orders', body)
            self.assertEqual(status, 201, result)
            self.assertEqual(saved[0]['total'], 7.99); self.assertEqual(saved[0]['currency'], 'USD')
            self.assertEqual(saved[0]['paymentMethod'], 'Paddle'); self.assertEqual(saved[0]['paymentMode'], 'test')
            self.assertEqual(saved[0]['pricingQuote']['paddleProducts'], {bid: PRODUCTS[bid] for bid in ('book20', 'book21')})
            if country == 'EG': self.assertEqual(saved[0]['pricingQuote']['displayTotal'], '279.99')
            quote.assert_not_called()

    def test_unapproved_books_and_stale_catalog_are_rejected_before_side_effects(self):
        with patch.object(app, 'paddle_ready', return_value=True), patch.object(app.store, 'insert') as insert:
            self.assertEqual(self.post('/api/orders', {'paymentProvider': 'paddle', 'items': [{'id': 'book1'}]})[0], 403)
            self.assertEqual(self.post('/api/orders', {'paymentProvider': 'paddle', 'catalogRevision': 'stale'})[0], 409)
            insert.assert_not_called()

    def test_checkout_session_needs_its_browser_cookie_and_never_returns_server_secrets(self):
        self.install(order())
        body = {'key': order()['statusKey']}
        cookie = {'Cookie': app.checkout_cookie_name(order()['id']) + '=synthetic-browser-secret'}
        with patch.object(app, 'paddle_ready', return_value=True):
            self.assertEqual(self.post('/api/paddle/session', body)[0], 403)
            self.assertEqual(self.post('/api/paddle/session', body, {**cookie, 'Sec-Fetch-Site': 'cross-site'})[0], 403)
            status, result, _ = self.post('/api/paddle/session', body, cookie)
        self.assertEqual(status, 200); self.assertEqual(result['transactionId'], PID)
        self.assertEqual(result['clientToken'], ENV['PADDLE_SANDBOX_CLIENT_TOKEN'])
        self.assertNotIn(ENV['PADDLE_SANDBOX_API_KEY'], json.dumps(result))
        self.assertNotIn(ENV['PADDLE_SANDBOX_WEBHOOK_SECRET'], json.dumps(result))

    def test_invalid_raw_signature_never_reads_orders_or_grants_downloads(self):
        body = event(); _, headers = signed(body); body['data']['id'] = 'txn_' + 'z' * 26
        with patch.object(app.store, 'find') as lookup, patch.object(app.store, 'apply_paddle_event') as journal:
            self.assertEqual(self.post('/api/paddle/webhook', body, headers)[0], 401)
            lookup.assert_not_called(); journal.assert_not_called()

    def test_default_payment_link_transaction_requires_its_original_browser_cookie(self):
        self.install(order())
        body = {'transactionId': PID}
        cookie = {'Cookie': app.checkout_cookie_name(order()['id']) + '=synthetic-browser-secret'}
        with patch.object(app, 'paddle_ready', return_value=True):
            self.assertEqual(self.post('/api/paddle/session', body)[0], 403)
            self.assertEqual(self.post('/api/paddle/session', {**body, 'key': order()['statusKey']}, cookie)[0], 403)
            status, result, _ = self.post('/api/paddle/session', body, cookie)
        self.assertEqual(status, 200)
        self.assertEqual(result['transactionId'], PID)
        self.assertEqual(result['returnUrl'], '/pending.html?key=' + order()['statusKey'])

    def test_only_server_verified_completed_payments_reach_the_atomic_journal(self):
        self.install(order()); body = event(); _, headers = signed(body)
        with patch.object(paddle, 'reconcile', return_value=None), patch.object(app.store, 'apply_paddle_event') as journal:
            self.assertEqual(self.post('/api/paddle/webhook', body, headers)[0], 503); journal.assert_not_called()
        with patch.object(paddle, 'api', return_value=remote()), \
                patch.object(app.store, 'apply_paddle_event', return_value={'ok': True, 'status': 'PAID'}) as journal:
            self.assertTrue(self.post('/api/paddle/webhook', body, headers)[1]['paid']); journal.assert_called_once()

    def test_signed_refund_notice_suspends_without_regrant_or_automatic_restoration(self):
        self.install(order(status='PAID'))
        body = event(event_type='adjustment.created', data={'id': 'adj_' + 'c' * 26,
                     'transaction_id': PID, 'action': 'refund', 'status': 'approved'})
        _, headers = signed(body)
        with patch.object(paddle, 'reconcile') as verify, \
                patch.object(app.store, 'apply_paddle_event', return_value={'ok': True, 'status': 'REVIEW'}) as journal:
            self.assertFalse(self.post('/api/paddle/webhook', body, headers)[1]['paid'])
            self.assertEqual(journal.call_args.args[1]['kind'], 'review_notice'); verify.assert_not_called()

    def test_paddle_csp_and_scripts_are_confined_to_its_checkout_page(self):
        with self.opener.open(self.base + '/paddle-checkout.html') as response:
            csp = response.headers['Content-Security-Policy']; source = response.read().decode()
            self.assertIn('noindex', response.headers['X-Robots-Tag'])
            self.assertIn('https://sandbox-buy.paddle.com', csp)
            self.assertIn('https://sandbox-create-checkout.paddle.com', csp)
            self.assertNotIn('API_KEY', source)
        with self.opener.open(self.base + '/checkout') as response:
            self.assertNotIn('paddle.com', response.headers['Content-Security-Policy'])
        with self.opener.open(self.base + '/paddle-checkout.js') as response:
            self.assertEqual(response.status, 200)
