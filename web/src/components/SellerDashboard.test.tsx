import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, type Auction, type Order } from '../lib/api';
import SellerDashboard from './SellerDashboard';

const draft: Auction = { id: 'draft-1', seller_id: 'seller-1', title: 'Draft camera listing', description: 'A well cared for camera with a lens.', category: 'collectibles', condition: 'good', image_urls: [], city: 'Delhi', pincode: '110001', starting_price_paise: 100000, current_bid_paise: null, next_minimum_paise: 100000, bid_count: 0, status: 'draft', start_at: '2027-01-01T00:00:00Z', end_at: '2027-01-03T00:00:00Z', extension_count: 0, reserve_price_paise: 150000 };
const active: Auction = { ...draft, id: 'active-1', title: 'Live camera listing', status: 'active', bid_count: 2, reserve_price_paise: null };
const paidOrder: Order = { id: 'order-1', auction_id: active.id, buyer_id: 'buyer-1', seller_id: 'seller-1', total_paise: 250000, status: 'paid', payment_deadline: '2026-12-13T00:00:00Z', created_at: '2026-12-11T00:00:00Z', shipping: { full_name: 'Buyer Name', phone_e164: '+919876543210', address: '12 Example Road, Delhi', city: 'Delhi', pincode: '110001' } };

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe('SellerDashboard', () => {
  it('shows owned listings and does not offer cancellation after bidding starts', async () => {
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value() { this.setAttribute('open', ''); } });
    vi.spyOn(api, 'mySellerAuctions').mockResolvedValue({ items: [draft, active] });
    vi.spyOn(api, 'myOrders').mockResolvedValue({ items: [] });
    const onEditDraft = vi.fn();
    render(<SellerDashboard sellerId="seller-1" onClose={vi.fn()} onEditDraft={onEditDraft} onCreateListing={vi.fn()} />);

    expect(await screen.findByText('Live camera listing')).toBeInTheDocument();
    expect(screen.getByText('Bids received · cancellation unavailable')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Cancel auction' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Edit draft' }));
    expect(onEditDraft).toHaveBeenCalledWith(draft);
  });

  it('marks a paid seller order shipped only after API confirmation', async () => {
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value() { this.setAttribute('open', ''); } });
    vi.spyOn(api, 'mySellerAuctions').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'myOrders').mockResolvedValue({ items: [paidOrder, { ...paidOrder, id: 'buyer-order', seller_id: 'someone-else' }] });
    const updateShipment = vi.spyOn(api, 'updateShipment').mockResolvedValue({ ...paidOrder, status: 'shipped', shipment: { carrier: 'blue-dart', tracking_reference: 'IN123456789', status: 'shipped', updated_at: null } });
    render(<SellerDashboard sellerId="seller-1" onClose={vi.fn()} onEditDraft={vi.fn()} onCreateListing={vi.fn()} />);

    fireEvent.click(screen.getByRole('tab', { name: /Orders/ }));
    const input = await screen.findByLabelText('Tracking code for order-1');
    expect(screen.queryByLabelText('Tracking code for buyer-order')).not.toBeInTheDocument();
    fireEvent.change(input, { target: { value: 'IN123456789' } });
    fireEvent.change(screen.getByLabelText('Carrier for order-1'), { target: { value: 'Blue Dart' } });
    fireEvent.click(screen.getByRole('button', { name: 'Mark shipped' }));

    await waitFor(() => expect(updateShipment).toHaveBeenCalledWith('order-1', 'Blue Dart', 'IN123456789'));
    expect(await screen.findByText('Shipped')).toBeInTheDocument();
  });

  it('confirms cancellation only for an active listing without bids', async () => {
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value() { this.setAttribute('open', ''); } });
    vi.spyOn(api, 'mySellerAuctions').mockResolvedValue({ items: [{ ...active, bid_count: 0 }] });
    vi.spyOn(api, 'myOrders').mockResolvedValue({ items: [] });
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    const cancel = vi.spyOn(api, 'cancelAuction').mockResolvedValue({ id: active.id, status: 'cancelled' });
    render(<SellerDashboard sellerId="seller-1" onClose={vi.fn()} onEditDraft={vi.fn()} onCreateListing={vi.fn()} />);

    await screen.findByRole('button', { name: 'Cancel auction' });
    fireEvent.click(screen.getByRole('button', { name: 'Cancel auction' }));
    await waitFor(() => expect(cancel).toHaveBeenCalledWith(active.id));
    expect(await screen.findByText('Cancelled')).toBeInTheDocument();
  });
});
