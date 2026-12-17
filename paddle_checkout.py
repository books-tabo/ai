"""Optional Paddle checkout for explicitly approved e-books.

Prices are calculated by TABO, sent as one-time, tax-inclusive custom prices,
and checked again using Paddle's authenticated API before granting downloads.
No credentials, buyer data, or provider response bodies are logged.
"""
import hashlib
import hmac
import json
import os
import re
import time
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASES = {'test': 'https://sandbox-api.paddle.com', 'live': 'https://api.paddle.com'}
TRANSACTION = re.compile(r'txn_[a-z0-9]{26}')
PRODUCT = re.compile(r'pro_[a-z0-9]{26}')
EVENT = re.compile(r'evt_[a-z0-9]{26}')
ORDER = re.compile(r'TABO-[A-F0-9]{16}')
MAX_RESPONSE = 1_048_576
SIGNATURE_TOLERANCE = 300


class PaddleUnavailable(RuntimeError):
    def __init__(self, status=None):
        self.status = status if isinstance(status, int) else None
        super().__init__('Paddle temporarily unavailable')


class PaymentMismatch(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def mode():
    value = os.environ.get('PADDLE_MODE', '').strip()
    return value if value in BASES else ''


def credential(name):
    prefix = 'SANDBOX' if mode() == 'test' else 'LIVE'
    return os.environ.get('PADDLE_' + prefix + '_' + name, '').strip() if mode() else ''


def product_map():
    """Only merchant-reviewed titles may be offered through this provider."""
    try:
        value = json.loads(credential('PRODUCT_IDS'))
        if (not isinstance(value, dict) or not 1 <= len(value) <= 1000 or
                any(not re.fullmatch(r'book[1-9][0-9]*', key) or
                    not isinstance(pid, str) or not PRODUCT.fullmatch(pid)
                    for key, pid in value.items()) or len(set(value.values())) != len(value)):
            return {}
        return value
    except (ValueError, TypeError):
        return {}


def public_origin():
    value = os.environ.get('TABO_PUBLIC_URL', '').rstrip('/')
    try:
        parsed = urlparse(value)
        valid = (parsed.scheme == 'https' and parsed.hostname and parsed.port in (None, 443) and
                 not (parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path))
    except ValueError:
        valid = False
    if not valid:
        return ''
    return value


def configured():
    if not mode() or os.environ.get('TABO_PADDLE_SCHEMA_READY') != '1' or not public_origin():
        return False
    if not all(16 <= len(credential(name)) <= 512 and
               all(33 <= ord(char) <= 126 for char in credential(name))
               for name in ('API_KEY', 'CLIENT_TOKEN', 'WEBHOOK_SECRET')):
        return False
    token_prefix = 'test_' if mode() == 'test' else 'live_'
    if not credential('CLIENT_TOKEN').startswith(token_prefix):
        return False
    if mode() == 'test' and (os.environ.get('TABO_ENV') != 'paddle-sandbox' or
                            urlparse(public_origin()).hostname in (
                                'tabobooks.com', 'www.tabobooks.com',
                                'tabo-books-preview.onrender.com')):
        return False
    return True


def available(currency):
    approval = ('TABO_PADDLE_LIVE_APPROVED' if mode() == 'live'
                else 'TABO_PADDLE_CAPABILITY_VERIFIED')
    return (currency == 'USD' and os.environ.get('TABO_PADDLE_ENABLED') == '1' and
            os.environ.get(approval) == '1' and bool(product_map()) and configured())


def eligible(ids):
    products = product_map()
    return bool(ids) and len(set(ids)) == len(ids) and all(bid in products for bid in ids)


def catalog_revision():
    return hashlib.sha256(json.dumps(product_map(), sort_keys=True).encode()).hexdigest()[:12]


def browser_origins():
    prefix = 'sandbox-' if mode() == 'test' else ''
    return {'frame': 'https://' + prefix + 'buy.paddle.com',
            'connect': BASES.get(mode(), '') + ' https://' + prefix + 'create-checkout.paddle.com',
            'script': 'https://cdn.paddle.com'}


def api(path, method='GET', payload=None):
    if not configured() or not re.fullmatch(
            r'/transactions(?:/txn_[a-z0-9]{26}(?:\?include=adjustments)?)?', path):
        raise PaddleUnavailable()
    if method not in ('GET', 'POST') or (method == 'POST' and path != '/transactions'):
        raise PaddleUnavailable()
    request = Request(BASES[mode()] + path,
                      data=json.dumps(payload).encode() if payload is not None else None,
                      method=method, headers={'Authorization': 'Bearer ' + credential('API_KEY'),
                                              'Paddle-Version': '1', 'Accept': 'application/json',
                                              'Content-Type': 'application/json'})
    try:
        with build_opener(NoRedirect()).open(request, timeout=4) as response:
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError()
        result = json.loads(raw)
        if not isinstance(result, dict) or not isinstance(result.get('data'), dict):
            raise ValueError()
        return result['data']
    except (HTTPError, URLError, TimeoutError, ConnectionError, OSError, ValueError) as error:
        raise PaddleUnavailable(getattr(error, 'code', None)) from None


def amount_minor(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or not 0 < amount < 1_000_000 or amount != amount.quantize(Decimal('.01')):
            raise ValueError()
        return int(amount * 100)
    except (ValueError, InvalidOperation, TypeError):
        raise PaymentMismatch('Invalid amount') from None


def priced_products(order):
    """The saved product IDs continue binding older orders after catalog updates."""
    products = (order.get('pricingQuote') or {}).get('paddleProducts')
    ids = [item.get('id') for item in order.get('items', []) if isinstance(item, dict)]
    if (not ids or len(ids) != len(order.get('items', [])) or len(set(ids)) != len(ids) or
            not isinstance(products, dict) or set(products) != set(ids) or
            any(not isinstance(pid, str) or not PRODUCT.fullmatch(pid) for pid in products.values()) or
            len(set(products.values())) != len(products)):
        raise PaymentMismatch('Invalid product binding')
    total = amount_minor(order.get('total'))
    unit, remainder = divmod(total, len(ids))
    if unit < 1:
        raise PaymentMismatch('Invalid item amount')
    # Cart savings are allocated deterministically; cents always sum to the
    # existing server-calculated bundle/quantity total without rounding drift.
    return [(bid, products[bid], unit + int(index < remainder))
            for index, bid in enumerate(sorted(ids))]


def cart_digest(order):
    value = [order['id'], 'USD', priced_products(order)]
    return hashlib.sha256(json.dumps(value, separators=(',', ':')).encode()).hexdigest()


def bound_transaction(order, data, expected_id=True):
    if (order.get('paymentMethod') != 'Paddle' or order.get('paymentMode') != mode() or
            order.get('currency') != 'USD' or not ORDER.fullmatch(order.get('id', '')) or
            not isinstance(data, dict) or not TRANSACTION.fullmatch(str(data.get('id', ''))) or
            (expected_id and data.get('id') != order.get('paymobOrderId')) or
            data.get('currency_code') != 'USD' or data.get('collection_mode') != 'automatic' or
            data.get('subscription_id') is not None or data.get('discount_id') is not None):
        raise PaymentMismatch('Payment binding mismatch')
    custom = data.get('custom_data')
    if (not isinstance(custom, dict) or custom.get('tabo_order_id') != order['id'] or
            custom.get('tabo_cart_sha256') != cart_digest(order)):
        raise PaymentMismatch('Payment reference mismatch')
    expected = {pid: amount for _, pid, amount in priced_products(order)}
    items = data.get('items')
    if not isinstance(items, list) or len(items) != len(expected):
        raise PaymentMismatch('Item count mismatch')
    seen = set()
    for item in items:
        price = item.get('price', {}) if isinstance(item, dict) else {}
        pid = price.get('product_id')
        if (pid not in expected or pid in seen or type(item.get('quantity')) is not int or
                item['quantity'] != 1 or price.get('billing_cycle') is not None or
                price.get('trial_period') is not None or price.get('tax_mode') != 'internal' or
                price.get('unit_price') != {'amount': str(expected[pid]), 'currency_code': 'USD'}):
            raise PaymentMismatch('Item price mismatch')
        seen.add(pid)


def create(order):
    if not available(order.get('currency')) or not eligible([item['id'] for item in order['items']]):
        raise PaddleUnavailable()
    if order.get('paymentMode') != mode():
        raise PaymentMismatch('Invalid payment mode')
    if any(product_map().get(bid) != pid for bid, pid, _ in priced_products(order)):
        raise PaymentMismatch('Product approval changed')
    payload = {'collection_mode': 'automatic', 'currency_code': 'USD',
               'custom_data': {'tabo_order_id': order['id'], 'tabo_cart_sha256': cart_digest(order)},
               'checkout': {'url': public_origin() + '/paddle-checkout.html'},
               'items': [{'quantity': 1, 'price': {
                   'product_id': pid, 'description': 'TABO PDF cart ' + order['id'],
                   'name': 'PDF — one-time purchase', 'billing_cycle': None, 'trial_period': None,
                   'tax_mode': 'internal', 'quantity': {'minimum': 1, 'maximum': 1},
                   'unit_price': {'amount': str(amount), 'currency_code': 'USD'}}}
                         for _, pid, amount in priced_products(order)]}
    # No automatic POST retry: a timeout can leave an unbound draft, never a
    # browser-payable link or an entitlement. Fulfilment has a durable journal.
    data = api('/transactions', 'POST', payload)
    bound_transaction(order, data, expected_id=False)
    if data.get('status') not in ('draft', 'ready'):
        raise PaymentMismatch('Unexpected transaction status')
    return (public_origin() + '/paddle-checkout.html?' + urlencode({'key': order['statusKey']}),
            data['id'])


def reconcile(order):
    identifier = order.get('paymobOrderId', '')
    if not isinstance(identifier, str) or not TRANSACTION.fullmatch(identifier):
        raise PaymentMismatch('Invalid transaction')
    data = api('/transactions/' + identifier + '?include=adjustments')
    bound_transaction(order, data)
    if 'adjustments' not in data or (data['adjustments'] is not None and not isinstance(data['adjustments'], list)):
        raise PaddleUnavailable()
    if any(isinstance(adj, dict) and adj.get('status') in ('approved', 'pending_approval') and
           adj.get('action') in ('refund', 'credit', 'chargeback', 'chargeback_warning')
           for adj in data['adjustments'] or []):
        return {'transaction': identifier, 'kind': 'review_notice', 'amount': order['total']}
    if data.get('status') != 'completed':
        return None
    totals = data.get('details', {}).get('totals', {})
    expected = str(amount_minor(order['total']))
    if totals.get('total') != expected or totals.get('currency_code') != 'USD' or totals.get('discount') != '0':
        raise PaymentMismatch('Paid total mismatch')
    credit, cash_due = totals.get('credit'), totals.get('grand_total')
    if (not all(isinstance(value, str) and re.fullmatch(r'[0-9]{1,16}', value) for value in (credit, cash_due)) or
            int(credit) > int(expected) or int(cash_due) != int(expected) - int(credit) or
            totals.get('balance') != '0' or totals.get('credit_to_balance') != '0'):
        raise PaymentMismatch('Credit and balance mismatch')
    lines = data.get('details', {}).get('line_items')
    approved = {pid for _, pid, _ in priced_products(order)}
    if (not isinstance(lines, list) or len(lines) != len(approved) or
            {line.get('product', {}).get('id') for line in lines if isinstance(line, dict)} != approved or
            any(not isinstance(line, dict) or line.get('product', {}).get('tax_category') != 'ebooks' for line in lines)):
        raise PaymentMismatch('E-book classification mismatch')
    payments = data.get('payments')
    captured = [payment for payment in payments if isinstance(payment, dict) and
                payment.get('status') == 'captured'] if isinstance(payments, list) else []
    try:
        references = [p['payment_attempt_id'] for p in captured]
        if (not isinstance(payments, list) or any(not isinstance(ref, str) or not ref for ref in references) or
                len(set(references)) != len(references) or
                any(not isinstance(p.get('amount'), str) or not p['amount'].isdigit() for p in captured) or
                sum(int(p['amount']) for p in captured) != int(cash_due)):
            raise ValueError()
    except (KeyError, ValueError, TypeError):
        raise PaymentMismatch('Capture proof mismatch') from None
    return {'transaction': identifier, 'kind': 'paid', 'amount': order['total']}


def verify_webhook(raw, signature, at=None):
    if not configured() or not isinstance(raw, bytes) or not isinstance(signature, str) or len(signature) > 2048:
        return False
    timestamps, signatures = [], []
    for pair in signature.split(';'):
        key, sep, value = pair.strip().partition('=')
        if not sep:
            return False
        if key == 'ts':
            timestamps.append(value)
        elif key == 'h1':
            signatures.append(value)
    if (len(timestamps) != 1 or not re.fullmatch(r'[0-9]{10}', timestamps[0]) or
            not 1 <= len(signatures) <= 5 or any(not re.fullmatch(r'[a-f0-9]{64}', sig) for sig in signatures)):
        return False
    current = time.time() if at is None else at
    if abs(current - int(timestamps[0])) > SIGNATURE_TOLERANCE:
        return False
    expected = hmac.new(credential('WEBHOOK_SECRET').encode(), timestamps[0].encode() + b':' + raw,
                        hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, sig) for sig in signatures)


def event_transaction(event):
    if not isinstance(event, dict) or not EVENT.fullmatch(str(event.get('event_id', ''))):
        return None
    data = event.get('data')
    if not isinstance(data, dict):
        return None
    kind = event.get('event_type')
    if kind == 'transaction.completed':
        identifier = data.get('id')
    elif kind in ('adjustment.created', 'adjustment.updated'):
        if (not re.fullmatch(r'adj_[a-z0-9]{26}', str(data.get('id', ''))) or
                data.get('action') not in ('refund', 'credit', 'chargeback', 'chargeback_warning') or
                data.get('status') not in ('approved', 'pending_approval')):
            return None
        identifier = data.get('transaction_id')
    else:
        return None
    return identifier if isinstance(identifier, str) and TRANSACTION.fullmatch(identifier) else None
