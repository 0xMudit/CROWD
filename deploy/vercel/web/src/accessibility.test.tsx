import axe from 'axe-core';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, type Auction } from './lib/api';
import AuctionBrowser from './components/AuctionBrowser';
import BuyerActivity from './components/BuyerActivity';
import SellerDashboard from './components/SellerDashboard';
import SellerListingWizard from './components/SellerListingWizard';

const auction: Auction = { id: 'auction-1', seller_id: 'seller-1', title: 'Vintage camera', description: 'A carefully restored camera with its original lens.', category: 'collectibles', condition: 'good', image_urls: [], city: 'Delhi', pincode: '110001', starting_price_paise: 100000, current_bid_paise: null, next_minimum_paise: 100000, bid_count: 0, status: 'active', start_at: '2026-12-11T13:00:00Z', end_at: '2026-12-13T13:00:00Z', extension_count: 0 };

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

async function expectAccessible() {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);
  const result = await axe.run(document.body, { rules: { 'color-contrast': { enabled: false } } });
  expect(result.violations.map((violation) => ({ id: violation.id, nodes: violation.nodes.map((node) => node.target) }))).toEqual([]);
}

function stubDialog() {
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value() { this.setAttribute('open', ''); } });
}

describe('CROWD marketplace accessibility', () => {
  it('keeps auction discovery controls and cards accessible', async () => {
    vi.spyOn(api, 'auctions').mockResolvedValue({ items: [auction], page: 1, page_size: 12, total: 1 });
    render(<AuctionBrowser categories={['collectibles']} isAuthenticated={false} onSignIn={vi.fn()} />);
    await screen.findByText('Vintage camera');
    await expectAccessible();
  });

  it('keeps the auction page and bid form accessible', async () => {
    stubDialog();
    vi.spyOn(api, 'auctions').mockResolvedValue({ items: [auction], page: 1, page_size: 12, total: 1 });
    vi.spyOn(api, 'auction').mockResolvedValue(auction);
    vi.spyOn(api, 'bidHistory').mockResolvedValue({ items: [] });
    vi.spyOn(api,'similar').mockResolvedValue({items:[]})
    vi.spyOn(api,'viewed').mockResolvedValue(undefined)
    vi.spyOn(api,'myWatchlist').mockResolvedValue({items:[]})
    render(<main><AuctionBrowser itemId={auction.id} categories={[]} isAuthenticated onSignIn={vi.fn()} /></main>)
    await screen.findByLabelText('Your bid (₹)');
    await expectAccessible();
  });

  it('keeps buyer activity tabs and status lists accessible', async () => {
    stubDialog();
    vi.spyOn(api, 'myWatchlist').mockResolvedValue({ items: [auction] });
    vi.spyOn(api, 'myBids').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'myOrders').mockResolvedValue({ items: [] });
    render(<BuyerActivity isAuthenticated onSignIn={vi.fn()} onClose={vi.fn()} onOpenAuction={vi.fn()} />);
    await screen.findByText('Vintage camera');
    await expectAccessible();
  });

  it('keeps seller listing fields and review form accessible', async () => {
    stubDialog();
    render(<SellerListingWizard ownerId="seller-1" categories={['collectibles']} isSellerVerified sellerKycMode="development_demo" onClose={vi.fn()} />);
    await screen.findByLabelText('Listing title');
    await expectAccessible();
  });

  it('keeps seller listings and dispatch controls accessible', async () => {
    stubDialog();
    vi.spyOn(api, 'mySellerAuctions').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'myOrders').mockResolvedValue({ items: [] });
    render(<SellerDashboard sellerId="seller-1" onClose={vi.fn()} onEditDraft={vi.fn()} onCreateListing={vi.fn()} />);
    await screen.findByText('Listings (0)');
    await expectAccessible();
  });
});
