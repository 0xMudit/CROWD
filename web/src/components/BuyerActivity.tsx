import { useEffect, useRef, useState } from 'react';
import { api, ApiError, type Auction, type UserBid } from '../lib/api';

function money(paise: number | null | undefined): string {
  if (paise == null) return 'No bids yet';
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(paise / 100);
}

function statusLabel(status: string): string {
  return ({ active: 'Live', ended: 'Ended', cancelled: 'Cancelled', draft: 'Unavailable' } as Record<string, string>)[status] ?? 'Unavailable';
}

export default function BuyerActivity({ isAuthenticated, onSignIn, onClose, onOpenAuction }: { isAuthenticated: boolean; onSignIn: () => void; onClose: () => void; onOpenAuction: (id: string) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [tab, setTab] = useState<'watchlist' | 'bids'>('watchlist');
  const [watchlist, setWatchlist] = useState<Auction[]>([]);
  const [bids, setBids] = useState<UserBid[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [removing, setRemoving] = useState<string | null>(null);

  useEffect(() => { dialog.current?.showModal(); }, []);
  useEffect(() => {
    if (!isAuthenticated) { setLoading(false); return; }
    let current = true;
    setLoading(true); setError('');
    Promise.all([api.myWatchlist(), api.myBids()])
      .then(([saved, activity]) => { if (current) { setWatchlist(saved.items); setBids(activity.items); } })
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

  return (
    <dialog ref={dialog} className="buyer-activity-dialog" aria-labelledby="buyer-activity-title" onCancel={(event) => { event.preventDefault(); onClose(); }} onClose={onClose}>
      <button className="buyer-activity-close icon-button" aria-label="Close your activity" onClick={() => dialog.current?.close()}>×</button>
      <p className="eyebrow">YOUR CROWD, YOUR FINDS</p><h2 id="buyer-activity-title">Your activity.</h2>
      {!isAuthenticated ? <div className="activity-empty"><p>Sign in to see your saved auctions and bids.</p><button className="button button-dark" onClick={onSignIn}>Sign in</button></div> : <>
        <div className="activity-tabs" role="tablist" aria-label="Your activity"><button role="tab" aria-selected={tab === 'watchlist'} onClick={() => setTab('watchlist')}>Saved ({watchlist.length})</button><button role="tab" aria-selected={tab === 'bids'} onClick={() => setTab('bids')}>Your bids ({bids.length})</button></div>
        {error && <p className="form-message form-error" role="alert">{error} <button className="activity-retry" onClick={() => setRefresh((value) => value + 1)}>Retry</button></p>}
        {loading ? <div className="activity-empty" role="status">Loading your activity…</div> : tab === 'watchlist' ? watchlist.length ? <ul className="activity-list">{watchlist.map((auction) => <li key={auction.id}><div><span className={`activity-status status-${auction.status}`}>{statusLabel(auction.status)}</span><h3>{auction.title}</h3><p>{auction.city || 'India'} · {money(auction.current_bid_paise ?? auction.starting_price_paise)}</p></div><div className="activity-actions"><button onClick={() => onOpenAuction(auction.id)}>View auction</button><button disabled={removing === auction.id} onClick={() => void remove(auction.id)}>{removing === auction.id ? 'Removing…' : 'Remove saved'}</button></div></li>)}</ul> : <div className="activity-empty"><span aria-hidden="true">♡</span><p>Your saved auctions will find a home here.</p></div> : bids.length ? <ul className="activity-list">{bids.map((bid) => <li key={bid.bid_id}><div><span className={`activity-status status-${bid.auction_status ?? 'ended'}`}>{statusLabel(bid.auction_status ?? 'ended')}</span><h3>{bid.title}</h3><p>Your bid {money(bid.amount_paise)} <span>·</span> Current {money(bid.current_bid_paise)}</p></div><div className="activity-actions"><button onClick={() => onOpenAuction(bid.auction_id)}>View auction</button><time dateTime={bid.created_at}>{new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium' }).format(new Date(bid.created_at))}</time></div></li>)}</ul> : <div className="activity-empty"><span aria-hidden="true">✳</span><p>Your bids and auction updates will appear here.</p></div>}
      </>}
    </dialog>
  );
}
