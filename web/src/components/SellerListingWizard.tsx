import { PhotoDraft } from './PhotoDraft'
import { PricePreview } from './Discovery';
import { Dialog } from './ui/dialog';
import { NativeSelect } from './ui/native-select';
import { Textarea } from './ui/textarea';
import { Label } from './ui/label';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import { api, ApiError, type Auction, type AuctionDraftInput } from '../lib/api';

type Fields = { title: string; description: string; category: string; condition: string; imageUrls: string; city: string; pincode: string; startingPrice: string; reservePrice: string; shippingPrice: string; startAt: string; endAt: string };
type Stage = 'form' | 'preview' | 'published';
const CONDITIONS = [{ value: 'new', label: 'New' }, { value: 'like_new', label: 'Like new' }, { value: 'good', label: 'Good' }, { value: 'fair', label: 'Fair' }, { value: 'collectible', label: 'Collectible' }];
const FIELD_IDS: Record<keyof Fields, string> = { title: 'listing-title', description: 'listing-description', category: 'listing-category', condition: 'listing-condition', imageUrls: 'listing-images', city: 'listing-city', pincode: 'listing-pincode', startingPrice: 'listing-start-price', reservePrice: 'listing-reserve-price', shippingPrice: 'listing-shipping-price', startAt: 'listing-start', endAt: 'listing-end' };
const FIELD_LABELS: Record<keyof Fields, string> = { title: 'Title', description: 'Description', category: 'Category', condition: 'Condition', imageUrls: 'Image links', city: 'City', pincode: 'PIN code', startingPrice: 'Starting price', reservePrice: 'Reserve price', shippingPrice: 'Shipping price', startAt: 'Start time', endAt: 'End time' };

