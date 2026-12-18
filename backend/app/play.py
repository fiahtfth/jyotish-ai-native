"""Google Play one-time purchases. The device can supply a token, never a credit amount."""
import hashlib
import hmac
import os
import secrets
from datetime import timedelta
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.service_account import Credentials
from sqlalchemy.exc import IntegrityError

from . import billing
from .config import settings
from .db import CreditBalance, PlayOrder, _utcnow

PACKAGE = "com.jyotishai.chat"
BASE = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/" + PACKAGE
SCOPE = "https://www.googleapis.com/auth/androidpublisher"
CONSUMED = "CONSUMPTION_STATE_CONSUMED"


def cipher():
    try:
        return Fernet(settings.PLAY_ENCRYPTION_KEY.encode())
    except (ValueError, TypeError):
        raise HTTPException(503, "Payment key unavailable.") from None


def configured():
    if not settings.PLAY_CREDENTIALS_FILE or not os.path.isfile(settings.PLAY_CREDENTIALS_FILE):
        return False
    try:
        cipher()
        return True
    except HTTPException:
        return False


class Play:
    def __init__(self):
        try:
            credentials = Credentials.from_service_account_file(settings.PLAY_CREDENTIALS_FILE, scopes=[SCOPE])
            self.session = AuthorizedSession(credentials)
        except Exception:
            raise HTTPException(503, "Play verification is not configured.") from None

    def call(self, path, method="GET", **kwargs):
        # Publisher API URLs contain purchase tokens. Never return a raw provider
        # exception, URL, response body or credentials in logs / client errors.
        try:
            response = self.session.request(method, BASE + path, timeout=(4, 12), **kwargs)
            if response.ok:
                return response.json() if response.content else {}
            if response.status_code in (400, 404, 410):
                raise HTTPException(400, "Google Play could not verify this product or purchase.")
        except HTTPException:
            raise
        except Exception:
            pass
        raise HTTPException(503, "Unable to reach Google Play. Retry shortly.")

    def purchase(self, token):
        return self.call("/purchases/productsv2/tokens/" + quote(token, safe=""))

    def consume(self, sku, token):
        self.call(f"/purchases/products/{sku}/tokens/{quote(token, safe='')}:consume", "POST")

    def order(self, order_id):
        return self.call("/orders/" + quote(order_id, safe=""))

    def product(self, sku):
        return self.call("/oneTimeProducts/" + sku)

    def voids(self):
        params = {"type": 0, "maxResults": 1000}
        while True:
            page = self.call("/purchases/voidedpurchases", params=params)
            yield from page.get("voidedPurchases", [])
            token = page.get("tokenPagination", {}).get("nextPageToken")
            if not token:
                return
            params = {"token": token}


def paise(money):
    if not money or money.get("currencyCode") != "INR":
        return None
    # Round sub-paise settlement estimates once, without floating point.
    return int(money.get("units", 0)) * 100 + (int(money.get("nanos", 0)) + 5000000) // 10000000


def store_price(product, sku):
    options = [o for o in product.get("purchaseOptions", []) if o.get("state") == "ACTIVE"]
    if (product.get("productId") != sku or product.get("packageName") != PACKAGE
            or len(options) != 1 or "buyOption" not in options[0]):
        return None
    return next((paise(r.get("price")) for r in options[0].get("regionalPricingAndAvailabilityConfigs", [])
                 if r.get("regionCode") == "IN" and r.get("availability") == "AVAILABLE"), None)


def can_buy(user, config, row):
    return (settings.PLAY_MODE in ("test", "live") and config.mode == settings.PLAY_MODE
            and configured() and (config.mode == "live" or billing.tester(user))
            and not (row and row.purchases_paused))


def account_id(user):
    return hmac.new(settings.JWT_SECRET.encode(),
                    f"play/{user.id}/{user.created_at.isoformat()}".encode(), "sha256").hexdigest()


def intent(db, user, version, sku):
    current, config = billing.policy(db)
    pack = next((p for p in config.catalogue() if p["sku"] == sku), None)
    if version != current or not pack:
        raise HTTPException(409, "Price changed. Open credits again to review the new price.")
    if not can_buy(user, config, db.get(CreditBalance, user.id)):
        raise HTTPException(403, "Purchases are currently unavailable.")
    # Verify the actual SKU against Google immediately before opening Play's
    # purchase sheet. A stale price or revoked API permission must stop checkout.
    if store_price(Play().product(sku), sku) != pack["paise"]:
        raise HTTPException(409, "The Play price has changed. Refresh your credits before trying again.")
    ref = secrets.token_hex(24)
    account = account_id(user)
    db.add(PlayOrder(id=ref, account=account, user_id=user.id, version=current, sku=sku,
                     mode=config.mode, status="started", credits=pack["credits"],
                     bonus=pack["bonus"], paise=pack["paise"]))
    db.commit()
    return dict(intent=ref, account=account, sku=sku, paise=pack["paise"], mode=config.mode)


