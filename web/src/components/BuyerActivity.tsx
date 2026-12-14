import { Dialog } from './ui/dialog';
import { NativeSelect } from './ui/native-select';
import { Textarea } from './ui/textarea';
import { Label } from './ui/label';
import { Button } from './ui/button';
import { useEffect, useState } from 'react';
import { api, ApiError, type Auction, type Order, type UserBid } from '../lib/api';

function money(paise: number | null | undefined): string {
  if (paise == null) return 'No bids yet';
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(paise / 100);
}

function statusLabel(status: string): string {
  return ({ active: 'Live', ended: 'Ended', cancelled: 'Cancelled', draft: 'Unavailable' } as Record<string, string>)[status] ?? 'Unavailable';
}

export default function BuyerActivity({ isAuthenticated, onSignIn, onClose, onOpenAuction, onCheckout, variant = 'dialog' }: { isAuthenticated: boolean; onSignIn: () => void; onClose: () => void; onOpenAuction: (id: string) => void; onCheckout?: (orderId: string) => void; variant?: 'dialog' | 'page' }) {
  const [tab, setTab] = useState<'watchlist' | 'bids' | 'orders'>('watchlist');
  const [watchlist, setWatchlist] = useState<Auction[]>([]);
  const [bids, setBids] = useState<UserBid[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [removing, setRemoving] = useState<string | null>(null);
  const [reviewRating, setReviewRating] = useState<Record<string, number>>({});
  const [reviewText, setReviewText] = useState<Record<string, string>>({});
  const [reviewBusy, setReviewBusy] = useState<string | null>(null);
  const [reviewNotice, setReviewNotice] = useState('');

  useEffect(() => {
    if (!isAuthenticated) { setLoading(false); return; }
    let current = true;
    setLoading(true); setError('');
    Promise.all([api.myWatchlist(), api.myBids(), api.myOrders()])
      .then(([saved, activity, orderActivity]) => { if (current) { setWatchlist(saved.items); setBids(activity.items); setOrders(orderActivity.items); } })
      .catch((reason: unknown) => { if (current) setError(reason instanceof ApiError ? reason.message : 'Your activity could not be loaded. Please try again.'); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [isAuthenticated, refresh]);

  async function remove(auctionId: string) {
    setRemoving(auctionId); setError('');
    try {
      await api.removeFromWatchlist(auctionId);
      setWatchlist((items) => items.filter((item) => item.id !== auctionId));
      window.dispatchEvent(new CustomEvent('crowd:watchlist-changed', { detail: { auctionId, watching: false } }));
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'This item could not be removed. Please try again.');
    } finally { setRemoving(null); }
  }

  async function confirmDelivery(id: string) {
    setReviewBusy(id); setError(''); setReviewNotice('');
    try {
      await api.confirmDelivery(id);
      setRefresh(value => value + 1);
      setReviewNotice('Delivery confirmed. You can now rate your seller.');
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Could not confirm delivery.');
    } finally { setReviewBusy(null); }
  }

  async function submitReview(order: Order) {
    setReviewBusy(order.id); setError(''); setReviewNotice('');
    try {
      await api.submitSellerReview(order.id, reviewRating[order.id] ?? 5, reviewText[order.id] ?? '');
      setOrders((items) => items.map((item) => item.id === order.id ? { ...item, review_submitted: true } : item));
      setReviewNotice('Your rating is submitted for moderation.');
    } catch (reason) { setError(reason instanceof ApiError ? reason.message : 'Your rating could not be submitted.'); }
    finally { setReviewBusy(null); }
  }

    const content = (<>
      {variant === 'dialog' && <Button variant="ghost" className="buyer-activity-close icon-button" aria-label="Close your activity" onClick={onClose}>?</Button>}
      <p className="eyebrow">YOUR CROWD, YOUR FINDS</p><h2 id="buyer-activity-title">Your activity.</h2>
      {!isAuthenticated ? <div className="activity-empty"><p>Sign in to see your saved auctions and bids.</p><Button className="button button-dark" onClick={onSignIn}>Sign in</Button></div> : <>
        <div className="activity-tabs" role="tablist" aria-label="Your activity"><Button variant="ghost" role="tab" aria-selected={tab === 'watchlist'} onClick={() => setTab('watchlist')}>Saved ({watchlist.length})</Button><Button variant="ghost" role="tab" aria-selected={tab === 'bids'} onClick={() => setTab('bids')}>Your bids ({bids.length})</Button><Button variant="ghost" role="tab" aria-selected={tab === 'orders'} onClick={() => setTab('orders')}>Orders ({orders.length})</Button></div>
        {error && <p className="form-message form-error" role="alert">{error} <Button variant="ghost" className="activity-retry" onClick={() => setRefresh((value) => value + 1)}>Retry</Button></p>}
        {reviewNotice && <p role="status" className="form-message form-success">{reviewNotice}</p>}
        {loading ? <div className="activity-empty" role="status">Loading your activity…</div> : tab === 'watchlist' ? watchlist.length ? <ul className="activity-list">{watchlist.map((auction) => <li key={auction.id}><div><span className={`activity-status status-${auction.status}`}>{statusLabel(auction.status)}</span><h3>{auction.title}</h3><p>{auction.city || 'India'} · {money(auction.current_bid_paise ?? auction.starting_price_paise)}</p></div><div className="activity-actions"><Button variant="ghost" onClick={() => onOpenAuction(auction.id)}>View auction</Button><Button variant="ghost" disabled={removing === auction.id} onClick={() => void remove(auction.id)}>{removing === auction.id ? 'Removing…' : 'Remove saved'}</Button></div></li>)}</ul> : <div className="activity-empty"><span aria-hidden="true">♡</span><p>Your saved auctions will find a home here.</p></div> : tab === 'bids' ? bids.length ? <ul className="activity-list">{bids.map((bid) => <li key={bid.bid_id}><div><span className={`activity-status status-${bid.auction_status ?? 'ended'}`}>{statusLabel(bid.auction_status ?? 'ended')}</span><h3>{bid.title}</h3><p>Your bid {money(bid.amount_paise)} <span>·</span> Current {money(bid.current_bid_paise)}</p></div><div className="activity-actions"><Button variant="ghost" onClick={() => onOpenAuction(bid.auction_id)}>View auction</Button><time dateTime={bid.created_at}>{new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium' }).format(new Date(bid.created_at))}</time></div></li>)}</ul> : <div className="activity-empty"><span aria-hidden="true">✳</span><p>Your bids and auction updates will appear here.</p></div> : orders.length ? <ul className="activity-list">{orders.map((order) => <li key={order.id}><div><span className={`activity-status status-${order.status}`}>{order.status.replaceAll('_', ' ')}</span><h3>Order {order.id.slice(0, 8)}</h3><p>{money(order.total_paise)} · {order.is_buyer ? 'You bought this item' : 'You sold this item'}</p>{order.shipment && <p>Shipment: {order.shipment.status.replaceAll('_', ' ')} · {order.shipment.carrier} · {order.shipment.tracking_reference}</p>}{order.status === 'awaiting_payment' && order.is_buyer && onCheckout && <Button variant="ghost" className="checkout-review-button" onClick={() => onCheckout(order.id)}>Review address & total</Button>}{order.status === 'shipped' && order.is_buyer && <Button variant="ghost" className="checkout-review-button" disabled={reviewBusy !== null} onClick={() => void confirmDelivery(order.id)}>Confirm delivery</Button>}{order.status === 'delivered' && order.is_buyer && (order.review_submitted ? <small>Rating submitted for moderation.</small> : <form className="seller-review-form" onSubmit={(event) => { event.preventDefault(); void submitReview(order); }}><Label htmlFor={`rating-${order.id}`}>Seller rating<NativeSelect id={`rating-${order.id}`} value={reviewRating[order.id] ?? 5} onChange={(event) => setReviewRating((previous) => ({ ...previous, [order.id]: Number(event.target.value) }))}>{[5, 4, 3, 2, 1].map((rating) => <option key={rating} value={rating}>{rating} {rating === 1 ? 'star' : 'stars'}</option>)}</NativeSelect></Label><Label htmlFor={`review-${order.id}`}>Review (optional)<Textarea id={`review-${order.id}`} rows={2} maxLength={1000} value={reviewText[order.id] ?? ''} onChange={(event) => setReviewText((previous) => ({ ...previous, [order.id]: event.target.value }))} placeholder="Share a little about your experience." /></Label><Button variant="ghost" disabled={reviewBusy === order.id}>{reviewBusy === order.id ? 'Submitting…' : 'Submit rating'}</Button></form>)}</div></li>)}</ul> : <div className="activity-empty"><span aria-hidden="true">✳</span><p>Your orders and completed purchase ratings will appear here.</p></div>}
      </>}
  </>);
  if (variant === 'page') {
    return <section className="account-page buyer-account-page"><div className="account-page-header"><Button variant="ghost" className="account-back" onClick={onClose}>? Back to market</Button></div><div className="account-page-card buyer-activity-page-card">{content}</div></section>;
  }
  return (
    <Dialog className="buyer-activity-dialog" title="Your activity" onClose={onClose}>
      {content}
    </Dialog>
  );
}
