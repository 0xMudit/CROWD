import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, type Auction } from '../lib/api';
import SellerListingWizard from './SellerListingWizard';

const auction: Auction = {
  id: 'draft-1', seller_id: 'seller-1', title: 'Camera from Delhi', description: 'A carefully kept camera with its original lens.', category: 'collectibles', condition: 'good', image_urls: ['https://example.com/camera.jpg'], city: 'Delhi', pincode: '110001',
  starting_price_paise: 100000, current_bid_paise: null, next_minimum_paise: 100000, bid_count: 0, status: 'draft', start_at: '2027-01-01T00:00:00Z', end_at: '2027-01-03T00:00:00Z', extension_count: 0,
};

afterEach(() => { cleanup(); vi.restoreAllMocks(); sessionStorage.clear(); });

describe('SellerListingWizard', () => {
  it('keeps invalid draft entries and does not call the API until local validation passes', async () => {
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value() { this.setAttribute('open', ''); } });
    const create = vi.spyOn(api, 'createAuction');
    render(<SellerListingWizard ownerId="seller-1" categories={['collectibles']} isSellerVerified sellerKycMode="development_demo" onClose={vi.fn()} />);

    fireEvent.change(screen.getByLabelText('Listing title'), { target: { value: 'My camera' } });
    fireEvent.click(screen.getByRole('button', { name: /save draft & preview/i }));
    await screen.findByText('Review 5 fields before saving.');
    const summary = screen.getByRole('alert');
    expect(summary).toHaveFocus();
    expect(screen.getByLabelText(/^Description/)).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByLabelText(/^Description/)).toHaveAttribute('aria-describedby', 'seller-error-description');
    fireEvent.click(screen.getByRole('link', { name: /description:/i }));
    expect(screen.getByLabelText(/^Description/)).toHaveFocus();
    expect(screen.getByLabelText('Listing title')).toHaveValue('My camera');
    expect(create).not.toHaveBeenCalled();
  });

  it('runs sandbox verification, saves a valid draft, and publishes only from preview', async () => {
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value() { this.setAttribute('open', ''); } });
    vi.spyOn(api, 'verifySellerDemo').mockResolvedValue({ is_seller_verified: true, notice: 'Sandbox verified.' });
    const create = vi.spyOn(api, 'createAuction').mockResolvedValue(auction);
    const publish = vi.spyOn(api, 'publishAuction').mockResolvedValue({ ...auction, status: 'active' });
    render(<SellerListingWizard ownerId="seller-2" categories={['collectibles']} isSellerVerified={false} sellerKycMode="development_demo" onClose={vi.fn()} />);

    fireEvent.click(screen.getByRole('button', { name: 'Run development demo' }));
    await screen.findByText('Sandbox verified.');
    fireEvent.change(screen.getByLabelText('Listing title'), { target: { value: 'Camera from Delhi' } });
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'A carefully kept camera with its original lens.' } });
    fireEvent.change(screen.getByLabelText('Image links'), { target: { value: 'https://example.com/camera.jpg' } });
    fireEvent.change(screen.getByLabelText('City'), { target: { value: 'Delhi' } });
    fireEvent.change(screen.getByLabelText('PIN code'), { target: { value: '110001' } });
    fireEvent.change(screen.getByLabelText('Starting price (₹)'), { target: { value: '1000' } });
    fireEvent.change(screen.getByLabelText('Reserve (optional, ₹)'), { target: { value: '1200' } });
    fireEvent.click(screen.getByRole('button', { name: /save draft & preview/i }));

    await screen.findByText('Take one last look.');
    expect(create).toHaveBeenCalledWith(expect.objectContaining({ starting_price_paise: 100000, reserve_price_paise: 120000, image_urls: ['https://example.com/camera.jpg'] }));
    expect(publish).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: /publish auction/i }));
    await screen.findByText('Your find is live.');
    expect(publish).toHaveBeenCalledWith('draft-1');
  });

  it('opens the hosted provider flow and unlocks the seller after status reconciliation', async () => {
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value() { this.setAttribute('open', ''); } });
    vi.spyOn(api, 'startSellerVerification').mockResolvedValue({ status: 'pending', session_url: 'https://verify.example/session/opaque' });
    vi.spyOn(api, 'sellerVerification').mockResolvedValue({ status: 'verified', is_seller_verified: true, reason_code: null });
    render(<SellerListingWizard ownerId="seller-hosted" categories={['collectibles']} isSellerVerified={false} sellerKycMode="hosted" onClose={vi.fn()} />);

    fireEvent.click(screen.getByRole('button', { name: 'Start verification' }));
    expect(await screen.findByRole('link', { name: /continue secure verification/i })).toHaveAttribute('href', 'https://verify.example/session/opaque');
    fireEvent.click(screen.getByRole('button', { name: 'I completed verification' }));
    await screen.findByText('Seller verification is complete.');
    expect(screen.getByRole('button', { name: /save draft & preview/i })).toBeEnabled();
  });

  it('updates an existing saved draft before previewing it', async () => {
    Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value() { this.setAttribute('open', ''); } });
    const fields = { title: 'Camera from Delhi', description: 'A carefully kept camera with its original lens.', category: 'collectibles', condition: 'good', imageUrls: 'https://example.com/camera.jpg', city: 'Delhi', pincode: '110001', startingPrice: '1000', reservePrice: '', startAt: '2027-01-01T00:00', endAt: '2027-01-03T00:00' };
    sessionStorage.setItem('crowd:seller-draft:seller-3', JSON.stringify({ fields, draftId: 'draft-1' }));
    const update = vi.spyOn(api, 'updateAuction').mockResolvedValue(auction);
    render(<SellerListingWizard ownerId="seller-3" categories={['collectibles']} isSellerVerified sellerKycMode="development_demo" onClose={vi.fn()} />);

    fireEvent.change(screen.getByLabelText('City'), { target: { value: 'Mumbai' } });
    fireEvent.click(screen.getByRole('button', { name: /update draft & preview/i }));
    await waitFor(() => expect(update).toHaveBeenCalledWith('draft-1', expect.objectContaining({ city: 'Mumbai' })));
  });
});
