import { Portfolio } from './Portfolio'
import {itemPath,openItem as openAuction} from '../lib/item'
import { SearchTools } from './SearchTools';
import './filters.css';
import { SmartSearch } from './Intelligence';
import { Discovery } from './Discovery';

import { discovery } from '../../../mobile/shared/discovery';
import { NativeSelect } from './ui/native-select';
import { Label } from './ui/label';
import { Skeleton } from './ui/skeleton';
import { Card } from './ui/card';
import {createPortal} from 'react-dom';
import {SlidersHorizontal, Heart, X, ChevronDown} from 'lucide-react'
import { Search, Clock3, ArrowUpRight, Sparkles } from 'lucide-react';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { useEffect, useState, useSyncExternalStore, type FormEvent } from 'react';
import { api, ApiError, type Auction } from '../lib/api';
import CategoryArt from './CategoryArt';
import AuctionDetail from './AuctionDetail';

const PAGE_SIZE = 12;
const SORTS = { ending:'Ending soonest', newest:'Newest first', price_asc:'Price low to high', price_desc:'Price high to low' };
const CONDITIONS = { new:'New', like_new:'Like new', good:'Good', fair:'Fair', collectible:'Collectible' };
const PRICE_LIMIT = 21_474_836;
const defaults = {city:'', ending:'', min:'', max:'', condition:''};
type Filters = typeof defaults & { q:string; category:string; page:number; sort:string };

function parsePrice(value:string|null){
  return value && /^\d{1,8}$/.test(value) && Number(value)<=PRICE_LIMIT ? String(Number(value)) : '';
}

function readFilters(): Filters {
  const params = new URLSearchParams(window.location.search);
  const page = Number(params.get('page'));
  const ending = params.get('ending') ?? '';
  const condition=params.get('condition')??'';
  const sort=params.get('sort')??'';
  return {
    min:parsePrice(params.get('min')), max:parsePrice(params.get('max')),
    sort:Object.keys(SORTS).includes(sort)?sort:'ending',
    condition:Object.keys(CONDITIONS).includes(condition)?condition:'',
    q: params.get('q') ?? '', category: params.get('category') ?? '', city: params.get('city') ?? '',
    ending: ['1h', '24h', '7d'].includes(ending) ? ending : '', page: Number.isSafeInteger(page) && page > 0 && page <= 1000000 ? page : 1,
  };
}

