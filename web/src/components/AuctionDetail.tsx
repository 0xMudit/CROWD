import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError, type Auction, type BidHistoryItem } from '../lib/api';

function money(paise: number | null | undefined): string {
  if (paise == null) return 'No bids yet';
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(paise / 100);
}

function time(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Time unavailable' : new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short' }).format(date);
}

function amountToPaise(value: string): number | null {
  const normalized = value.trim();
  if (!/^(?:0|[1-9]\d{0,7})(?:\.\d{1,2})?$/.test(normalized)) return null;
  const [rupees, fraction = ''] = normalized.split('.');
  const paise = Number(rupees) * 100 + Number(fraction.padEnd(2, '0'));
  return Number.isSafeInteger(paise) && paise > 0 && paise <= 2_000_000_000 ? paise : null;
}

export default function AuctionDetail({ id, isAuthenticated, isWatching, watchBusy, onToggleWatch, onSignIn, onClose }: { id: string; isAuthenticated: boolean; isWatching: boolean; watchBusy: boolean; onToggleWatch: () => void; onSignIn: () => void; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [auction, setAuction] = useState<Auction | null>(null);
  const [bids, setBids] = useState<BidHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [amount, setAmount] = useState('');
  const [bidError, setBidError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [pendingBid, setPendingBid] = useState<{ amountPaise: number; key: string } | null>(null);

  useEffect(() => { dialog.current?.showModal(); }, []);
  useEffect(() => {
    let current = true;
    setLoading(true); setError('');
    Promise.all([api.auction(id), api.bidHistory(id)])
      .then(([detail, history]) => { if (current) { setAuction(detail); setBids(history.items); } })
      .catch((reason: unknown) => { if (current) setError(reason instanceof ApiError ? reason.message : 'Auction details could not be loaded. Please try again.'); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [id, refresh]);

  async function sendBid(amountPaise: number, key: string) {
    setBusy(true); setBidError(''); setNotice('');
    try {
      const result = await api.placeBid(id, amountPaise, key);
      setPendingBid(null);
      setNotice(result.replayed ? 'Your earlier bid was already recorded. We did not create another bid.' : 'Your bid is in. Good luck!');
      setRefresh((value) => value + 1);
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 0) {
        setPendingBid({ amountPaise, key });
        setBidError('We lost the connection before confirmation. Retry safely with the same bid.');
      } else {
        setPendingBid(null);
        setBidError(reason instanceof ApiError ? reason.message : 'Your bid could not be submitted. Please try again.');
        if (reason instanceof ApiError && reason.status === 409) setRefresh((value) => value + 1);
      }
    } finally { setBusy(false); }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBidError(''); setNotice('');
    if (!isAuthenticated) { onSignIn(); return; }
    const amountPaise = amountToPaise(amount);
    if (amountPaise === null) { setBidError('Enter a valid amount in rupees, with up to two decimal places.'); return; }
    if (auction?.next_minimum_paise != null && amountPaise < auction.next_minimum_paise) {
      setBidError(`The current minimum is ${money(auction.next_minimum_paise)}. The server will confirm the minimum when you bid.`); return;
    }
    setPendingBid(null);
    void sendBid(amountPaise, crypto.randomUUID());
  }

  const reserveText = auction?.reserve_status === 'met' ? 'Reserve met' : auction?.reserve_status === 'not_met' ? 'Reserve not met' : auction?.reserve_status === 'no_reserve' ? 'No reserve' : '';
  return (
    <dialog ref={dialog} className="auction-detail-dialog" aria-labelledby="auction-detail-title" onCancel={(event) => { event.preventDefault(); onClose(); }} onClose={onClose}>
      <button className="auction-detail-close icon-button" aria-label="Close auction details" onClick={() => dialog.current?.close()}>×</button>
      {loading && <div className="auction-detail-message" role="status">Loading auction details…</div>}
      {!loading && error && <div className="auction-detail-message" role="alert"><h2>Could not open this auction.</h2><p>{error}</p><button className="button button-dark" onClick={() => setRefresh((value) => value + 1)}>Try again</button></div>}
      {!loading && !error && auction && <div className="auction-detail-layout">
        <div className="auction-detail-gallery">
          <div className="auction-detail-main-image">{auction.image_urls[0] ? <img src={auction.image_urls[0]} alt={auction.title} /> : <span aria-hidden="true">C<em>✳</em></span>}</div>
          {auction.image_urls.length > 1 && <div className="auction-detail-thumbs">{auction.image_urls.slice(1, 6).map((image, index) => <img key={`${image}-${index}`} src={image} alt={`${auction.title}, image ${index + 2}`} loading="lazy" />)}</div>}
          <p className="auction-detail-description">{auction.description}</p>
          <section className="bid-history" aria-labelledby="bid-history-title"><h3 id="bid-history-title">Bid history <span>{bids.length}</span></h3>{bids.length ? <ol>{bids.map((bid, index) => <li key={`${bid.created_at}-${index}`}><span><strong>{money(bid.amount_paise)}</strong><small>{bid.bidder}</small></span><time dateTime={bid.created_at}>{time(bid.created_at)}</time></li>)}</ol> : <p>No bids yet. You could be the first.</p>}</section>
        </div>
        <div className="auction-detail-info">
          <p className="eyebrow">{auction.category.replaceAll('_', ' ')} · {auction.condition.replaceAll('_', ' ')}</p>
          <h2 id="auction-detail-title">{auction.title}</h2>
          <p className="auction-detail-seller">Listed by <strong>{auction.seller_display_name || 'CROWD member'}</strong> in {auction.city || 'India'}</p>
          <button className="detail-watch-button" aria-pressed={isWatching} disabled={watchBusy} onClick={onToggleWatch}>{watchBusy ? 'Updating saved items…' : isWatching ? '♥ Saved to your watchlist' : '♡ Save this auction'}</button>
          <div className="auction-detail-price"><span>{auction.bid_count ? 'CURRENT BID' : 'STARTING PRICE'}</span><strong>{money(auction.current_bid_paise ?? auction.starting_price_paise)}</strong><span>{auction.bid_count} {auction.bid_count === 1 ? 'bid' : 'bids'}</span></div>
          <p className={`reserve-status reserve-${auction.reserve_status ?? 'unknown'}`} aria-label="Reserve status">{reserveText}</p>
          <div className="auction-detail-end"><span>AUCTION ENDS</span><strong>{time(auction.end_at)}</strong><small>The auction server decides when bidding closes.</small></div>
          <form className="bid-form" onSubmit={submit}>
            <label htmlFor="bid-amount">Your bid (₹)</label>
            <div className="bid-input-row"><span>₹</span><input id="bid-amount" inputMode="decimal" autoComplete="off" maxLength={11} placeholder={auction.next_minimum_paise == null ? 'Bidding unavailable' : (auction.next_minimum_paise / 100).toFixed(2)} value={amount} disabled={!auction.next_minimum_paise || busy || auction.status !== 'active'} onChange={(event) => { setAmount(event.target.value); setPendingBid(null); setBidError(''); setNotice(''); }} /></div>
            <p className="bid-minimum">Server minimum: <strong>{money(auction.next_minimum_paise)}</strong></p>
            {bidError && <p role="alert" className="form-message form-error">{bidError}</p>}
            {notice && <p role="status" className="form-message form-success">{notice}</p>}
            {pendingBid ? <button className="button button-dark button-wide" type="button" disabled={busy} onClick={() => void sendBid(pendingBid.amountPaise, pendingBid.key)}>{busy ? 'Retrying safely…' : 'Retry same bid safely'}</button> : <button className="button button-dark button-wide" type="submit" disabled={busy || auction.status !== 'active' || auction.next_minimum_paise == null}>{busy ? 'Placing bid…' : isAuthenticated ? 'Place bid' : 'Sign in to bid'} <span aria-hidden="true">↗</span></button>}
            <p className="bid-safety-note">A network retry reuses your request key, so the same bid cannot be recorded twice. Every new bid gets a fresh key.</p>
          </form>
        </div>
      </div>}
    </dialog>
  );
}
