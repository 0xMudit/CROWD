import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, api, publicPractice, type Auction } from '../lib/api';
import AuctionBrowser from './AuctionBrowser';
import BuyerActivity from './BuyerActivity';

const sample: Auction = {
  id: 'auction-1', seller_id: 'seller-1', title: 'Vintage radio', description: 'A restored radio', category: 'collectibles', condition: 'good', image_urls: [], city: 'Pune', pincode: '411001',
  starting_price_paise: 2500000, current_bid_paise: null, next_minimum_paise: 2500000, bid_count: 0, status: 'active', start_at: '2026-12-10T10:00:00Z', end_at: '2026-12-12T10:00:00Z', extension_count: 0, seller_display_name: 'Radio seller', chat_enabled:true, studio_chat:true, reserve_status: 'not_met',
};
const page = { items: [sample], page: 1, page_size: 12, total: 1 };

afterEach(() => { cleanup(); vi.restoreAllMocks(); window.history.replaceState(null, '', '/'); });

describe('AuctionBrowser', () => {
  it('opens details and requires sign-in before bidding', async () => {
    vi.spyOn(api, 'auctions').mockResolvedValue(page);
    vi.spyOn(api, 'auction').mockResolvedValue(sample);
    vi.spyOn(api, 'bidHistory').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'myWatchlist').mockResolvedValue({ items: [] });
    const onSignIn = vi.fn();
    render(<AuctionBrowser categories={['collectibles']} isAuthenticated={false} onSignIn={onSignIn} />);

    expect(await screen.findByText('Vintage radio')).toBeInTheDocument();
    expect(screen.getByText(/Pune/)).toBeInTheDocument();
    expect(screen.getByRole('link',{name:/view & bid/i})).toHaveAttribute('href','/item/'+sample.id)
    expect(screen.queryByText('Demo chat')).not.toBeInTheDocument()
    cleanup()
    vi.spyOn(api,'similar').mockResolvedValue({items:[]})
    render(<main><AuctionBrowser itemId={sample.id} categories={[]} isAuthenticated={false} onSignIn={onSignIn} /></main>)
    expect(await screen.findByRole('heading',{level:1,name:'Vintage radio'})).toBeInTheDocument()
    expect(screen.getByRole('link',{name:'Demo chat'})).toHaveAttribute('href','/messages?auction='+sample.id)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByText(/Reserve not met/)).toBeInTheDocument()
    expect(screen.getByText(/Minimum bid/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /sign in to bid/i }));
    expect(onSignIn).toHaveBeenCalledOnce();
  });

  it('links to the seller storefront from the auction page', async () => {
    vi.spyOn(api, 'auction').mockResolvedValue(sample)
    vi.spyOn(api, 'bidHistory').mockResolvedValue({items:[]})
    vi.spyOn(api, 'similar').mockResolvedValue({items:[]})
    render(<AuctionBrowser itemId={sample.id} categories={[]} isAuthenticated={false} onSignIn={vi.fn()} />)
    expect(await screen.findByRole('link',{name:/Radio seller.*Seller profile/i})).toHaveAttribute('href','/seller/'+sample.seller_id)
  })

  it('retries a network-uncertain bid with the same key and reports a replay', async () => {
    vi.spyOn(api, 'auctions').mockResolvedValue(page);
    vi.spyOn(api, 'auction').mockResolvedValue(sample);
    vi.spyOn(api, 'bidHistory').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'myWatchlist').mockResolvedValue({ items: [] });
    const placeBid = vi.spyOn(api, 'placeBid').mockRejectedValueOnce(new ApiError('offline', 0)).mockResolvedValueOnce({ bid_id: 'bid-1', auction_id: sample.id, amount_paise: 2500000, next_minimum_paise: null, end_at: sample.end_at, extension_count: 0, replayed: true });
    vi.spyOn(crypto, 'randomUUID').mockReturnValue('11111111-1111-4111-8111-111111111111');
    vi.spyOn(api,'similar').mockResolvedValue({items:[]})
    vi.spyOn(api,'viewed').mockResolvedValue(undefined)
    render(<AuctionBrowser itemId={sample.id} categories={[]} isAuthenticated onSignIn={vi.fn()} />);
    const amount = await screen.findByLabelText('Your bid (₹)');
    fireEvent.change(amount, { target: { value: '25000.00' } });
    fireEvent.click(screen.getByRole('button', { name: /Place bid/ }));
    fireEvent.click(await screen.findByRole('button', { name: 'Retry same bid safely' }));
    await screen.findByText(/Your earlier bid was already recorded/);
    expect(placeBid).toHaveBeenNthCalledWith(1, sample.id, 2500000, '11111111-1111-4111-8111-111111111111');
    expect(placeBid).toHaveBeenNthCalledWith(2, sample.id, 2500000, '11111111-1111-4111-8111-111111111111');
  });

  it('adds and removes watchlist items only after API confirmation', async () => {
    vi.spyOn(api, 'auctions').mockResolvedValue(page);
    vi.spyOn(api, 'myWatchlist').mockResolvedValue({ items: [] });
    const add = vi.spyOn(api, 'addToWatchlist').mockResolvedValue({ auction_id: sample.id, watching: true });
    const remove = vi.spyOn(api, 'removeFromWatchlist').mockResolvedValue({ auction_id: sample.id, watching: false });
    render(<AuctionBrowser categories={['collectibles']} isAuthenticated onSignIn={vi.fn()} />);

    await screen.findByText('Vintage radio');
    fireEvent.click(screen.getByRole('button', { name: 'Save Vintage radio' }));
    await screen.findByRole('button', { name: 'Unsave Vintage radio' });
    expect(add).toHaveBeenCalledWith(sample.id);
    fireEvent.click(screen.getByRole('button', { name: 'Unsave Vintage radio' }));
    await screen.findByRole('button', { name: 'Save Vintage radio' });
    expect(remove).toHaveBeenCalledWith(sample.id);
  });

  it('shows cancelled saved auctions and the latest bid with auction state', async () => {
    vi.spyOn(api, 'myWatchlist').mockResolvedValue({ items: [{ ...sample, status: 'cancelled' }] });
    vi.spyOn(api, 'myBids').mockResolvedValue({ items: [{ bid_id: 'bid-1', auction_id: sample.id, title: sample.title, amount_paise: 2_600_000, created_at: '2026-12-10T10:00:00Z', auction_status: 'cancelled', current_bid_paise: 2_600_000, end_at: sample.end_at }] });
    vi.spyOn(api, 'myOrders').mockResolvedValue({ items: [] });
    render(<BuyerActivity isAuthenticated onSignIn={vi.fn()} onClose={vi.fn()} onOpenAuction={vi.fn()} />);

    expect(await screen.findByText('Cancelled')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('tab', { name: /Your bids/ }));
    expect(await screen.findByText(/Your bid ₹26,000/)).toBeInTheDocument();
    expect(screen.getByText(/Current ₹26,000/)).toBeInTheDocument();
  });

  it('submits a seller rating only through the delivered order activity', async () => {
    vi.spyOn(api, 'myWatchlist').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'myBids').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'myOrders').mockResolvedValue({ items: [{
      id: 'order-12345678', auction_id: sample.id, buyer_id: 'buyer-1', seller_id: 'seller-1', total_paise: 2500000,
      status: 'delivered', payment_deadline: sample.end_at, created_at: sample.end_at,
      is_buyer: true, review_submitted: false,
      shipping: { full_name: 'Buyer', phone_e164: null, address: null, city: null, pincode: null },
    }] });
    const submit = vi.spyOn(api, 'submitSellerReview').mockResolvedValue({ id: 'review-1', status: 'pending', message: 'Review submitted for moderation' });
    render(<BuyerActivity isAuthenticated onSignIn={vi.fn()} onClose={vi.fn()} onOpenAuction={vi.fn()} />);

    fireEvent.click(await screen.findByRole('tab', { name: /orders/i }));
    fireEvent.change(screen.getByLabelText('Seller rating'), { target: { value: '4' } });
    fireEvent.change(screen.getByLabelText('Review (optional)'), { target: { value: 'Arrived safely.' } });
    fireEvent.click(screen.getByRole('button', { name: 'Submit rating' }));
    await screen.findByText(publicPractice ? 'Your practice review is published.' : 'Rating submitted for moderation.');
    expect(submit).toHaveBeenCalledWith('order-12345678', 4, 'Arrived safely.');
  });

  it('applies search and category filters, resets page, and updates shareable URL', async () => {
    const request = vi.spyOn(api, 'auctions').mockResolvedValue(page);
    window.history.replaceState(null, '', '/?page=3');
    const { container } = render(<header />);
    render(<AuctionBrowser searchHost={container} categories={['collectibles']} isAuthenticated={false} onSignIn={vi.fn()} />);
    expect(screen.queryByRole('region', { name: 'CROWD highlights' })).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Search auctions'), { target: { value: 'radio' } });
    fireEvent.submit(screen.getByRole('search'));
    await waitFor(() => expect(request).toHaveBeenLastCalledWith(expect.objectContaining({ q: 'radio', page: 1 })));
    fireEvent.click(screen.getByRole('button', { name: 'Filters' }));
    fireEvent.change(screen.getByLabelText('City'), { target: { value: 'Pune' } });
    fireEvent.click(screen.getByRole('button', { name: 'Done' }));
    await waitFor(() => expect(request).toHaveBeenLastCalledWith(expect.objectContaining({ q: 'radio', city: 'Pune', page: 1 })));
    fireEvent.click(screen.getByRole('button', { name: 'collectibles' }));
    await waitFor(() => expect(request).toHaveBeenLastCalledWith(expect.objectContaining({ category: 'collectibles', page: 1 })));
    expect(screen.queryByRole('region', { name: 'CROWD highlights' })).not.toBeInTheDocument();
    expect(window.location.search).toContain('q=radio');
    expect(window.location.search).toContain('category=collectibles');
    expect(window.location.search).not.toContain('page=3');
  });

  it('shows a useful empty result state and clears active filters', async () => {
    vi.spyOn(api, 'auctions').mockResolvedValue({ items: [], page: 1, page_size: 12, total: 0 });
    window.history.replaceState(null, '', '/?q=unicorn');
    render(<AuctionBrowser categories={[]} isAuthenticated={false} onSignIn={vi.fn()} />);

    expect(await screen.findByText('No live auctions found.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }));
    await waitFor(() => expect(window.location.search).toBe(''));
  });

  it('shows API errors and lets the buyer retry', async () => {
    const request = vi.spyOn(api, 'auctions').mockRejectedValueOnce(new Error('network')).mockResolvedValueOnce({ items: [], page: 1, page_size: 12, total: 0 });
    render(<AuctionBrowser categories={[]} isAuthenticated={false} onSignIn={vi.fn()} />);

    expect(await screen.findByRole('alert')).toHaveTextContent('Auctions could not be loaded');
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    expect(await screen.findByText('No live auctions found.')).toBeInTheDocument();
  });
});
