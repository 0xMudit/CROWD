import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, type Auction } from '../lib/api';
import AuctionBrowser from './AuctionBrowser';

const sample: Auction = {
  id: 'auction-1', seller_id: 'seller-1', title: 'Vintage radio', description: 'A restored radio', category: 'collectibles', condition: 'good', image_urls: [], city: 'Pune', pincode: '411001',
  starting_price_paise: 100000, current_bid_paise: null, next_minimum_paise: 105000, bid_count: 0, status: 'active', start_at: '2026-12-10T10:00:00Z', end_at: '2026-12-12T10:00:00Z', extension_count: 0,
};
const page = { items: [sample], page: 1, page_size: 12, total: 1 };

afterEach(() => { cleanup(); vi.restoreAllMocks(); window.history.replaceState(null, '', '/'); });

describe('AuctionBrowser', () => {
  it('renders live auction data and signs-in before bidding', async () => {
    vi.spyOn(api, 'auctions').mockResolvedValue(page);
    const onSignIn = vi.fn();
    render(<AuctionBrowser categories={['collectibles']} onSignIn={onSignIn} />);

    expect(await screen.findByText('Vintage radio')).toBeInTheDocument();
    expect(screen.getByText(/Pune/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /bid now/i }));
    expect(onSignIn).toHaveBeenCalledOnce();
  });

  it('applies search and category filters, resets page, and updates shareable URL', async () => {
    const request = vi.spyOn(api, 'auctions').mockResolvedValue(page);
    window.history.replaceState(null, '', '/?page=3');
    render(<AuctionBrowser categories={['collectibles']} onSignIn={vi.fn()} />);

    fireEvent.change(screen.getByLabelText('Search auctions'), { target: { value: 'radio' } });
    fireEvent.change(screen.getByLabelText('City'), { target: { value: 'Pune' } });
    fireEvent.submit(screen.getByRole('search'));
    await waitFor(() => expect(request).toHaveBeenLastCalledWith(expect.objectContaining({ q: 'radio', city: 'Pune', page: 1 })));
    fireEvent.click(screen.getByRole('button', { name: 'collectibles' }));
    await waitFor(() => expect(request).toHaveBeenLastCalledWith(expect.objectContaining({ category: 'collectibles', page: 1 })));
    expect(window.location.search).toContain('q=radio');
    expect(window.location.search).toContain('category=collectibles');
    expect(window.location.search).not.toContain('page=3');
  });

  it('shows a useful empty result state and clears active filters', async () => {
    vi.spyOn(api, 'auctions').mockResolvedValue({ items: [], page: 1, page_size: 12, total: 0 });
    window.history.replaceState(null, '', '/?q=unicorn');
    render(<AuctionBrowser categories={[]} onSignIn={vi.fn()} />);

    expect(await screen.findByText('No live auctions found.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }));
    await waitFor(() => expect(window.location.search).toBe(''));
  });

  it('shows API errors and lets the buyer retry', async () => {
    const request = vi.spyOn(api, 'auctions').mockRejectedValueOnce(new Error('network')).mockResolvedValueOnce({ items: [], page: 1, page_size: 12, total: 0 });
    render(<AuctionBrowser categories={[]} onSignIn={vi.fn()} />);

    expect(await screen.findByRole('alert')).toHaveTextContent('Auctions could not be loaded');
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    expect(await screen.findByText('No live auctions found.')).toBeInTheDocument();
  });
});