function writeFilters(filters: Filters) {
  const params = new URLSearchParams(window.location.search);
  for (const key of ['q', 'category', 'city', 'ending', 'page', 'sort', 'condition', 'min', 'max']) params.delete(key);
  if (filters.q.trim()) params.set('q', filters.q.trim());
  if (filters.category) params.set('category', filters.category);
  if (filters.city.trim()) params.set('city', filters.city.trim());
  if (filters.ending) params.set('ending', filters.ending);
  if (filters.min) params.set('min', filters.min);
  if (filters.max) params.set('max', filters.max);
  if (filters.condition) params.set('condition', filters.condition);
  if (filters.sort !== 'ending') params.set('sort', filters.sort);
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

type BrowserProps = { viewer?:string; onSaveLogin?:(id:string)=>void; searchHost?:HTMLElement|null; readOnly?:boolean; categories: string[]; isAuthenticated: boolean; onSignIn: () => void }

export default function AuctionBrowser({itemId,...props}:BrowserProps & {itemId?:string|null}) {
  if(itemId) return <ItemPage {...props} id={itemId} key={itemId}/>
  return <Catalog {...props}/>
}

function ItemPage(props:BrowserProps & {id:string}) {
  const {id,viewer,readOnly,isAuthenticated,onSignIn}=props
  const {watchIds,watchLoading,watchBusy,watchError,toggleWatch}=useWatchlist(props)
  return <>
    {watchError&&<p className="save-feedback" role="alert">{watchError}</p>}
    <AuctionDetail viewer={viewer} readOnly={readOnly} id={id} open={openAuction}
      isAuthenticated={isAuthenticated} isWatching={watchIds.includes(id)}
      watchBusy={!!readOnly||watchLoading||watchBusy.includes(id)}
      onToggleWatch={()=>void toggleWatch(id)} onSignIn={onSignIn}/>
  </>
}

function useWatchlist({isAuthenticated,onSaveLogin,onSignIn}:BrowserProps, items:Auction[]=[]){
  const [watchIds, setWatchIds] = useState<string[]>([]);
  const [watchBusy, setWatchBusy] = useState<string[]>([]);
  const [watchLoading, setWatchLoading] = useState(false);
  const [watchError, setWatchError] = useState('');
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

  async function toggleWatch(id: string) {
    if (!isAuthenticated) { if(onSaveLogin)onSaveLogin(id);else onSignIn(); return; }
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

  return {watchIds,watchLoading,watchBusy,watchError,toggleWatch}
}

function Catalog(props:BrowserProps) {
  const {searchHost,readOnly=false,categories,isAuthenticated}=props
  const [filters, setFilters] = useState<Filters>(readFilters);
  const [searchDraft, setSearchDraft] = useState(filters.q);
  const [refine, setRefine] = useState(false);
  const [items, setItems] = useState<Auction[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const {watchIds,watchLoading,watchBusy,watchError,toggleWatch}=useWatchlist(props,items)
  useEffect(() => {
    const onPopState = () => {
      const next = readFilters();
      setFilters(next); setSearchDraft(next.q); setRefine(false);

    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  useEffect(() => {
    let current = true;
    setLoading(true); setError('');
    let timer: number;
    function load() {
      api.auctions({ q: filters.q.trim() || undefined, category: filters.category || undefined, city: filters.city.trim() || undefined, ending_before: endingBefore(filters.ending),
        condition:filters.condition || undefined, sort:filters.sort,
        min_price:filters.min ? Number(filters.min) : undefined,
        max_price:filters.max ? Number(filters.max) : undefined,
        page: filters.page, page_size: PAGE_SIZE })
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

  function update(next: Partial<Filters>) {
    if(next.page) window.scrollTo(0,0)
    setFilters((previous) => {
      const value = { ...previous, ...next };
      writeFilters(value);
      return value;
    });
  }

  useEffect(() => {
    const q = searchDraft.trim();
    if (q === filters.q) return;
    const timer = window.setTimeout(() => update({ q, page: 1 }), 350);
    return () => window.clearTimeout(timer);
  }, [searchDraft, filters.q]);

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    update({ q: searchDraft.trim(), page: 1 });
  }

  useSyncExternalStore(discovery.subscribe, discovery.snapshot);
  const personal = discovery.enabled();
  const spotlight = discovery.pick(items);
  const pick = items.length > 1 ? spotlight?.item : undefined;
  const applied = [
    filters.city, CONDITIONS[filters.condition as keyof typeof CONDITIONS],
    filters.ending && 'Ends within '+filters.ending,
    filters.min && 'From '+money(Number(filters.min)*100),
    filters.max && 'Up to '+money(Number(filters.max)*100),
  ].filter(Boolean);
  const filtered = Boolean(filters.q || filters.category || applied.length || filters.sort !== 'ending');

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const min = String(form.get('min') ?? '');
    const max = String(form.get('max') ?? '');
    if (min && max && Number(min) > Number(max)) {
      const input = event.currentTarget.elements.namedItem('max') as HTMLInputElement;
      input.setCustomValidity('Maximum price must be at least the minimum price.');
      input.reportValidity();
      return;
    }
    update({city:String(form.get('city')??'').trim(), min:parsePrice(min), max:parsePrice(max),
      condition:String(form.get('condition')??''), ending:String(form.get('ending')??''), page:1});
    setRefine(false);
  }
  const search=<form className="find" onSubmit={submitSearch} role="search">
    <input type="search" aria-label="Search auctions" value={searchDraft} onChange={e=>setSearchDraft(e.target.value)} placeholder="Search CROWD for products" maxLength={120}/>
    <button aria-label="Search" type="submit"><Search/></button>
  </form>
  function clear(){setSearchDraft('');setRefine(false);update({...defaults,q:'',category:'',sort:'ending',page:1})}
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  return (
    <section className="shop" aria-labelledby="auctions-title">
      {searchHost?createPortal(search,searchHost):import.meta.env.VITE_PUBLIC_PRACTICE!=='true'&&search}
      {import.meta.env.VITE_PUBLIC_PRACTICE === 'true' && !isAuthenticated && !filtered && filters.page === 1 &&
        <Portfolio signIn={props.onSignIn}/> }
      <nav className="departments" aria-label="Shop by category">
       {['',...categories].map(c=><button key={c} aria-pressed={filters.category===c} onClick={()=>update({category:c,page:1})}>{c.replaceAll('_',' ')||'All auctions'}</button>)}
      </nav>
      <div className="browse-title">
       <div><h1 id="auctions-title">{filters.q?'Results for “'+filters.q+'”':filters.category?filters.category.replaceAll('_',' '):'Live auctions'}</h1>
       <div className="sort-line">
        <span aria-live="polite">{loading?'Finding…':total+' '+(total===1?'item':'items')}</span>
        <NativeSelect aria-label="Sort by" value={filters.sort} onChange={e=>update({sort:e.target.value,page:1})}>
          {Object.entries(SORTS).map(([value,label])=><option key={value} value={value}>{label}</option>)}
        </NativeSelect>
       </div></div>

       <button aria-label="Filters" aria-expanded={refine} aria-controls={refine?'auction-filters':undefined} onClick={()=>setRefine(!refine)}><SlidersHorizontal/> Filters{applied.length>0?' ('+applied.length+')':''}<ChevronDown/></button>
      </div>
      <SearchTools filters={filters}/>
      {filtered&&<div className="active-filters">{[filters.category,...applied].filter(Boolean).join(' · ')}<button onClick={clear}>Clear all <X size={14}/></button></div>}
      {refine&&<form id="auction-filters" className="refine filter-form" onSubmit={apply}
        onInput={e=>{(e.currentTarget.elements.namedItem('max') as HTMLInputElement).setCustomValidity('')}}>
       <Label>City<Input name="city" defaultValue={filters.city} placeholder="All cities" maxLength={80}/></Label>
       <Label>Condition<NativeSelect name="condition" defaultValue={filters.condition}>
         <option value="">Any condition</option>
         {Object.entries(CONDITIONS).map(([key,label])=><option value={key} key={key}>{label}</option>)}
       </NativeSelect></Label>
       <Label>Ending time<NativeSelect name="ending" defaultValue={filters.ending}><option value="">Any time</option><option value="1h">Within an hour</option><option value="24h">Within 24 hours</option><option value="7d">Within a week</option></NativeSelect></Label>
       <Label>Min price (₹)<Input type="number" inputMode="numeric" min={0} max={PRICE_LIMIT} step={1} title="Enter a whole rupee amount" name="min" defaultValue={filters.min} placeholder="0"/></Label>
       <Label>Max price (₹)<Input type="number" inputMode="numeric" min={0} max={PRICE_LIMIT} step={1} title="Enter a whole rupee amount" name="max" defaultValue={filters.max} placeholder="Any"/></Label>
       <Button type="submit">Done</Button>
      </form>}
      {(refine||filters.q)&&<SmartSearch query={searchDraft} open={openAuction} visual={isAuthenticated && !readOnly}/>}
      {watchError && <p className="form-message form-error" role="alert">{watchError}</p>}
      {error && <div className="auction-message auction-error" role="alert"><p>{error}</p><Button variant="ghost" onClick={() => update({})}>Try again</Button></div>}
      {loading && <div className="shelves" aria-label="Loading auctions" aria-busy="true">{Array.from({ length: 8 }, (_, index) => <div className="auction-skeleton" key={index}><Skeleton/><span/><span/></div>)}</div>}
      {!loading && !error && items.length > 0 && <div className="shelves">{items.map(a=><Card role="article" className="product" key={a.id}>
        <a className="photo" href={itemPath(a.id)} aria-label={'Open '+a.title}>
          <CategoryArt name={a.category}/>
          {a.image_urls[0]&&<img src={a.image_urls[0]} loading="lazy" alt={a.title} onError={e=>e.currentTarget.hidden=true}/>}
          <span className={Date.parse(a.end_at)-Date.now()<3600000?'soon':''}><Clock3/>{remaining(a.end_at)}</span>
        </a>
        {!readOnly&&<button className="favourite" aria-label={(watchIds.includes(a.id)?'Unsave ':'Save ')+a.title} aria-pressed={watchIds.includes(a.id)} disabled={watchLoading||watchBusy.includes(a.id)} onClick={()=>void toggleWatch(a.id)}><Heart/></button>}
        <div className="product-body">
          <h2><a href={itemPath(a.id)}>{a.title.replace(' · '+a.city,'')}</a></h2>
          <p>{a.condition.replaceAll('_',' ')} · {a.city||'India'}</p>
          <div className="amount"><strong>{money(a.current_bid_paise??a.starting_price_paise)}</strong><span>{a.bid_count?a.bid_count+(a.bid_count===1?' bid':' bids'):'Starting price'}</span></div>
          <a className="bid-now" href={itemPath(a.id)}>{readOnly?'View auction':'View & bid'}</a>
        </div>
      </Card>)}</div>}
      {!loading && !error && items.length === 0 && <div className="auction-message"><span aria-hidden="true">✳</span><h3>No live auctions found.</h3><p>Try another search or category. New finds land here as sellers list them.</p>{filtered && <Button variant="ghost" onClick={clear}>Clear filters</Button>}</div>}
      {!loading && !error && pages > 1 && <nav className="auction-pagination" aria-label="Auction pages"><Button variant="ghost" disabled={filters.page <= 1} onClick={() => update({ page: filters.page - 1 })}>← Previous</Button><span>Page {filters.page} of {pages}</span><Button variant="ghost" disabled={filters.page >= pages} onClick={() => update({ page: filters.page + 1 })}>Next →</Button></nav>}
      <details className="for-you" open={personal||undefined}><summary>Personalised recommendations <ChevronDown size={16}/></summary>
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
      {isAuthenticated && !readOnly && <Discovery open={openAuction} refresh={watchIds.join(',')} />}
      </details>

    </section>
  );
}
