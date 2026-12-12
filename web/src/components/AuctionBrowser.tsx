import { SmartSearch, ReviewDesk } from './Intelligence';
import { Discovery } from './Discovery';
import { publicPractice } from '../lib/api';
import { discovery } from '../../../mobile/shared/discovery';
import { NativeSelect } from './ui/native-select';
import { Label } from './ui/label';
import { Skeleton } from './ui/skeleton';
import { Card } from './ui/card';
import { Badge } from './ui/badge';
import { Search, Clock3, ArrowUpRight, Sparkles } from 'lucide-react';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { useEffect, useState, useSyncExternalStore, type FormEvent } from 'react';
import { api, ApiError, type Auction } from '../lib/api';
import CategoryArt from './CategoryArt';
import AuctionDetail from './AuctionDetail';

const PAGE_SIZE = 12;
type Filters = { q: string; category: string; city: string; ending: string; page: number };

function readFilters(): Filters {
  const params = new URLSearchParams(window.location.search);
  const page = Number(params.get('page'));
  const ending = params.get('ending') ?? '';
  return {
    q: params.get('q') ?? '', category: params.get('category') ?? '', city: params.get('city') ?? '',
    ending: ['1h', '24h', '7d'].includes(ending) ? ending : '', page: Number.isSafeInteger(page) && page > 0 && page <= 1000000 ? page : 1,
  };
}

function writeFilters(filters: Filters) {
  const params = new URLSearchParams(window.location.search);
  for (const key of ['q', 'category', 'city', 'ending', 'page']) params.delete(key);
  if (filters.q.trim()) params.set('q', filters.q.trim());
  if (filters.category) params.set('category', filters.category);
  if (filters.city.trim()) params.set('city', filters.city.trim());
  if (filters.ending) params.set('ending', filters.ending);
  if (filters.page > 1) params.set('page', String(filters.page));
  const query = params.toString();
  window.history.replaceState(null, '', `${window.location.pathname}${query ? `?${query}` : ''}${window.location.hash}`);
}

function endingBefore(window: string): string | undefined {
  const hours = window === '1h' ? 1 : window === '24h' ? 24 : window === '7d' ? 168 : 0;
  return hours ? new Date(Date.now() + hours * 60 * 60 * 1000).toISOString() : undefined;
}

function money(paise: number | null): string {
  if (paise === null) return 'No bids yet';
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(paise / 100);
}

function remaining(endAt: string): string {
  const ms = new Date(endAt).getTime() - Date.now();
  if (!Number.isFinite(ms) || ms <= 0) return 'Auction ended';
  if (ms < 60_000) return 'Under 1m left';
  const minutes = Math.floor(ms / 60_000);
  const days = Math.floor(minutes / 1440);
  if (days > 0) return `${days}d ${Math.floor((minutes % 1440) / 60)}h left`;
  const hours = Math.floor(minutes / 60);
  if (hours > 0) return `${hours}h ${minutes % 60}m left`;
  return `${Math.max(1, minutes)}m left`;
}

