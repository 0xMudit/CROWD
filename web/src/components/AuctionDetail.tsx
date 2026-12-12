import { Discovery } from './Discovery';
import { publicPractice } from '../lib/api';
import { discovery } from '../../../mobile/shared/discovery';
import { Dialog } from './ui/dialog';
import { NativeSelect } from './ui/native-select';
import { Label } from './ui/label';
import { Button } from './ui/button';
import { Input } from './ui/input';
import CategoryArt from './CategoryArt';
import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError, type Auction, type BidHistoryItem, type SellerProfile } from '../lib/api';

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

export default function AuctionDetail({ open, id, isAuthenticated, isWatching, watchBusy, onToggleWatch, onSignIn, onClose }: { open?:(id:string)=>void; id: string; isAuthenticated: boolean; isWatching: boolean; watchBusy: boolean; onToggleWatch: () => void; onSignIn: () => void; onClose: () => void }) {
  useEffect(()=>{
    if(isAuthenticated && !publicPractice) void api.viewed(id).catch(()=>{});
  },[id,isAuthenticated]);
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
  const [sellerProfile, setSellerProfile] = useState<SellerProfile | null>(null);
  const [selectedPhoto, selectPhoto] = useState(0);
  const [profileOpen, setProfileOpen] = useState(false);
  const [profileBusy, setProfileBusy] = useState(false);
  const [profileError, setProfileError] = useState('');
  const [reportingReviewId, setReportingReviewId] = useState<string | null>(null);
  const [reportReason, setReportReason] = useState('other');
  const [reportNotice, setReportNotice] = useState('');

  useEffect(() => {
    let current = true;
    setLoading(true); setError('');
    let timer: number;
    function poll() {
      Promise.all([api.auction(id), api.bidHistory(id)])
      .then(([detail, history]) => { if (current) { setAuction(detail); discovery.learn(detail,"view"); setBids(history.items);
        if (detail.status === 'active') timer = window.setTimeout(poll, 5000); } })
      .catch((reason: unknown) => { if (current) setError(reason instanceof ApiError ? reason.message : 'Auction details could not be loaded. Please try again.'); })
      .finally(() => { if (current) setLoading(false); });
    }
    poll();
    return () => { current = false; window.clearTimeout(timer); };
  }, [id, refresh]);

  async function sendBid(amountPaise: number, key: string) {
    setBusy(true); setBidError(''); setNotice('');
    try {
      const result = await api.placeBid(id, amountPaise, key);
      if (auction) discovery.learn(auction,"bid");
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

  async function showSellerProfile() {
    setProfileOpen((open) => !open);
    if (sellerProfile || profileBusy || !auction) return;
    setProfileBusy(true); setProfileError('');
    try { setSellerProfile(await api.sellerProfile(auction.seller_id)); }
    catch (reason) { setProfileError(reason instanceof ApiError ? reason.message : 'Seller profile could not be loaded.'); }
    finally { setProfileBusy(false); }
  }

  async function submitReviewReport(reviewId: string) {
    if (!isAuthenticated) { onSignIn(); return; }
    setProfileError(''); setReportNotice('');
    try {
      const result = await api.reportSellerReview(reviewId, reportReason, '');
      setReportNotice(result.review_hidden_for_moderation ? 'This review is hidden while moderators review the reports.' : 'Review sent to moderators.');
      setReportingReviewId(null);
    } catch (reason) { setProfileError(reason instanceof ApiError ? reason.message : 'The report could not be sent.'); }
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
    <Dialog className="auction-detail-dialog" title="Auction details" onClose={onClose}>
      <Button variant="ghost" className="auction-detail-close icon-button" aria-label="Close auction details" onClick={onClose}>×</Button>
      {loading && <div className="auction-detail-message" role="status">Loading auction details…</div>}
      {!loading && error && <div className="auction-detail-message" role="alert"><h2>Could not open this auction.</h2><p>{error}</p><Button className="button button-dark" onClick={() => setRefresh((value) => value + 1)}>Try again</Button></div>}
      {!loading && !error && auction && <div className="auction-detail-layout">
        <div className="auction-detail-gallery">
          <div className="auction-detail-main-image">{auction.image_urls[0] ? <img src={auction.image_urls[selectedPhoto] ?? auction.image_urls[0]} alt={auction.title} /> : <CategoryArt name={auction.category} />}</div>
          {auction.image_urls.length > 1 && <div className="auction-detail-thumbs">{auction.image_urls.map((image,index) =>
            <Button type="button" key={image} variant="ghost" aria-label={`View photo ${index+1}`} aria-pressed={selectedPhoto===index}
              onClick={()=>selectPhoto(index)}><img src={image} alt="" loading="lazy"/></Button>)}</div>}
          <p className="auction-detail-description">{auction.description}</p>
          {open && <Discovery source={id} open={open}/>}
          <section className="bid-history" aria-labelledby="bid-history-title"><h3 id="bid-history-title">Bid history <span>{bids.length}</span></h3>{bids.length ? <ol>{bids.map((bid, index) => <li key={`${bid.created_at}-${index}`}><span><strong>{money(bid.amount_paise)}</strong><small>{bid.bidder}</small></span><time dateTime={bid.created_at}>{time(bid.created_at)}</time></li>)}</ol> : <p>No bids yet. You could be the first.</p>}</section>
        </div>
        <div className="auction-detail-info">
          <p className="eyebrow">{auction.category.replaceAll('_', ' ')} · {auction.condition.replaceAll('_', ' ')}</p>
          <h2 id="auction-detail-title">{auction.title}</h2>
          <p className="auction-detail-seller">Listed by <strong>{auction.seller_display_name || 'CROWD member'}</strong> in {auction.city || 'India'} <Button variant="ghost" type="button" onClick={() => void showSellerProfile()} aria-expanded={profileOpen}>Seller profile</Button></p>
          {profileOpen && <section className="seller-public-profile" aria-label="Seller profile">
            {profileBusy && <p role="status">Loading seller profile…</p>}
            {profileError && <p role="alert">{profileError}</p>}
            {reportNotice && <p role="status">{reportNotice}</p>}
            {sellerProfile && <><div className="seller-public-heading"><strong>{sellerProfile.display_name}</strong><span>{sellerProfile.is_seller_verified ? 'Verified seller' : 'Seller'} · {sellerProfile.city || 'India'}</span></div><p>{sellerProfile.completed_sales_count} completed {sellerProfile.completed_sales_count === 1 ? 'sale' : 'sales'} · {sellerProfile.average_rating == null ? 'No ratings yet' : `${sellerProfile.average_rating.toFixed(1)} / 5`} ({sellerProfile.rating_count} {sellerProfile.rating_count === 1 ? 'rating' : 'ratings'})</p>{sellerProfile.reviews.length ? <ul>{sellerProfile.reviews.map((review) => <li key={review.id}><span aria-label={`${review.rating} out of 5 stars`}>{'★'.repeat(review.rating)}{'☆'.repeat(5 - review.rating)}</span><strong>{review.auction_title}</strong><small>{review.review_text || 'Rating only'} · {review.reviewer_label}</small>{isAuthenticated && <div className="seller-review-report">{reportingReviewId === review.id ? <><Label htmlFor={`review-report-${review.id}`}>Report reason<NativeSelect id={`review-report-${review.id}`} value={reportReason} onChange={(event) => setReportReason(event.target.value)}><option value="fraud">Fraud</option><option value="abuse">Abuse</option><option value="privacy">Private information</option><option value="irrelevant">Not relevant</option><option value="other">Other</option></NativeSelect></Label><Button variant="ghost" type="button" onClick={() => void submitReviewReport(review.id)}>Send report</Button></> : <Button variant="ghost" type="button" onClick={() => setReportingReviewId(review.id)}>Report review</Button>}</div>}</li>)}</ul> : <p>No approved reviews yet.</p>}</>}
          </section>}
          <Button variant="ghost" className="detail-watch-button" aria-pressed={isWatching} disabled={watchBusy} onClick={onToggleWatch}>{watchBusy ? 'Updating saved items…' : isWatching ? '♥ Saved to your watchlist' : '♡ Save this auction'}</Button>
          <div className="auction-detail-price"><span>{auction.bid_count ? 'CURRENT BID' : 'STARTING PRICE'}</span><strong>{money(auction.current_bid_paise ?? auction.starting_price_paise)}</strong><span>{auction.bid_count} {auction.bid_count === 1 ? 'bid' : 'bids'}</span></div>
          <p className={`reserve-status reserve-${auction.reserve_status ?? 'unknown'}`}>{reserveText}</p>
          <div className="auction-detail-end"><span>AUCTION ENDS</span><strong>{time(auction.end_at)}</strong><small>The auction server decides when bidding closes.</small></div>
          <form className="bid-form" onSubmit={submit}>
            <Label htmlFor="bid-amount">Your bid (₹)</Label>
            <div className="bid-input-row"><span>₹</span><Input id="bid-amount" inputMode="decimal" autoComplete="off" maxLength={11} placeholder={auction.next_minimum_paise == null ? 'Bidding unavailable' : (auction.next_minimum_paise / 100).toFixed(2)} value={amount} disabled={!auction.next_minimum_paise || busy || auction.status !== 'active'} onChange={(event) => { setAmount(event.target.value); setPendingBid(null); setBidError(''); setNotice(''); }} /></div>
            <p className="bid-minimum">Server minimum: <strong>{money(auction.next_minimum_paise)}</strong></p>
            {bidError && <p role="alert" className="form-message form-error">{bidError}</p>}
            {notice && <p role="status" className="form-message form-success">{notice}</p>}
            {pendingBid ? <Button className="button button-dark button-wide" type="button" disabled={busy} onClick={() => void sendBid(pendingBid.amountPaise, pendingBid.key)}>{busy ? 'Retrying safely…' : 'Retry same bid safely'}</Button> : <Button className="button button-dark button-wide" type="submit" disabled={busy || auction.status !== 'active' || auction.next_minimum_paise == null}>{busy ? 'Placing bid…' : isAuthenticated ? 'Place bid' : 'Sign in to bid'} <span aria-hidden="true">↗</span></Button>}
            <p className="bid-safety-note">A network retry reuses your request key, so the same bid cannot be recorded twice. Every new bid gets a fresh key.</p>
          </form>
        </div>
      </div>}
    </Dialog>
  );
}