def fingerprint(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _lock(db, ref):
    # A no-op write also serializes concurrent callbacks under SQLite.
    queue = db.query(PlayOrder).filter_by(id=ref)
    if not queue.update({PlayOrder.status: PlayOrder.status}, synchronize_session=False):
        raise HTTPException(404, "Purchase not found.")
    return queue.populate_existing().one()


def reverse(db, ref):
    row = _lock(db, ref)
    if row.refunded_at:
        db.rollback()
        return
    if row.granted_at and row.user_id:
        wallet = billing.locked(db, row.user_id)
        trial = row.mode == "test"
        due = row.credits + row.bonus
        amount = min(due, wallet.test_credits if trial else wallet.purchased_credits)
        if amount:
            billing.adjust(db, wallet, -amount, "test" if trial else "purchased", "refund",
                           "void:" + row.id, "Google Play reversal")
        row.shortfall = due - amount
        if row.shortfall and not trial:
            wallet.purchases_paused = True
    row.status = "refunded" if row.granted_at else "cancelled"
    row.refunded_at = row.checked_at = _utcnow()
    row.ciphertext = None
    db.commit()


def _consume(db, ref, api, token, already_consumed):
    row = _lock(db, ref)
    if row.consumed_at or row.refunded_at or not row.granted_at:
        db.rollback()
        return
    if not already_consumed:
        try:
            api.consume(row.sku, token)
        except HTTPException:
            # The committed ledger is the durable retry queue. Never grant again.
            row.checked_at = _utcnow()
            db.commit()
            return
    row.status = "completed"
    row.consumed_at = row.checked_at = _utcnow()
    row.ciphertext = None
    db.commit()


def verify(db, ref, token, uid, api=None):
    row = db.get(PlayOrder, ref)
    digest = fingerprint(token)
    if (not row or not uid or row.user_id != uid or (row.digest and row.digest != digest)):
        raise HTTPException(403, "Purchase does not match this account.")
    if row.refunded_at or row.consumed_at:
        return row
    api = api or Play()
    receipt = api.purchase(token)
    items = receipt.get("productLineItem") or []
    item = items[0] if len(items) == 1 else {}
    offer = item.get("productOfferDetails") or {}
    state = (receipt.get("purchaseStateContext") or {}).get("purchaseState")
    if (not row.account or receipt.get("obfuscatedExternalAccountId") != row.account
            or receipt.get("obfuscatedExternalProfileId") != ref
            or item.get("productId") != row.sku or offer.get("quantity", 1) != 1
            or state not in ("PURCHASED", "PENDING", "CANCELLED")):
        raise HTTPException(403, "Google Play purchase details did not match.")
    test = "testPurchaseContext" in receipt
    order_id = receipt.get("orderId")
    consumed = offer.get("consumptionState") == CONSUMED
    actual = net = None
    mismatch = test != (row.mode == "test")
    if state == "PURCHASED":
        mismatch |= receipt.get("regionCode") != "IN" or bool(offer.get("offerId"))
        if not order_id:
            raise HTTPException(503, "Awaiting Google Play order confirmation.")
        if not test and not mismatch:
            order = api.order(order_id)
            if order.get("purchaseToken") != token or order.get("orderId") != order_id:
                raise HTTPException(403, "Order verification failed.")
            if order.get("state") in ("REFUNDED", "CANCELED"):
                state = "CANCELLED"
            elif order.get("state") != "PROCESSED":
                raise HTTPException(503, "Order is still processing.")
            actual = paise(order.get("total"))
            net = paise(order.get("developerRevenueInBuyerCurrency"))
            mismatch |= actual != row.paise
    row = _lock(db, ref)
    if row.user_id != uid or (row.digest and row.digest != digest):
        raise HTTPException(409, "Purchase has already been matched.")
    if row.refunded_at or row.consumed_at:
        db.rollback()
        return row
    if row.granted_at and state != "PURCHASED":
        if state == "CANCELLED":
            reverse(db, ref)
        else:
            db.rollback()
        return row
    row.digest = digest
    row.checked_at = _utcnow()
    if order_id:
        row.order_id = order_id
    row.actual_paise, row.net_paise = actual, net
    if state == "CANCELLED":
        db.flush()
        reverse(db, ref)
        return row
    if mismatch or (consumed and not row.granted_at):
        row.status = "review"
    elif state == "PENDING":
        row.status = "pending"
    elif not row.granted_at:
        wallet = billing.locked(db, uid)
        billing.adjust(db, wallet, row.credits + row.bonus, "test" if test else "purchased",
                       "purchase", "play:" + digest, "Google Play pack")
        row.status = "consuming"
        row.granted_at = _utcnow()
    row.ciphertext = cipher().encrypt(token.encode()).decode()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Duplicate payment reference.") from None
    if row.status == "consuming":
        _consume(db, ref, api, token, consumed)
    return row


def reconcile(db, api=None, limit=100):
    """Safe to run repeatedly. Voids are deduplicated by original payment token."""
    api = api or Play()
    result = dict(checked=0, reversed=0, failed=0)
    for event in api.voids():
        if not event.get("purchaseToken"):
            continue
        row = db.query(PlayOrder).filter_by(digest=fingerprint(event["purchaseToken"])).first()
        if row and not row.refunded_at and (not event.get("orderId") or event["orderId"] == row.order_id):
            reverse(db, row.id)
            result["reversed"] += 1
    rows = db.query(PlayOrder).filter(PlayOrder.status.in_(("consuming", "pending")),
                                      PlayOrder.user_id.isnot(None)).order_by(PlayOrder.checked_at).limit(limit)
    for ref, uid, encrypted in rows.with_entities(PlayOrder.id, PlayOrder.user_id, PlayOrder.ciphertext).all():
        try:
            token = cipher().decrypt(encrypted.encode()).decode()
            verify(db, ref, token, uid, api)
            result["checked"] += 1
        except (HTTPException, InvalidToken):
            db.rollback()
            db.query(PlayOrder).filter_by(id=ref).update({"checked_at": _utcnow()})
            db.commit()
            result["failed"] += 1
    db.query(PlayOrder).filter(PlayOrder.status == "started", PlayOrder.created_at < _utcnow() -
                               timedelta(hours=24)).update({"status": "abandoned"})
    db.commit()
    return result
