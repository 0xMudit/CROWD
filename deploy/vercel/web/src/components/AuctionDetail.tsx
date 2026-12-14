import {Report, ChatLink} from './Messages'
import { Check, ChevronRight, Clock3, Heart, Link2, Share2 } from 'lucide-react';
import './auction-actions.css';
import { Discovery } from './Discovery';

import { discovery } from '../../../mobile/shared/discovery';
import {itemPath} from '../lib/item';
import './item-page.css'
import { Label } from './ui/label';
import { Button } from './ui/button';
import { Input } from './ui/input';
import CategoryArt from './CategoryArt';
import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError, publicPractice, type Auction, type BidHistoryItem } from '../lib/api';

function money(paise: number | null | undefined): string {
  if (paise == null) return 'No bids yet';
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(paise / 100);
}

function time(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Time unavailable' : new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short' }).format(date);
}

function AuctionClock({auction}: {auction: Auction}) {
  const [now, setNow] = useState(Date.now);
  const end = Date.parse(auction.end_at);
  useEffect(() => {
    if (auction.status !== 'active') return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [auction.status]);
  const seconds = Math.max(0, Math.ceil((end - now) / 1000));
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor(seconds / 3600) % 24;
  const minutes = Math.floor(seconds / 60) % 60;
  const countdown = days ? days+'d '+hours+'h' : hours ? hours+'h '+minutes+'m' : minutes+'m '+(seconds % 60)+'s';
  const label = auction.status === 'cancelled' ? 'Cancelled' : auction.status === 'ended' ? 'Ended'
    : seconds === 0 ? 'Checking result…' : countdown+' left';
  return <div className="lot-clock">
    <strong role="timer" className={seconds <= 300 ? 'ending' : ''}><Clock3 size={15}/>{label}</strong>
    <time dateTime={auction.end_at}>{time(auction.end_at)}</time>
  </div>;
}

function ShareControls({auction, isWatching, watchBusy, onToggleWatch}: {
  auction: Auction; isWatching: boolean; watchBusy: boolean; onToggleWatch?: () => void
}) {
  const [feedback, setFeedback] = useState('');
  const [manual, setManual] = useState(false);
  const url = new URL(itemPath(auction.id), window.location.origin);
  useEffect(() => {
    if (!feedback) return;
    const timer = window.setTimeout(() => setFeedback(''), 3000);
    return () => window.clearTimeout(timer);
  }, [feedback]);
  async function share(native: boolean) {
    setManual(false);
    setFeedback('');
    try {
      if (native) {
        await navigator.share({title: auction.title + ' · CROWD', url: url.href});
        setFeedback('Link shared');
      } else {
        await navigator.clipboard.writeText(url.href);
        setFeedback('Link copied');
      }
    } catch (error) {
      if (error instanceof Error && error.name === 'AbortError') return;
      setManual(true);
    }
  }
  return <>
    <div className="lot-actions">
      {onToggleWatch && <Button variant="ghost" type="button" aria-pressed={isWatching} disabled={watchBusy} onClick={onToggleWatch}>
        <Heart fill={isWatching?'currentColor':'none'}/>{isWatching?'Saved':'Save'}
      </Button>}
      <Button variant="ghost" type="button" onClick={() => void share(false)}>
        {feedback==='Link copied'?<Check/>:<Link2/>}Copy link
      </Button>
      {typeof navigator.share === 'function' && <Button variant="ghost" type="button" onClick={() => void share(true)}>
        <Share2/>Share
      </Button>}
    </div>
    {feedback && <p role="status" className="lot-feedback">{feedback}</p>}
    {manual && <div className="lot-manual"><p role="alert">Couldn’t share automatically. Select and copy this link.</p>
      <Input readOnly aria-label="Auction link" value={url.href} onFocus={e=>e.currentTarget.select()} onClick={e=>e.currentTarget.select()}/>
    </div>}
  </>;
}

function amountToPaise(value: string): number | null {
  const normalized = value.trim();
  if (!/^(?:0|[1-9]\d{0,7})(?:\.\d{1,2})?$/.test(normalized)) return null;
  const [rupees, fraction = ''] = normalized.split('.');
  const paise = Number(rupees) * 100 + Number(fraction.padEnd(2, '0'));
  return Number.isSafeInteger(paise) && paise > 0 && paise <= 2_000_000_000 ? paise : null;
}

export default function AuctionDetail({ viewer, readOnly=false, open, id, isAuthenticated, isWatching, watchBusy, onToggleWatch, onSignIn }: { viewer?:string;readOnly?:boolean; open?:(id:string)=>void; id: string; isAuthenticated: boolean; isWatching: boolean; watchBusy: boolean; onToggleWatch: () => void; onSignIn: () => void }) {
  useEffect(()=>{
    if(isAuthenticated && !readOnly) void api.viewed(id).catch(()=>{});
  },[id,isAuthenticated,readOnly]);
  const [auction, setAuction] = useState<Auction | null>(null);
  useEffect(()=>{document.title=auction?auction.title+' · CROWD':'Auction · CROWD'},[auction?.title])
  const [bids, setBids] = useState<BidHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [amount, setAmount] = useState('');
  const [bidError, setBidError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [pendingBid, setPendingBid] = useState<{ amountPaise: number; key: string } | null>(null);
  const [selectedPhoto, selectPhoto] = useState(0);
  useEffect(() => {
    let current = true;
    setLoading(!refresh); setError('');
    let timer: number;
    let learned=false;
    function poll() {
      Promise.all([api.auction(id), api.bidHistory(id)])
      .then(([detail, history]) => { if (current) { setAuction(detail); if(!learned){discovery.learn(detail,"view");learned=true;} setBids(history.items);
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
      setAmount('');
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
    <article className="item-page">
      <nav aria-label="Breadcrumb" className="item-crumbs">
        <a href="/">All auctions</a>
        {auction&&<><span aria-hidden="true">/</span><a href={'/?category='+encodeURIComponent(auction.category)}>{auction.category.replaceAll('_',' ')}</a>
        <span aria-hidden="true">/</span><span aria-current="page">{auction.title}</span></>}
      </nav>
      {loading && <div className="auction-detail-message" role="status">Loading auction details…</div>}
      {!loading && error && <div className="auction-detail-message" role="alert"><h2>Could not open this auction.</h2><p>{error}</p><Button className="button button-dark" onClick={() => setRefresh((value) => value + 1)}>Try again</Button></div>}
      {!loading && !error && auction && <div className="auction-detail-layout">
        <div className="auction-detail-gallery">
          <div className="auction-detail-main-image">{auction.image_urls[0] ? <img src={auction.image_urls[selectedPhoto] ?? auction.image_urls[0]} alt={auction.title} /> : <CategoryArt name={auction.category} />}</div>
          {auction.image_urls.length > 1 && <div className="auction-detail-thumbs">{auction.image_urls.map((image,index) =>
            <Button type="button" key={image} variant="ghost" aria-label={`View photo ${index+1}`} aria-pressed={selectedPhoto===index}
              onClick={()=>selectPhoto(index)}><img src={image} alt="" loading="lazy"/></Button>)}</div>}
        </div>
        <div className="lot-extras">
          <h2>About this item</h2>
          <p className="auction-detail-description">{auction.description}</p>
          {auction.chat_enabled&&viewer&&viewer!==auction.seller_id&&!readOnly&&<Report lot={id}/>}
          {open && <Discovery source={id} open={open}/>}
          <section className="bid-history" aria-labelledby="bid-history-title"><h3 id="bid-history-title">Bid history <span>{bids.length}</span></h3>{bids.length ? <ol>{bids.map((bid, index) => <li key={`${bid.created_at}-${index}`}><span><strong>{money(bid.amount_paise)}</strong><small>{bid.bidder}</small></span><time dateTime={bid.created_at}>{time(bid.created_at)}</time></li>)}</ol> : <p>No bids yet. You could be the first.</p>}</section>
        </div>
        <div className="auction-detail-info">
          <p className="eyebrow">{auction.category.replaceAll('_', ' ')} · {auction.condition.replaceAll('_', ' ')}</p>
          <h1 id="auction-detail-title">{auction.title}</h1>
          <a className="store-identity" href={'/seller/'+auction.seller_id}>
            <b>{(auction.seller_display_name||'S')[0]}</b><span><strong>{auction.seller_display_name||'CROWD seller'}</strong><small>{auction.city||'India'}</small></span>
            <span>Seller profile <ChevronRight size={15}/></span>
          </a>
          {auction.chat_enabled&&!readOnly&&auction.status==='active'&&<ChatLink id={id} studio={auction.studio_chat} owner={viewer===auction.seller_id}/>}
          <div className="auction-detail-price"><span>{auction.bid_count ? 'Current bid' : 'Starting price'}</span><strong>{money(auction.current_bid_paise ?? auction.starting_price_paise)}</strong><span>{auction.bid_count} {auction.bid_count === 1 ? 'bid' : 'bids'}</span></div>
          <AuctionClock auction={auction}/>
          {auction.reserve_status && auction.reserve_status !== 'no_reserve' && <p className="reserve-status">{reserveText}. The top bid must reach the seller’s minimum to win.</p>}
          {viewer===auction.seller_id ? <a className="manage-item" href="/account#sell">Manage my listings →</a> : readOnly ? <p>Read-only admin demo</p> : !pendingBid && (auction.status !== 'active' || auction.next_minimum_paise == null) ? <p role="status">Bidding is closed.</p> : <form className="bid-form" onSubmit={submit}>
            {isAuthenticated && <>
            <Label htmlFor="bid-amount">Your bid (₹)</Label>
            <div className="bid-input-row"><span>₹</span><Input id="bid-amount" aria-describedby="lot-min" inputMode="decimal" autoComplete="off" maxLength={11} placeholder={auction.next_minimum_paise == null ? 'Bidding unavailable' : (auction.next_minimum_paise / 100).toFixed(2)} value={amount} disabled={!auction.next_minimum_paise || busy || auction.status !== 'active'} onChange={(event) => { setAmount(event.target.value); setPendingBid(null); setBidError(''); setNotice(''); }} /></div>
            </>}
            <p id="lot-min" className="bid-minimum">Minimum bid <strong>{money(auction.next_minimum_paise)}</strong> {isAuthenticated&&auction.next_minimum_paise!=null&&auction.status==='active'&&<button type="button" disabled={busy} onClick={()=>{setAmount(String(Number(auction.next_minimum_paise)/100));setPendingBid(null);setBidError('');setNotice('')}}>Use minimum</button>}</p>
            {bidError && <p role="alert" className="form-message form-error">{bidError}</p>}
            {notice && <p role="status" className="form-message form-success">{notice}</p>}
            {pendingBid ? <Button className="button button-dark button-wide" type="button" disabled={busy} onClick={() => void sendBid(pendingBid.amountPaise, pendingBid.key)}>{busy ? 'Retrying safely…' : 'Retry same bid safely'}</Button> : <Button className="button button-dark button-wide" type="submit" disabled={busy || auction.status !== 'active' || auction.next_minimum_paise == null}>{busy ? 'Placing bid…' : isAuthenticated ? 'Place bid' : 'Sign in to bid'} <span aria-hidden="true">↗</span></Button>}
            <p className="bid-safety-note">Late bids can extend the timer.{publicPractice && ' Practice only. No payment or shipping.'}</p>
          </form>}
          <ShareControls auction={auction} isWatching={isWatching} watchBusy={watchBusy} onToggleWatch={readOnly?undefined:onToggleWatch}/>
        </div>
      </div>}
    </article>
  );
}
