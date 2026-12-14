import { SellerInsights } from './Intelligence';
import { Dialog } from './ui/dialog';
import { Label } from './ui/label';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError, type Auction, type Order } from '../lib/api';

function money(paise: number | null | undefined): string {
  if (paise == null) return 'No bids yet';
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(paise / 100);
}

function statusText(auction: Auction, order?: Order): string {
  if (order && !['cancelled', 'refunded'].includes(order.status)) return order.status === 'awaiting_payment' ? 'Sold · payment pending' : 'Sold';
  return ({ draft: 'Draft', active: 'Live', ended: 'Ended', cancelled: 'Cancelled' } as Record<string, string>)[auction.status] ?? 'Unavailable';
}

function orderStatus(status: Order['status']): string {
  return ({ awaiting_payment: 'Payment pending', paid: 'Paid · dispatch needed', shipped: 'Shipped', delivered: 'Delivered', cancelled: 'Cancelled', refunded: 'Refunded' })[status];
}

export default function SellerDashboard({ sellerId, onClose, onEditDraft, onCreateListing, variant = 'dialog' }: { sellerId: string; onClose: () => void; onEditDraft: (auction: Auction) => void; onCreateListing: () => void; variant?: 'dialog' | 'page' }) {
  const [tab, setTab] = useState<'listings' | 'orders'>('listings');
  const [auctions, setAuctions] = useState<Auction[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [tracking, setTracking] = useState<Record<string, string>>({});
  const [carriers, setCarriers] = useState<Record<string, string>>({});
  const [busyOrder, setBusyOrder] = useState<string | null>(null);
  const [busyAuction, setBusyAuction] = useState<string | null>(null);
  const [notice, setNotice] = useState('');

  useEffect(() => {
    let current = true;
    setLoading(true); setError('');
    Promise.all([api.mySellerAuctions(), api.myOrders()])
      .then(([listingResult, orderResult]) => {
        if (current) {
          setAuctions(listingResult.items);
          setOrders(orderResult.items.filter((order) => order.seller_id === sellerId));
        }
      })
      .catch((reason: unknown) => { if (current) setError(reason instanceof ApiError ? reason.message : 'Seller information could not be loaded. Try again.'); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [sellerId, refresh]);

  async function cancel(auction: Auction) {
    if (auction.bid_count !== 0 || auction.status !== 'active' || !window.confirm('Cancel this auction? This cannot be undone.')) return;
    setBusyAuction(auction.id); setError(''); setNotice('');
    try {
      await api.cancelAuction(auction.id);
      setAuctions((items) => items.map((item) => item.id === auction.id ? { ...item, status: 'cancelled' } : item));
      setNotice('Auction cancelled.');
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'This auction could not be cancelled. Refresh and try again.');
      setRefresh((value) => value + 1);
    } finally { setBusyAuction(null); }
  }

  async function ship(event: FormEvent<HTMLFormElement>, order: Order) {
    event.preventDefault();
    const code = tracking[order.id]?.trim() ?? '';
    if (code.length < 4 || code.length > 80) { setError('Tracking code must be 4–80 characters.'); return; }
    setBusyOrder(order.id); setError(''); setNotice('');
    try {
      const updated = await api.updateShipment(order.id, carriers[order.id]?.trim() || 'manual', code);
      setOrders((items) => items.map((item) => item.id === updated.id ? updated : item));
      setTracking((values) => ({ ...values, [order.id]: '' }));
      setNotice('Carrier and tracking details saved.');
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Shipment could not be updated. Try again.');
    } finally { setBusyOrder(null); }
  }

  const orderByAuction = new Map(orders.filter((order) => !['cancelled', 'refunded'].includes(order.status)).map((order) => [order.auction_id, order]));
    const content = (<>
      {variant === 'dialog' && <Button variant="ghost" className="seller-dashboard-close icon-button" aria-label="Close seller dashboard" onClick={onClose}>?</Button>}
      <p className="eyebrow">YOUR SELLER STUDIO</p><h2 id="seller-dashboard-title">Your corner of CROWD.</h2>
      <SellerInsights/>
      <div className="seller-dashboard-toolbar"><div className="seller-dashboard-tabs" role="tablist" aria-label="Seller dashboard"><Button variant="ghost" role="tab" aria-selected={tab === 'listings'} onClick={() => setTab('listings')}>Listings ({auctions.length})</Button><Button variant="ghost" role="tab" aria-selected={tab === 'orders'} onClick={() => setTab('orders')}>Orders ({orders.length})</Button></div><Button variant="ghost" className="seller-new-listing" onClick={onCreateListing}>＋ New listing</Button></div>
      {error && <p className="form-message form-error" role="alert">{error} <Button variant="ghost" className="activity-retry" onClick={() => setRefresh((value) => value + 1)}>Refresh</Button></p>}{notice && <p className="form-message form-success" role="status">{notice}</p>}
      {loading ? <div className="seller-dashboard-empty" role="status">Loading your listings and orders…</div> : tab === 'listings' ? auctions.length ? <ul className="seller-dashboard-list">{auctions.map((auction) => {
        const order = orderByAuction.get(auction.id);
        return <li key={auction.id}><div className="seller-listing-thumb">{auction.image_urls[0] ? <img src={auction.image_urls[0]} alt="" /> : <span aria-hidden="true">C✳</span>}</div><div className="seller-listing-main"><span className={`activity-status status-${order ? 'sold' : auction.status}`}>{statusText(auction, order)}</span><h3>{auction.title}</h3><p>{money(auction.current_bid_paise ?? auction.starting_price_paise)} · {auction.bid_count} {auction.bid_count === 1 ? 'bid' : 'bids'} · Ends {new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(auction.end_at))}</p></div><div className="seller-listing-actions">{auction.status === 'draft' && <Button variant="ghost" onClick={() => onEditDraft(auction)}>Edit draft</Button>}{auction.status === 'active' && (auction.bid_count === 0 ? <Button variant="ghost" disabled={busyAuction === auction.id} onClick={() => void cancel(auction)}>{busyAuction === auction.id ? 'Cancelling…' : 'Cancel auction'}</Button> : <small>Bids received · cancellation unavailable</small>)}</div></li>;
      })}</ul> : <div className="seller-dashboard-empty"><span aria-hidden="true">✳</span><p>Your drafts, live auctions, and completed sales will appear here.</p><Button className="button button-dark" onClick={onCreateListing}>Create your first listing</Button></div> : orders.length ? <ul className="seller-dashboard-list seller-order-list">{orders.map((order) => <li key={order.id}><div className="seller-order-initial" aria-hidden="true">{order.shipping.full_name?.slice(0, 1).toUpperCase() ?? 'C'}</div><div className="seller-listing-main"><span className={`activity-status status-${order.status}`}>{orderStatus(order.status)}</span><h3>{order.shipping.full_name || 'Buyer'} · {money(order.total_paise)}</h3><p>{order.shipping.city || 'Address not provided'}{order.shipping.pincode ? `, ${order.shipping.pincode}` : ''}{order.shipping.phone_e164 ? ` · ${order.shipping.phone_e164}` : ''}</p>{order.shipment && <p>{order.shipment.carrier} · {order.shipment.tracking_reference} · {order.shipment.status.replaceAll('_', ' ')}</p>}</div>{['paid', 'shipped'].includes(order.status) ? <form className="seller-shipping-form" onSubmit={(event) => void ship(event, order)}><Label className="sr-only" htmlFor={`carrier-${order.id}`}>Carrier for {order.id}</Label><Input id={`carrier-${order.id}`} value={carriers[order.id] ?? order.shipment?.carrier ?? ''} onChange={(event) => setCarriers((values) => ({ ...values, [order.id]: event.target.value }))} placeholder="Carrier" required minLength={2} maxLength={40} /><Label className="sr-only" htmlFor={`tracking-${order.id}`}>Tracking code for {order.id}</Label><Input id={`tracking-${order.id}`} minLength={4} maxLength={100} value={tracking[order.id] ?? order.shipment?.tracking_reference ?? ''} onChange={(event) => setTracking((values) => ({ ...values, [order.id]: event.target.value }))} placeholder="Tracking code" required /><Button variant="ghost" disabled={busyOrder === order.id}>{busyOrder === order.id ? 'Saving…' : order.status === 'paid' ? 'Mark shipped' : 'Update shipment'}</Button></form> : order.status === 'awaiting_payment' ? <small className="seller-order-waiting">Wait for confirmed payment</small> : null}</li>)}</ul> : <div className="seller-dashboard-empty"><span aria-hidden="true">↗</span><p>Paid orders that need your attention will appear here.</p></div>}
  </>);
  if (variant === 'page') {
    return <section className="account-page seller-account-page"><div className="account-page-header"><Button variant="ghost" className="account-back" onClick={onClose}>? Back to market</Button></div><div className="account-page-card seller-dashboard-page-card">{content}</div></section>;
  }
  return (
    <Dialog className="seller-dashboard-dialog" title="Seller studio" onClose={onClose}>
      {content}
    </Dialog>
  );
}