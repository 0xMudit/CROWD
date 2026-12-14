import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, api, publicPractice, hasAccessToken, setAccessToken } from './api';

afterEach(() => {
  setAccessToken(null);
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('CROWD API client', () => {
  it('sends an in-memory bearer token to authenticated routes', async () => {
    setAccessToken('tab-only-token');
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ id: 'u1' }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);

    await api.me();

    const [, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(new Headers(options.headers).get('Authorization')).toBe('Bearer tab-only-token');
  });

  it('does not attach a bearer token to public requests', async () => {
    setAccessToken('tab-only-token');
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: ['art'] }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);

    await api.categories();

    const [, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(new Headers(options.headers).has('Authorization')).toBe(false);
  });

  it('serializes supported discovery filters without empty values', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [], page: 2, page_size: 12, total: 0 }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);

    await api.auctions({ q: '  radio  ', category: 'collectibles', city: '', ending_before: '2026-12-11T12:00:00.000Z', page: 2, page_size: 12 });

    const origin = publicPractice || import.meta.env.VITE_PRIVATE_BETA === 'true' ? '' : 'http://localhost:8000';
    expect(fetchMock.mock.calls[0]?.[0]).toBe(origin + '/v1/auctions?q=++radio++&category=collectibles&ending_before=2026-12-11T12%3A00%3A00.000Z&page=2&page_size=12');
  });

  it('surfaces the structured marketplace error message and details', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: { code: 409, message: 'Bid is below the current minimum', details: [{ field: 'amount_paise', message: 'too low' }] } }), { status: 409 }));
    vi.stubGlobal('fetch', fetchMock);

    await expect(api.placeBid('auction-1', 1000, 'bid-key')).rejects.toMatchObject({
      name: 'ApiError',
      message: 'Bid is below the current minimum',
      status: 409,
      details: [{ field: 'amount_paise', message: 'too low' }],
    });
  });

  it('maps standard FastAPI validation errors to field errors', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: [{ loc: ['body', 'image_urls', 0], msg: 'Image URLs must use HTTPS', type: 'value_error' }] }), { status: 422 }));
    vi.stubGlobal('fetch', fetchMock);

    await expect(api.register({ email: 'bad', password: 'password-password', display_name: 'A Buyer', phone_e164: '+919876543210' })).rejects.toMatchObject({
      message: 'Review the highlighted fields and try again.',
      status: 422,
      details: [{ field: 'image_urls', message: 'Image URLs must use HTTPS', type: 'value_error' }],
    });
  });

  it('clears the tab token and signals the app on an expired session', async () => {
    setAccessToken('expired-token');
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: { code: 401, message: 'Invalid or expired access token' } }), { status: 401 }));
    vi.stubGlobal('fetch', fetchMock);
    const expired = vi.fn();
    window.addEventListener('crowd:auth-expired', expired);

    await expect(api.me()).rejects.toBeInstanceOf(ApiError);

    expect(hasAccessToken()).toBe(false);
    expect(expired).toHaveBeenCalledOnce();
    window.removeEventListener('crowd:auth-expired', expired);
  });

  it('turns network failures into a safe retry message', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('secret transport detail')));

    await expect(api.health()).rejects.toMatchObject({
      message: 'CROWD is temporarily unreachable. Check your connection and try again.',
      status: 0,
    });
  });
});