export default function AuctionBrowser({ categories, isAuthenticated, onSignIn }: { categories: string[]; isAuthenticated: boolean; onSignIn: () => void }) {
  const [filters, setFilters] = useState<Filters>(readFilters);
  const [searchDraft, setSearchDraft] = useState(filters.q);
  const [cityDraft, setCityDraft] = useState(filters.city);
  const [items, setItems] = useState<Auction[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [watchIds, setWatchIds] = useState<string[]>([]);
  const [watchBusy, setWatchBusy] = useState<string[]>([]);
  const [watchLoading, setWatchLoading] = useState(false);
  const [watchError, setWatchError] = useState('');
  const [selectedAuctionId, setSelectedAuctionId] = useState(() => new URLSearchParams(window.location.search).get('auction'));

  useEffect(() => {
    const onPopState = () => {
      const next = readFilters();
      setFilters(next); setSearchDraft(next.q); setCityDraft(next.city);
      setSelectedAuctionId(new URLSearchParams(window.location.search).get('auction'));
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  useEffect(() => {
    let current = true;
    setLoading(true); setError('');
    let timer: number;
    function load() {
      api.auctions({ q: filters.q.trim() || undefined, category: filters.category || undefined, city: filters.city.trim() || undefined, ending_before: endingBefore(filters.ending), page: filters.page, page_size: PAGE_SIZE })
      .then((result) => { if (current) {
        const last = Math.max(1, Math.ceil(result.total / PAGE_SIZE));
        if (filters.page > last) { update({ page: last }); return; }
        setItems(result.items); setTotal(result.total);
        const untilEnd = Math.min(...result.items.map(item => Date.parse(item.end_at) - Date.now()));
        timer = window.setTimeout(load, Math.max(2000, Math.min(30000, untilEnd + 250)));
      } })
      .catch((reason: unknown) => { if (current) { setItems([]); setTotal(0); setError(reason instanceof ApiError ? reason.message : 'Auctions could not be loaded. Please try again.'); } })
      .finally(() => { if (current) setLoading(false); });
    }
    load();
    return () => { current = false; window.clearTimeout(timer); };
  }, [filters]);

  useEffect(() => {
    if (!isAuthenticated) { setWatchIds([]); setWatchLoading(false); return; }
    let current = true;
    setWatchLoading(true);
    const sync = () => { api.myWatchlist().then((result) => { if (current) setWatchIds(result.items.map((item) => item.id)); }).catch(() => { if (current) setWatchIds([]); }).finally(() => { if (current) setWatchLoading(false); }); };
    const changed = (event: Event) => {
      const detail = (event as CustomEvent<{ auctionId: string; watching: boolean }>).detail;
      if (!detail) return;
      setWatchIds((ids) => detail.watching ? [...new Set([...ids, detail.auctionId])] : ids.filter((id) => id !== detail.auctionId));
    };
    sync(); window.addEventListener('crowd:watchlist-changed', changed);
    return () => { current = false; window.removeEventListener('crowd:watchlist-changed', changed); };
  }, [isAuthenticated]);

  function update(next: Partial<Filters>) {
    setFilters((previous) => {
      const value = { ...previous, ...next };
      writeFilters(value);
      return value;
    });
  }

  useEffect(() => {
    const q = searchDraft.trim();
    const city = cityDraft.trim();
    if (q === filters.q && city === filters.city) return;
    const timer = window.setTimeout(() => update({ q, city, page: 1 }), 350);
    return () => window.clearTimeout(timer);
  }, [searchDraft, cityDraft, filters.q, filters.city]);

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    update({ q: searchDraft.trim(), city: cityDraft.trim(), page: 1 });
  }

  function openAuction(id: string) {
    const params = new URLSearchParams(window.location.search);
    params.set('auction', id);
    window.history.pushState(null, '', `${window.location.pathname}?${params.toString()}${window.location.hash}`);
    setSelectedAuctionId(id);
  }

  function closeAuction() {
    const params = new URLSearchParams(window.location.search);
    params.delete('auction');
    const query = params.toString();
    window.history.replaceState(null, '', `${window.location.pathname}${query ? `?${query}` : ''}${window.location.hash}`);
    setSelectedAuctionId(null);
  }

  async function toggleWatch(id: string) {
    if (!isAuthenticated) { onSignIn(); return; }
    if (watchBusy.includes(id)) return;
    const watching = watchIds.includes(id);
    setWatchBusy((ids) => [...ids, id]); setWatchError('');
    try {
      if (watching) await api.removeFromWatchlist(id); else await api.addToWatchlist(id);
      const lot = items.find(item => item.id === id);
      if (lot) discovery.learn(lot, watching ? "remove" : "save");
      setWatchIds((ids) => watching ? ids.filter((value) => value !== id) : [...new Set([...ids, id])]);
      window.dispatchEvent(new CustomEvent('crowd:watchlist-changed', { detail: { auctionId: id, watching: !watching } }));
    } catch (reason) { setWatchError(reason instanceof ApiError ? reason.message : 'Saved items could not be updated. Try again.'); }
    finally { setWatchBusy((ids) => ids.filter((value) => value !== id)); }
  }

  useSyncExternalStore(discovery.subscribe, discovery.snapshot);
  const personal = discovery.enabled();
  const spotlight = discovery.pick(items);
  const pick = items.length > 1 ? spotlight?.item : undefined;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  return (
    <section className="auction-browser" aria-labelledby="auctions-title">
      <form className="auction-search" onSubmit={submitSearch} role="search">
        <Label className="sr-only" htmlFor="auction-query">Search auctions</Label>
        <Input id="auction-query" value={searchDraft} onChange={(event) => setSearchDraft(event.target.value)} placeholder="Search for watches, guitars and more" maxLength={120} />
        <Label className="sr-only" htmlFor="auction-city">City</Label>
        <Input id="auction-city" value={cityDraft} onChange={(event) => setCityDraft(event.target.value)} placeholder="All cities" maxLength={80} />
        <Label className="sr-only" htmlFor="auction-ending">Ending time</Label>
        <NativeSelect id="auction-ending" value={filters.ending} onChange={(event) => update({ ending: event.target.value, page: 1 })}><option value="">Any end time</option><option value="1h">Ending in 1 hour</option><option value="24h">Ending in 24 hours</option><option value="7d">Ending this week</option></NativeSelect>
        <Button className="button button-dark" type="submit"><Search /> Search</Button>
      </form>
      <SmartSearch query={searchDraft} open={openAuction} visual={isAuthenticated && !publicPractice}/>
      {isAuthenticated && !publicPractice && new URLSearchParams(location.search).get("review")==="1" && <ReviewDesk open={openAuction}/>}
      <div className="auction-filter-row" aria-label="Filter by category">
        <Button variant="ghost" className={`filter-chip ${filters.category === '' ? 'filter-selected' : ''}`} aria-pressed={filters.category === ''} onClick={() => update({ category: '', page: 1 })}><CategoryArt name="all" />Everything</Button>
        {categories.map((category) => <Button variant="ghost" key={category} className={`filter-chip ${filters.category === category ? 'filter-selected' : ''}`} aria-pressed={filters.category === category} onClick={() => update({ category: filters.category === category ? '' : category, page: 1 })}><CategoryArt name={category} />{category.replaceAll('_', ' ')}</Button>)}
      </div>
      {((!loading && !error) || personal) && <section className="edit-shell" aria-label="Auction spotlight">
        {!loading && pick && <div className="edit-hero">
          <div className="edit-copy">
            <div className="edit-kicker"><Sparkles size={15}/>{personal ? 'For you' : 'Spotlight'} <span /> {spotlight?.reason}</div>
            <h2>{pick.title}</h2>
            <p>{pick.city} · {remaining(pick.end_at)}</p>
            <div className="edit-actions">
              <Button onClick={() => openAuction(pick.id)}>Explore lot <ArrowUpRight /></Button>
              <strong>{money(pick.current_bid_paise ?? pick.starting_price_paise)}</strong>
              {personal && <Button variant="ghost" onClick={() => discovery.learn(pick, 'less')}>Show less</Button>}
            </div>
          </div>
          <div className="edit-art" aria-hidden="true">
            <CategoryArt name={pick.category}/>
            {pick.image_urls[0] && <img key={pick.image_urls[0]} src={pick.image_urls[0]} alt="" onError={e=>{e.currentTarget.hidden=true}}/>}
          </div>
        </div>}
        {(items.length > 0 || personal) && <div className="edit-settings">
          <span>{personal ? 'Learning from views, saves and bids in this tab.' : 'Use views, saves and bids for picks in this tab only.'}</span>
          <Button variant="ghost" size="sm" aria-pressed={personal} onClick={() => discovery.reset(!personal)}>{personal ? 'Turn off & clear' : 'Personalize picks'}</Button>
        </div>}
      </section>}
      {isAuthenticated && !publicPractice && !selectedAuctionId && <Discovery open={openAuction} refresh={watchIds.join(',')} />}
      <div className="auction-browser-head">
        <div><p className="eyebrow">ENDING SOONEST</p><h2 id="auctions-title">Live auctions</h2></div>
        <p className="auction-count" aria-live="polite">{loading ? 'Finding good things…' : `${total.toLocaleString('en-IN')} ${total === 1 ? 'auction' : 'auctions'}`}</p>
      </div>

      {watchError && <p className="form-message form-error" role="alert">{watchError}</p>}
      {error && <div className="auction-message auction-error" role="alert"><p>{error}</p><Button variant="ghost" onClick={() => update({})}>Try again</Button></div>}
      {loading && <div className="auction-grid" aria-label="Loading auctions" aria-busy="true">{Array.from({ length: 6 }, (_, index) => <div className="auction-skeleton" key={index}><Skeleton/><span/><span/></div>)}</div>}
      {!loading && !error && items.length > 0 && <div className="auction-grid" aria-live="polite">{items.map((auction) => <Card role="article" className="auction-card" key={auction.id}>
        <Button variant="ghost" type="button" className="auction-image" onClick={() => openAuction(auction.id)} aria-label={`Open ${auction.title}`}>
          <CategoryArt name={auction.category} />
          {auction.image_urls[0] && <img src={auction.image_urls[0]} alt={auction.title} loading="lazy" onError={(event) => { event.currentTarget.style.display = 'none'; }} />}
          <Badge variant="secondary" className="auction-category">{auction.category.replaceAll('_', ' ')}</Badge>
        </Button>
        <div className="auction-card-copy"><p className="auction-location">{auction.city || 'India'} <span>·</span> {auction.condition.replaceAll('_', ' ')}</p><h3>{auction.title}</h3><div className="auction-price-row"><div><span>{auction.bid_count ? 'CURRENT BID' : 'STARTING AT'}</span><strong>{money(auction.current_bid_paise ?? auction.starting_price_paise)}</strong></div><span className="auction-bid-count">{auction.bid_count} {auction.bid_count === 1 ? 'bid' : 'bids'}</span></div><div className="auction-card-bottom"><span className="auction-time"><Clock3 size={14} /> {remaining(auction.end_at)}</span><div><Button variant="ghost" className="save-auction-button" aria-pressed={watchIds.includes(auction.id)} disabled={watchLoading || watchBusy.includes(auction.id)} onClick={() => void toggleWatch(auction.id)}>{watchIds.includes(auction.id) ? '♥ Saved' : '♡ Save'}</Button><Button variant="link" size="sm" onClick={() => openAuction(auction.id)}>View & bid <span aria-hidden="true">↗</span></Button></div></div></div>
      </Card>)}</div>}
      {!loading && !error && items.length === 0 && <div className="auction-message"><span aria-hidden="true">✳</span><h3>No live auctions found.</h3><p>Try another search or category. New finds land here as sellers list them.</p>{(filters.q || filters.city || filters.category || filters.ending) && <Button variant="ghost" onClick={() => { setSearchDraft(''); setCityDraft(''); update({ q: '', city: '', category: '', ending: '', page: 1 }); }}>Clear filters</Button>}</div>}
      {!loading && !error && pages > 1 && <nav className="auction-pagination" aria-label="Auction pages"><Button variant="ghost" disabled={filters.page <= 1} onClick={() => update({ page: filters.page - 1 })}>← Previous</Button><span>Page {filters.page} of {pages}</span><Button variant="ghost" disabled={filters.page >= pages} onClick={() => update({ page: filters.page + 1 })}>Next →</Button></nav>}
      {selectedAuctionId && <AuctionDetail key={selectedAuctionId} open={openAuction} id={selectedAuctionId} isAuthenticated={isAuthenticated} isWatching={watchIds.includes(selectedAuctionId)} watchBusy={watchLoading || watchBusy.includes(selectedAuctionId)} onToggleWatch={() => void toggleWatch(selectedAuctionId)} onSignIn={onSignIn} onClose={closeAuction} />}
    </section>
  );
}
