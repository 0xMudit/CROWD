import { Button } from './ui/button';
import { Input } from './ui/input';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api, publicPractice, ApiError, type CheckoutSummary } from '../lib/api';

function money(paise: number): string {
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 2 }).format(paise / 100);
}

export default function CheckoutSummary({ orderId, onClose }: { orderId: string; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [summary, setSummary] = useState<CheckoutSummary | null>(null);
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [address, setAddress] = useState('');
  const [city, setCity] = useState('');
  const [pincode, setPincode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const [paid, setPaid] = useState(false);
  const [dirty, setDirty] = useState(false);

  async function pay() {
    setBusy(true); setError(''); setNotice('');
    try {
      await api.simulatePayment(orderId);
      setPaid(true);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Could not confirm payment. Check Orders before retrying.');
    } finally { setBusy(false); }
  }

  async function refresh() {
    const next = await api.checkoutSummary(orderId);
    setSummary(next); setDirty(false);
    setFullName(next.shipping.full_name ?? '');
    setPhone(next.shipping.phone_e164 ?? '');
    setAddress(next.shipping.address ?? '');
    setCity(next.shipping.city ?? '');
    setPincode(next.shipping.pincode ?? '');
  }

  useEffect(() => {
    dialog.current?.showModal();
    void refresh().catch((reason: unknown) => setError(reason instanceof ApiError ? reason.message : 'Checkout details could not be loaded.'));
  }, [orderId]);

  async function saveAddress(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(''); setNotice('');
    try {
      await api.saveShipping(orderId, { full_name: fullName.trim(), phone_e164: phone, address: address.trim(), city: city.trim(), pincode });
      await refresh(); setNotice('Delivery address saved. Review your total below.');
    } catch (reason) { setError(reason instanceof ApiError ? reason.message : 'The delivery address could not be saved.'); }
    finally { setBusy(false); }
  }

  return (
    <dialog ref={dialog} className="buyer-activity-dialog checkout-dialog" aria-labelledby="checkout-title" onCancel={(event) => { event.preventDefault(); onClose(); }} onClose={onClose}>
      <button className="buyer-activity-close icon-button" aria-label="Close checkout summary" onClick={() => dialog.current?.close()}>×</button>
      <p className="eyebrow">ONE LAST LOOK</p><h2 id="checkout-title">Review your order.</h2>
      <p className="dialog-copy">{publicPractice ? 'Practice order. No payment or address required.' : 'Your address and the complete INR total, before secure payment.'}</p>
      {error && <p className="form-message form-error" role="alert">{error}</p>}
      {notice && <p className="form-message form-success" role="status">{notice}</p>}
      {paid ? <p className="form-message form-success" role="status">Simulated payment complete. No money moved. No real items will ship.</p> : !summary ? error ? <Button variant="outline" className="button button-light" onClick={() => { setError(''); void refresh().catch(() => setError('Could not reload checkout.')); }}>Retry</Button> : <p role="status">Loading checkout…</p> : <>
        {!publicPractice && <form onChange={() => setDirty(true)} className="checkout-address-form" onSubmit={(event) => void saveAddress(event)}>
          <h3>Delivery address</h3>
          <label>Full name<Input disabled={busy} autoComplete="name" required minLength={2} maxLength={100} value={fullName} onChange={(event) => setFullName(event.target.value)} /></label>
          <label>Indian mobile<Input type="tel" inputMode="tel" disabled={busy} autoComplete="tel" required pattern="\+91[6-9][0-9]{9}" placeholder="+919876543210" value={phone} onChange={(event) => setPhone(event.target.value)} /></label>
          <label>Address<textarea disabled={busy} autoComplete="street-address" required minLength={8} maxLength={500} rows={2} value={address} onChange={(event) => setAddress(event.target.value)} /></label>
          <div><label>City<Input disabled={busy} autoComplete="address-level2" required minLength={2} maxLength={80} value={city} onChange={(event) => setCity(event.target.value)} /></label><label>PIN code<Input inputMode="numeric" disabled={busy} autoComplete="postal-code" required pattern="[1-9][0-9]{5}" maxLength={6} value={pincode} onChange={(event) => setPincode(event.target.value)} /></label></div>
          <Button variant="outline" className="button button-light" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save address & recalculate'}</Button>
        </form>}
        <section className="checkout-breakdown" aria-label="Order price breakdown">
          <h3>Price details</h3>
          <p><span>Winning item</span><strong>{money(summary.breakdown.item_price_paise)}</strong></p>
          <p><span>Seller shipping</span><strong>{money(summary.breakdown.shipping_paise)}</strong></p>
          <p><span>CROWD fee</span><strong>{money(summary.breakdown.platform_fee_paise)}</strong></p>
          <p><span>Tax <small>(not configured for pilot)</small></span><strong>{money(summary.breakdown.tax_paise)}</strong></p>
          <p className="checkout-total"><span>Total due</span><strong>{money(summary.breakdown.total_paise)}</strong></p>
          <small>Prices are server-calculated in INR. This pilot currently adds seller flat shipping only.</small>
          {!publicPractice && <p className={summary.checkout_eligible ? 'checkout-ready' : 'checkout-incomplete'} role="status">{summary.checkout_eligible ? 'Address and total are ready for secure checkout.' : summary.missing_shipping_fields.length ? `Add the required address details: ${summary.missing_shipping_fields.join(', ')}.` : 'This order is no longer payable.'}</p>}
          {summary.simulation_available && (publicPractice || summary.checkout_eligible) && <>
            <small>{dirty ? 'Save your changes before paying.' : 'Practice order only. No charge or real shipment.'}</small>
            <button type="button" className="button button-dark button-wide" disabled={dirty || busy} onClick={() => void pay()}>
              Simulate payment of {money(summary.breakdown.total_paise)}
            </button>
          </>}
        </section>
      </>}
    </dialog>
  );
}