function localDateTime(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function blankFields(category: string): Fields {
  const start = new Date(Date.now() + 60 * 60 * 1000);
  const end = new Date(start.getTime() + 48 * 60 * 60 * 1000);
  return { title: '', description: '', category, condition: 'good', imageUrls: '', city: '', pincode: '', startingPrice: '', reservePrice: '', shippingPrice: '0.00', startAt: localDateTime(start), endAt: localDateTime(end) };
}

function fieldsFromAuction(auction: Auction): Fields {
  const asLocal = (value: string) => {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? '' : localDateTime(date);
  };
  return {
    title: auction.title, description: auction.description, category: auction.category, condition: auction.condition,
    imageUrls: auction.image_urls.join('\n'), city: auction.city, pincode: auction.pincode,
    startingPrice: (auction.starting_price_paise / 100).toFixed(2),
    reservePrice: auction.reserve_price_paise == null ? '' : (auction.reserve_price_paise / 100).toFixed(2),
    shippingPrice: ((auction.shipping_paise ?? 0) / 100).toFixed(2),
    startAt: asLocal(auction.start_at), endAt: asLocal(auction.end_at),
  };
}

function readSaved(ownerId: string, category: string): { fields: Fields; draftId: string | null } {
  try {
    const raw = sessionStorage.getItem(`crowd:seller-draft:${ownerId}`);
    if (!raw) return { fields: blankFields(category), draftId: null };
    const saved = JSON.parse(raw) as { fields?: Fields; draftId?: string };
    return saved.fields ? { fields: { ...blankFields(category), ...saved.fields }, draftId: saved.draftId ?? null } : { fields: blankFields(category), draftId: null };
  } catch { return { fields: blankFields(category), draftId: null }; }
}

function rupeesToPaise(value: string): number | null {
  if (!/^(?:0|[1-9]\d{0,7})(?:\.\d{1,2})?$/.test(value.trim())) return null;
  const [rupees, decimals = ''] = value.trim().split('.');
  const paise = Number(rupees) * 100 + Number(decimals.padEnd(2, '0'));
  return Number.isSafeInteger(paise) && paise > 0 && paise <= 2_000_000_000 ? paise : null;
}

function rupeesToPaiseIncludingZero(value: string): number | null {
  if (!/^(?:0|[1-9]\d{0,7})(?:\.\d{1,2})?$/.test(value.trim())) return null;
  const [rupees, decimals = ''] = value.trim().split('.');
  const paise = Number(rupees) * 100 + Number(decimals.padEnd(2, '0'));
  return Number.isSafeInteger(paise) && paise >= 0 && paise <= 10_000_000 ? paise : null;
}

function validate(fields: Fields): { payload: AuctionDraftInput | null; errors: Record<string, string> } {
  const errors: Record<string, string> = {};
  if (fields.title.trim().length < 5 || fields.title.trim().length > 140) errors.title = 'Use 5–140 characters.';
  if (fields.description.trim().length < 20 || fields.description.trim().length > 5000) errors.description = 'Use 20–5,000 characters.';
  if (!fields.category) errors.category = 'Choose a category.';
  if (!CONDITIONS.some((item) => item.value === fields.condition)) errors.condition = 'Choose a condition.';
  const imageUrls = fields.imageUrls.split(/\r?\n/).map((url) => url.trim()).filter(Boolean);
  if (imageUrls.length < 1 || imageUrls.length > 10) errors.imageUrls = 'Add 1–10 HTTPS image links, one per line.';
  else if (imageUrls.some((value) => { if (value.startsWith('/v1/media/photos/')) return false; try { return new URL(value).protocol !== 'https:'; } catch { return true; } })) errors.imageUrls = 'Every image link must be a valid HTTPS URL.';
  if (fields.city.trim().length < 2 || fields.city.trim().length > 80) errors.city = 'Enter a city name.';
  if (!/^[1-9]\d{5}$/.test(fields.pincode)) errors.pincode = 'Enter a valid six-digit Indian PIN code.';
  const starting = rupeesToPaise(fields.startingPrice);
  if (starting === null) errors.startingPrice = 'Enter a price in rupees up to ₹2,00,00,000 with at most two decimals.';
  const reserve = fields.reservePrice.trim() ? rupeesToPaise(fields.reservePrice) : null;
  if (fields.reservePrice.trim() && reserve === null) errors.reservePrice = 'Enter a valid reserve price or leave it blank.';
  if (starting !== null && reserve !== null && reserve < starting) errors.reservePrice = 'Reserve must be equal to or above the starting price.';
  const shipping = rupeesToPaiseIncludingZero(fields.shippingPrice);
  if (shipping === null) errors.shippingPrice = 'Enter shipping from ₹0 to ₹1,00,000, with at most two decimals.';
  const start = new Date(fields.startAt);
  const end = new Date(fields.endAt);
  if (!fields.startAt || Number.isNaN(start.getTime()) || start.getTime() <= Date.now()) errors.startAt = 'Choose a future start time.';
  if (!fields.endAt || Number.isNaN(end.getTime())) errors.endAt = 'Choose a valid end time.';
  else if (!Number.isNaN(start.getTime())) {
    const duration = end.getTime() - start.getTime();
    if (duration < 60 * 60 * 1000 || duration > 14 * 24 * 60 * 60 * 1000) errors.endAt = 'Auction duration must be from 1 hour to 14 days after it starts.';
  }
  if (Object.keys(errors).length) return { payload: null, errors };
  return { payload: {
    title: fields.title.trim(), description: fields.description.trim(), category: fields.category, condition: fields.condition,
    image_urls: imageUrls, city: fields.city.trim(), pincode: fields.pincode, starting_price_paise: starting!, shipping_paise: shipping!,
    ...(reserve === null ? {} : { reserve_price_paise: reserve }), start_at: start.toISOString(), end_at: end.toISOString(),
  }, errors };
}

function formatMoney(paise: number): string { return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(paise / 100); }

export default function SellerListingWizard({ uploadsEnabled, ownerId, categories, isSellerVerified, sellerKycMode, existingDraft, onClose }: { uploadsEnabled?: boolean; ownerId: string; categories: string[]; isSellerVerified: boolean; sellerKycMode: 'hosted' | 'development_demo' | 'unavailable'; existingDraft?: Auction | null; onClose: () => void }) {
  const errorSummary = useRef<HTMLDivElement>(null);
  const [saved] = useState(() => existingDraft ? { fields: fieldsFromAuction(existingDraft), draftId: existingDraft.id } : readSaved(ownerId, categories[0] ?? 'collectibles'));
  const [fields, setFields] = useState<Fields>(saved.fields);
  const [draftId, setDraftId] = useState<string | null>(saved.draftId);
  const [stage, setStage] = useState<Stage>('form');
  const [verified, setVerified] = useState(isSellerVerified);
  const [busy, setBusy] = useState(false);
  const [demoBusy, setDemoBusy] = useState(false);
  const [verificationUrl, setVerificationUrl] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => { try { sessionStorage.setItem(`crowd:seller-draft:${ownerId}`, JSON.stringify({ fields, draftId })); } catch { /* The draft remains in component memory if session storage is unavailable. */ } }, [ownerId, fields, draftId]);
  useEffect(() => { if (Object.keys(errors).length) errorSummary.current?.focus(); }, [errors]);

  function updatePhotos(urls: string[]) {
    const imageUrls = urls.join('\n');
    setFields(old => ({ ...old, imageUrls }));
    setErrors(old => { const next = { ...old }; delete next.imageUrls; return next; });
  }

  function change(event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) {
    const { name, value } = event.target;
    setFields((previous) => ({ ...previous, [name]: value }));
    setErrors((previous) => { const next = { ...previous }; delete next[name]; return next; });
    setMessage(''); setNotice('');
  }

  async function verifyDemo() {
    setDemoBusy(true); setMessage('');
    try { const result = await api.verifySellerDemo('AAAAA0000A'); setVerified(result.is_seller_verified); setNotice(result.notice); }
    catch (reason) { setMessage(reason instanceof ApiError ? reason.message : 'Demo verification is unavailable.'); }
    finally { setDemoBusy(false); }
  }

  async function startHostedVerification() {
    setDemoBusy(true); setMessage('');
    try {
      const result = await api.startSellerVerification();
      if (result.is_seller_verified) setVerified(true);
      if (result.session_url) setVerificationUrl(result.session_url);
      setNotice(result.status === 'verified' ? 'Seller verification is complete.' : 'Continue in the secure provider window. CROWD does not collect identity documents.');
    } catch (reason) { setMessage(reason instanceof ApiError ? reason.message : 'Seller verification is temporarily unavailable.'); }
    finally { setDemoBusy(false); }
  }

  async function refreshHostedVerification() {
    setDemoBusy(true); setMessage('');
    try {
      const result = await api.sellerVerification();
      setVerified(result.is_seller_verified);
      setNotice(result.is_seller_verified ? 'Seller verification is complete.' : `Current verification status: ${result.status.replaceAll('_', ' ')}.`);
    } catch (reason) { setMessage(reason instanceof ApiError ? reason.message : 'Could not refresh verification status.'); }
    finally { setDemoBusy(false); }
  }

  async function saveDraft(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setMessage(''); setNotice('');
    if (!verified) { setMessage('Complete development demo verification before saving a listing.'); return; }
    const result = validate(fields);
    setErrors(result.errors);
    if (!result.payload) { setMessage(''); return; }
    setBusy(true);
    try {
      const auction = draftId ? await api.updateAuction(draftId, result.payload) : await api.createAuction(result.payload);
      setDraftId(auction.id); setStage('preview'); setNotice('Draft saved. Review it below before publishing.');
    } catch (reason) {
      if (reason instanceof ApiError) {
        const next: Record<string, string> = {};
        const fieldNames: Record<string, string> = { image_urls: 'imageUrls', starting_price_paise: 'startingPrice', reserve_price_paise: 'reservePrice', shipping_paise: 'shippingPrice', start_at: 'startAt', end_at: 'endAt' };
        for (const detail of reason.details ?? []) if (detail.field) next[fieldNames[detail.field] ?? detail.field] = detail.message ?? 'Please review this field.';
        setErrors(next); setMessage(Object.keys(next).length ? '' : reason.message);
      } else setMessage('The draft could not be saved. Your entries are still here; try again.');
    } finally { setBusy(false); }
  }

  async function publish() {
    if (!draftId || !verified) return;
    setBusy(true); setMessage('');
    try { await api.publishAuction(draftId); setStage('published'); sessionStorage.removeItem(`crowd:seller-draft:${ownerId}`); }
    catch (reason) { setMessage(reason instanceof ApiError ? reason.message : 'The listing could not be published. Your draft is saved.'); }
    finally { setBusy(false); }
  }

  const imageUrls = fields.imageUrls.split(/\r?\n/).map((url) => url.trim()).filter(Boolean);
  const shippingPreviewPaise = rupeesToPaiseIncludingZero(fields.shippingPrice) ?? 0;
  const field = (name: keyof Fields) => errors[name] && <small id={`seller-error-${name}`} className="seller-field-error">{errors[name]}</small>;
  const fieldProps = (name: keyof Fields) => errors[name] ? { 'aria-invalid': true as const, 'aria-describedby': `seller-error-${name}` } : {};
  return (
    <Dialog className="seller-wizard-dialog" title="Seller listing" onClose={onClose}>
      <Button variant="ghost" className="seller-wizard-close icon-button" aria-label="Close listing wizard" onClick={onClose}>×</Button>
      <p className="eyebrow">SELL WITH CROWD</p><h2 id="seller-wizard-title">{stage === 'published' ? 'Your find is live.' : stage === 'preview' ? 'Take one last look.' : 'List something good.'}</h2>
      {!verified && stage !== 'published' && <div className="seller-verify-panel"><div><strong>Seller verification needed</strong><p>{sellerKycMode === 'hosted' ? 'Continue to the secure identity provider. CROWD does not store PAN, Aadhaar, or identity documents.' : sellerKycMode === 'development_demo' ? 'Development sandbox only: this verifies no identity. Use synthetic test data only; never upload real identity documents.' : 'Seller verification is not configured yet. Contact the CROWD operator before listing.'}</p>{verificationUrl && <><a href={verificationUrl} target="_blank" rel="noreferrer">Continue secure verification ↗</a><Button variant="ghost" type="button" disabled={demoBusy} onClick={() => void refreshHostedVerification()}>{demoBusy ? 'Checking…' : 'I completed verification'}</Button></>}</div>{sellerKycMode === 'hosted' ? <Button variant="ghost" type="button" disabled={demoBusy} onClick={() => void startHostedVerification()}>{demoBusy ? 'Starting…' : verificationUrl ? 'Refresh secure link' : 'Start verification'}</Button> : sellerKycMode === 'development_demo' ? <Button variant="ghost" type="button" disabled={demoBusy} onClick={() => void verifyDemo()}>{demoBusy ? 'Checking…' : 'Run development demo'}</Button> : null}</div>}
      {Object.keys(errors).length > 0 && stage === 'form' && <div ref={errorSummary} className="seller-validation-summary" role="alert" tabIndex={-1}><strong>Review {Object.keys(errors).length} field{Object.keys(errors).length === 1 ? '' : 's'} before saving.</strong><ul>{(Object.keys(errors) as (keyof Fields)[]).map((name) => <li key={name}><a href={`#${FIELD_IDS[name]}`} onClick={(event) => { event.preventDefault(); document.getElementById(FIELD_IDS[name])?.focus(); }}>{FIELD_LABELS[name]}: {errors[name]}</a></li>)}</ul></div>}
      {message && <p className="form-message form-error" role="alert">{message}</p>}{notice && <p className="form-message form-success" role="status">{notice}</p>}
      {stage === 'form' && <form className="seller-listing-form" onSubmit={saveDraft} noValidate>
        <div className="seller-form-grid">
          <Label className="seller-wide" htmlFor="listing-title">Listing title<Input id="listing-title" name="title" value={fields.title} onChange={change} maxLength={140} placeholder="A little detail makes it memorable" {...fieldProps('title')} />{field('title')}</Label>
          <Label className="seller-wide" htmlFor="listing-description">Description<Textarea id="listing-description" name="description" rows={4} value={fields.description} onChange={change} maxLength={5000} placeholder="Tell buyers what makes it special, and mention any wear." {...fieldProps('description')} />{field('description')}</Label>
          <Label htmlFor="listing-category">Category<NativeSelect id="listing-category" name="category" value={fields.category} onChange={change} {...fieldProps('category')}>{categories.map((category) => <option key={category} value={category}>{category.replaceAll('_', ' ')}</option>)}</NativeSelect>{field('category')}</Label>
          <Label htmlFor="listing-condition">Condition<NativeSelect id="listing-condition" name="condition" value={fields.condition} onChange={change} {...fieldProps('condition')}>{CONDITIONS.map((condition) => <option key={condition.value} value={condition.value}>{condition.label}</option>)}</NativeSelect>{field('condition')}</Label>
          {uploadsEnabled ? <section className="seller-wide photo-editor" aria-label="Listing photos">
            <Label htmlFor="listing-images">Photos · {imageUrls.length}/10</Label>
            <p>First photo is the cover. JPEG, PNG or WebP up to 5 MB each.</p>
            <Input id="listing-images" type="file" multiple accept="image/jpeg,image/png,image/webp"
              disabled={!verified || busy || imageUrls.length >= 10} {...fieldProps('imageUrls')}
              onChange={async event => {
                const files = Array.from(event.currentTarget.files ?? []);
                event.currentTarget.value = '';
                if (!files.length) return;
                if (files.length + imageUrls.length > 10) { setMessage('Choose up to 10 photos in total.'); return; }
                const next = [...imageUrls];
                setBusy(true); setMessage('');
                try {
                  for (const [index, file] of files.entries()) {
                    setNotice(`Checking photo ${index + 1} of ${files.length}…`);
                    if (!file.size || file.size > 5000000) throw new Error(`${file.name} must be between 1 byte and 5 MB.`);
                    const url = await api.uploadPhoto(file);
                    if (!next.includes(url)) next.push(url);
                    updatePhotos(next);
                  }
                  setNotice('Photos ready. Choose your cover below.');
                } catch (error) { setNotice(''); setMessage(error instanceof Error ? error.message : 'Photo upload failed.'); }
                finally { setBusy(false); }
              }} />
            {!verified && <p>Complete seller verification to add photos.</p>}
            {field('imageUrls')}
            {imageUrls[0]&&<PhotoDraft key={JSON.stringify([imageUrls[0],fields.title,fields.category])}
              cover={imageUrls[0]} category={fields.category} categories={categories} title={fields.title}
              busy={busy} apply={draft=>setFields(old=>({...old,...draft}))}/>}
            <div className="photo-grid">{imageUrls.map((url,index)=><div key={url}>
              <img src={url} alt={`Listing photo ${index+1}`}/>
              <Button type="button" variant="secondary" size="sm" disabled={busy || index===0}
                onClick={()=>updatePhotos([url,...imageUrls.filter(item=>item!==url)])}>{index===0?'Cover':'Set cover'}</Button>
              <Button type="button" variant="ghost" size="sm" aria-label={`Remove photo ${index+1}`} disabled={busy}
                onClick={()=>updatePhotos(imageUrls.filter(item=>item!==url))}>Remove</Button>
            </div>)}</div>
          </section> : <Label className="seller-wide" htmlFor="listing-images">Image links<Textarea id="listing-images" name="imageUrls" rows={3} value={fields.imageUrls} onChange={change} placeholder="https://… (one HTTPS image URL per line, up to 10)" {...fieldProps('imageUrls')} />{field('imageUrls')}</Label>}
          <Label htmlFor="listing-city">City<Input id="listing-city" name="city" value={fields.city} onChange={change} maxLength={80} autoComplete="address-level2" {...fieldProps('city')} />{field('city')}</Label>
          <Label htmlFor="listing-pincode">PIN code<Input id="listing-pincode" name="pincode" inputMode="numeric" value={fields.pincode} onChange={change} maxLength={6} autoComplete="postal-code" {...fieldProps('pincode')} />{field('pincode')}</Label>
          {verified && <PricePreview key={[fields.category,fields.condition,fields.startingPrice].join("/")} category={fields.category} condition={fields.condition} start={rupeesToPaise(fields.startingPrice)??0}/>}
          <Label htmlFor="listing-start-price">Starting price (₹)<Input id="listing-start-price" name="startingPrice" inputMode="decimal" value={fields.startingPrice} onChange={change} placeholder="1000.00" {...fieldProps('startingPrice')} />{field('startingPrice')}</Label>
          <Label htmlFor="listing-reserve-price">Reserve (optional, ₹)<Input id="listing-reserve-price" name="reservePrice" inputMode="decimal" value={fields.reservePrice} onChange={change} placeholder="No reserve" {...fieldProps('reservePrice')} />{field('reservePrice')}</Label>
          <Label htmlFor="listing-shipping-price">Flat shipping (₹)<Input id="listing-shipping-price" name="shippingPrice" inputMode="decimal" value={fields.shippingPrice} onChange={change} placeholder="0.00" {...fieldProps('shippingPrice')} /><small>Paid by the winning buyer. Pilot limit ₹1,00,000.</small>{field('shippingPrice')}</Label>
          <Label htmlFor="listing-start">Starts at<Input id="listing-start" type="datetime-local" name="startAt" value={fields.startAt} onChange={change} {...fieldProps('startAt')} />{field('startAt')}</Label>
          <Label htmlFor="listing-end">Ends at<Input id="listing-end" type="datetime-local" name="endAt" value={fields.endAt} onChange={change} {...fieldProps('endAt')} />{field('endAt')}</Label>
        </div>
        <div className="seller-wizard-actions"><span>Save as a private draft first. Publish after you review it.</span><Button className="button button-dark" disabled={busy || !verified}>{busy ? 'Saving draft…' : draftId ? 'Update draft & preview' : 'Save draft & preview'} <span aria-hidden="true">↗</span></Button></div>
      </form>}
      {stage === 'preview' && <div className="seller-preview">
        <div className="seller-preview-image">{imageUrls[0] ? <img src={imageUrls[0]} alt="Listing preview" /> : <span>C✳</span>}</div>
        <div className="seller-preview-copy"><p className="eyebrow">{fields.category.replaceAll('_', ' ')} · {fields.condition.replaceAll('_', ' ')}</p><h3>{fields.title}</h3><p>{fields.description}</p><p>{fields.city}, {fields.pincode}</p><strong>{formatMoney(rupeesToPaise(fields.startingPrice) ?? 0)} starting</strong><p>Buyer shipping: {formatMoney(shippingPreviewPaise)}</p>{fields.reservePrice && <small>Reserve price stays private from bidders.</small>}<p>Starts {new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(fields.startAt))} · Ends {new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(fields.endAt))}</p></div>
        <div className="seller-wizard-actions"><Button variant="outline" className="button button-light" onClick={() => { setStage('form'); setNotice(''); }}>Edit draft</Button><Button className="button button-dark" disabled={busy || !verified} onClick={() => void publish()}>{busy ? 'Publishing…' : 'Publish auction'} <span aria-hidden="true">↗</span></Button></div>
      </div>}
      {stage === 'published' && <div className="seller-published"><span>✳</span><p>Your auction is live on CROWD. You can view it from the marketplace.</p><Button className="button button-dark" onClick={onClose}>Done</Button></div>}
      {stage !== 'form' && stage !== 'published' && <p className="seller-draft-reminder">Your draft is saved for this signed-in session, even if you close this window.</p>}
    </Dialog>
  );
}
