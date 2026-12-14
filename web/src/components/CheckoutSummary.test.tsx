import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, publicPractice, type CheckoutSummary } from '../lib/api';
import CheckoutSummaryDialog from './CheckoutSummary';

const base: CheckoutSummary = {
  order_id: 'order-1', currency: 'INR',
  breakdown: { item_price_paise: 250000, shipping_paise: 15000, platform_fee_paise: 0, tax_paise: 0, total_paise: 265000 },
  shipping: { full_name: null, phone_e164: null, address: null, city: null, pincode: null },
  missing_shipping_fields: ['full_name', 'phone_e164', 'address', 'city', 'pincode'],
  checkout_eligible: false, payment_deadline: '2026-12-13T00:00:00Z',
  pricing_policy: 'seller_flat_shipping_v1_no_platform_fee_tax_unconfigured',
};

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe('CheckoutSummary', () => {
  it(publicPractice ? 'shows totals without requesting a practice shipping address' : 'shows server totals and saves an address before marking checkout eligible', async () => {
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value() { this.setAttribute('open', ''); } });
    const summary = vi.spyOn(api, 'checkoutSummary').mockResolvedValueOnce(base).mockResolvedValueOnce({
      ...base,
      shipping: { full_name: 'Buyer Name', phone_e164: '+919876543210', address: '14 Market Road', city: 'Mumbai', pincode: '400001' },
      missing_shipping_fields: [], checkout_eligible: true,
    });
    const save = vi.spyOn(api, 'saveShipping').mockResolvedValue({} as never);
    render(<CheckoutSummaryDialog orderId="order-1" onClose={vi.fn()} />);

    expect(await screen.findByText('₹2,650.00')).toBeInTheDocument();
    if (publicPractice) {
      expect(screen.getByText('Practice order. No payment or address required.')).toBeInTheDocument();
      expect(screen.queryByLabelText('Full name')).not.toBeInTheDocument();
      expect(save).not.toHaveBeenCalled();
      return;
    }
    expect(screen.getByText(/Add the required address details/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Buyer Name' } });
    fireEvent.change(screen.getByLabelText('Indian mobile'), { target: { value: '+919876543210' } });
    fireEvent.change(screen.getByLabelText('Address'), { target: { value: '14 Market Road' } });
    fireEvent.change(screen.getByLabelText('City'), { target: { value: 'Mumbai' } });
    fireEvent.change(screen.getByLabelText('PIN code'), { target: { value: '400001' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save address & recalculate' }));

    await waitFor(() => expect(save).toHaveBeenCalledWith('order-1', {
      full_name: 'Buyer Name', phone_e164: '+919876543210', address: '14 Market Road', city: 'Mumbai', pincode: '400001',
    }));
    expect(await screen.findByText('Address and total are ready for secure checkout.')).toBeInTheDocument();
    expect(summary).toHaveBeenCalledTimes(2);
  });
});
