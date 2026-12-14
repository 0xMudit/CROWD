import { discovery } from '../../../mobile/shared/discovery';
export interface ApiErrorDetail {
  field?: string;
  message?: string;
  type?: string;
}

export interface ApiErrorBody {
  detail?: string | Array<{ loc?: unknown[]; msg?: string; type?: string }>;
  error?: {
    code?: number;
    message?: string;
    details?: ApiErrorDetail[];
  };
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly details?: ApiErrorDetail[]) {
    super(message);
    this.name = "ApiError";
  }
}

export type Role='buyer'|'seller'|'admin';
export interface User {
  demo_role:Role;
  wallet_address:string|null;
  id: string;
  email: string;
  display_name: string;
  city: string | null;
  pincode: string | null;
  uploads_enabled?: boolean;
  is_seller_verified: boolean;
  seller_verification_status: 'not_started' | 'pending' | 'verified' | 'rejected' | 'expired' | 'provider_timeout' | 'manual_review';
  seller_kyc_mode: 'hosted' | 'development_demo' | 'unavailable';
  created_at: string;
}

export interface AuthToken {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user_id: string;
}

export interface RegisterInput {
  email: string;
  password: string;
  display_name: string;
  phone_e164: string;
  city?: string;
  pincode?: string;
}

export interface VerificationStart {
  message: string;
  retry_after_seconds: number;
  verification_session: string;
  dev_codes?: { email?: string; phone?: string } | null;
}

export interface VerificationResult {
  email_verified: boolean;
  phone_verified: boolean;
  complete: boolean;
  access_token?: string;
  token_type?: 'bearer';
  expires_in?: number;
  user_id?: string;
}

export interface LoginInput {
  email: string;
  password: string;
}

export interface AuctionDraftInput {
  title: string;
  description: string;
  category: string;
  condition: string;
  image_urls: string[];
  city: string;
  pincode: string;
  starting_price_paise: number;
  shipping_paise?: number;
  reserve_price_paise?: number;
  start_at: string;
  end_at: string;
}

export type AuctionStatus = "draft" | "active" | "ended" | "cancelled";

export interface Auction {
  id: string;
  seller_id: string;
  title: string;
  description: string;
  category: string;
  condition: string;
  image_urls: string[];
  city: string;
  pincode: string;
  starting_price_paise: number;
  shipping_paise?: number;
  current_bid_paise: number | null;
  next_minimum_paise: number | null;
  bid_count: number;
  status: AuctionStatus;
  start_at: string;
  end_at: string;
  extension_count: number;
  seller_display_name?: string;
  chat_enabled?:boolean;
  studio_chat?:boolean;
  reserve_status?: "no_reserve" | "not_met" | "met";
  reserve_price_paise?: number | null;
}

export interface AuctionPage {
  items: Auction[];
  page: number;
  page_size: number;
  total: number;
}

export interface BidResult {
  bid_id: string;
  auction_id: string;
  amount_paise: number;
  next_minimum_paise: number | null;
  end_at: string;
  extension_count: number;
  replayed?: boolean;
}

export interface BidHistoryItem {
  amount_paise: number;
  created_at: string;
  bidder: string;
}

export interface UserBid {
  bid_id: string;
  auction_id: string;
  title: string;
  amount_paise: number;
  created_at: string;
  auction_status?: AuctionStatus;
  current_bid_paise?: number | null;
  end_at?: string;
}

export interface Order {
  id: string;
  auction_id: string;
  buyer_id: string;
  seller_id: string;
  total_paise: number;
  price_breakdown?: { item_price_paise: number; shipping_paise: number; platform_fee_paise: number; tax_paise: number; total_paise: number; currency: string };
  status: "awaiting_payment" | "paid" | "shipped" | "delivered" | "cancelled" | "refunded";
  is_buyer?: boolean;
  review_submitted?: boolean;
  payment_deadline: string;
  created_at: string | null;
  shipping: {
    full_name: string | null;
    phone_e164: string | null;
    address: string | null;
    city: string | null;
    pincode: string | null;
  };
  shipment?: { carrier: string; tracking_reference: string; status: string; updated_at: string | null } | null;
}

export interface CheckoutSummary {
  order_id: string;
  currency: string;
  breakdown: { item_price_paise: number; shipping_paise: number; platform_fee_paise: number; tax_paise: number; total_paise: number };
  shipping: Order['shipping'];
  missing_shipping_fields: string[];
  simulation_available?: boolean;
  checkout_eligible: boolean;
  payment_deadline: string;
  pricing_policy: string;
}

export interface SellerReview {
  id: string;
  auction_title: string;
  rating: number;
  review_text: string;
  created_at: string;
  reviewer_label: 'Verified buyer' | 'Practice buyer';
  auction_id?: string;
}

export interface SellerProfile {
  seller_id: string;
  display_name: string;
  city: string | null;
  is_seller_verified: boolean;
  completed_sales_count: number;
  rating_count: number;
  average_rating: number | null;
  reviews: SellerReview[];
}

export interface Page<T> {
  items: T[];
}

export const publicPractice = import.meta.env.VITE_PUBLIC_PRACTICE === "true";
const API_BASE_URL = publicPractice || import.meta.env.VITE_PRIVATE_BETA === "true" ? "" : (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");
let accessToken: string | null = publicPractice ? sessionStorage.getItem("crowd-guest") : null;

export function setAccessToken(token: string | null): void {
  discovery.reset();
  accessToken = token;
  if (publicPractice) {
    if (token) sessionStorage.setItem("crowd-guest", token);
    else sessionStorage.removeItem("crowd-guest");
  }
}

export function hasAccessToken(): boolean {
  return accessToken !== null;
}

export async function request<T>(
  path: string,
  options: RequestInit & { authenticated?: boolean } = {},
): Promise<T> {
  const { authenticated = true, ...init } = options;
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (authenticated && accessToken) headers.set("Authorization", `Bearer ${accessToken}`);

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers });
  } catch {
    throw new ApiError("CROWD is temporarily unreachable. Check your connection and try again.", 0);
  }

  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as ApiErrorBody;
    if (response.status === 401 && authenticated && accessToken) {
      setAccessToken(null);
      if (typeof window !== "undefined") window.dispatchEvent(new Event("crowd:auth-expired"));
    }
    const validationDetails = Array.isArray(body.detail) ? body.detail.map((item) => ({
      field: item.loc?.find((part) => part !== 'body') == null ? undefined : String(item.loc.find((part) => part !== 'body')),
      message: item.msg, type: item.type,
    })) : undefined;
    const details = body.error?.details ?? validationDetails;
    const detailMessage = typeof body.detail === 'string' ? body.detail : undefined;
    throw new ApiError(body.error?.message ?? detailMessage ?? (details?.length ? 'Review the highlighted fields and try again.' : "The request could not be completed."), response.status, details);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export type Suggestion = { id:string; title:string; image_urls:string[]; price_paise:number; reason:string; end_at:string };
export type Insight = {gross_paise:number;paid:number;ended:number;bids:number;bidders:number;live_saves:number;categories:{category:string;bids:number}[]};
export type Match = {id:string;title:string;city:string;price_paise:number;image_urls:string[]};
export type Review = {example:string[];registry:{name:string;version:number;run:string;training:number;holdout:number};flags:{auction_id:string;bids:number;bidders:number;reasons:string[]}[];relationships:{seller_ref:string;bidder_refs:string[];shared_lots:number;paired_bids:number;signal:string}[];experiment:{variant:string;accounts:number;opened:number}[];synthetic_mae_paise:Record<string,number>;synthetic_p90_error_paise:Record<string,number>;synthetic_holdout_coverage:Record<string,number>};
export const api = {
  insights:()=>request<Insight>('/v1/discovery/seller'),
  reviewSignals:()=>request<Review>('/v1/discovery/review'),
  pickOpened:(id:string)=>request<void>('/v1/discovery/opened/'+encodeURIComponent(id),{method:'POST'}),
  concepts:(q:string)=>request<{items:Match[]}>('/v1/discovery/search?q='+encodeURIComponent(q),{authenticated:false}),
  visual:(file:File)=>{const body=new FormData();body.append('file',file);return request<{items:Match[]}>('/v1/discovery/visual',{method:'POST',body})},
  accountPicks: () => request<{enabled:boolean; items:Suggestion[]}>('/v1/discovery/picks'),
  setDiscovery: (enabled:boolean) => request<{enabled:boolean}>('/v1/discovery/preferences',{method:'PUT',body:JSON.stringify({enabled})}),
  viewed: (id:string) => request<void>('/v1/discovery/views/'+encodeURIComponent(id),{method:'POST'}),
  similar: (id:string) => request<{items:Suggestion[]}>('/v1/discovery/similar/'+encodeURIComponent(id),{authenticated:false}),
  forecast: (category:string,condition:string,starting_price_paise:number) => request<{source:string; sample_count:number; final_paise:number; lower_paise:number; upper_paise:number; absolute_error_p90_paise:number; holdout_coverage:number}>('/v1/discovery/forecast',{method:'POST',body:JSON.stringify({category,condition,starting_price_paise})}),
  uploadPhoto: async (file: File) => {
    const form = await request<{local?:boolean; key:string; url:string; fields:Record<string,string>}>('/v1/media/uploads', {
      method: 'POST', body: JSON.stringify({filename:file.name,mime:file.type,size:file.size}),
    });
    const body = new FormData();
    if (form.local) {
      body.append('file', file);
      return (await request<{url:string}>('/v1/media/local', {method:'POST', body})).url;
    }
    for (const [key,value] of Object.entries(form.fields)) body.append(key,value);
    body.append('file', file);
    const response = await fetch(form.url, {method:'POST',body,credentials:'omit'});
    if (!response.ok) throw new Error('Upload failed.');
    for (let attempt = 0; attempt < 30; attempt++) {
      try {
        const result = await request<{url:string}>('/v1/media/approve', {method:'POST', body:JSON.stringify({key:form.key})});
        return result.url;
      } catch (error) {
        if (!(error instanceof ApiError) || error.status !== 409) throw error;
        await new Promise(resolve => window.setTimeout(resolve,3000));
      }
    }
    throw new Error('Scan timed out. Try the photo again.');
  },
  upgrade:()=>request('/v1/practice/upgrade',{method:'POST'}),
  newKey:()=>request<{code:string}>('/v1/practice/key',{method:'POST'}),
  resume:(code:string)=>request<{access_token:string}>('/v1/practice/resume',{method:'POST',body:JSON.stringify({code}),authenticated:false}),
  catalog:()=>request<{items:{title:string;category:string;image:string;price:number}[]}>('/v1/practice/catalog'),
  listings:(page=0)=>request<{more:boolean;items:{title:string;id:string;end_at:string;category:string;price:number;start:number;image:string;condition:string;status:string;bid:boolean;order:string|null}[]}>('/v1/practice/listings?page='+page),
  manage:(id:string,action:'price'|'cancel',price?:number)=>request('/v1/practice/listings/'+id,{method:'POST',body:JSON.stringify({action,price})}),
  challenge:(network:string,address:string,chain:number)=>request<{message:string}>('/v1/wallet/challenge',{method:'POST',authenticated:false,body:JSON.stringify({network,address,chain})}),
  prove:(signature:string)=>request<{access_token:string}>('/v1/wallet/verify',{method:'POST',authenticated:false,body:JSON.stringify({signature})}),
  publishProduct:(data:object)=>request<{id:string}>('/v1/practice/listings',{method:'POST',body:JSON.stringify(data)}),
  publishDemo:(item:number,condition:string,price:number,minutes:number)=>request<{id:string}>('/v1/practice/listings',{method:'POST',body:JSON.stringify({item,condition,price,minutes})}),
  guest: (role:Role='buyer') => request<{ access_token: string }>("/v1/practice/guest?role="+role, { method: "POST", authenticated: false }),
  seed: (scenario: string, category: string, count: number) =>
    request<{ created: number }>("/v1/practice/seed", {
      method: "POST", body: JSON.stringify({ scenario, category: category || null, count }),
    }),
  health: () => request<{ status: string; database?: string }>("/health/ready", { authenticated: false }),
  register: (input: RegisterInput) =>
    request<VerificationStart>(
      "/v1/auth/register",
      { method: "POST", body: JSON.stringify(input), authenticated: false },
    ),
  resendVerification: (email: string, phone_e164: string) =>
    request<VerificationStart>("/v1/auth/verification/resend", {
      method: "POST", body: JSON.stringify({ email, phone_e164 }), authenticated: false,
    }),
  confirmVerification: (verification_session: string, channel: 'email' | 'phone', code: string) =>
    request<VerificationResult>("/v1/auth/verification/confirm", {
      method: "POST", body: JSON.stringify({ verification_session, channel, code }), authenticated: false,
    }),
  verifySellerDemo: (pan: string) => request<{ is_seller_verified: boolean; notice: string }>('/v1/seller/verification/demo', { method: 'POST', body: JSON.stringify({ pan }) }),
  startSellerVerification: () => request<{ status: string; session_url?: string; is_seller_verified?: boolean }>('/v1/seller/verification/session', { method: 'POST' }),
  sellerVerification: () => request<{ status: string; is_seller_verified: boolean; reason_code: string | null }>('/v1/seller/verification'),
  sellerProfile: (id: string) => request<SellerProfile>(`/v1/sellers/${encodeURIComponent(id)}`, { authenticated: false }),
  submitSellerReview: (orderId: string, rating: number, review_text: string) => request<{ id: string; status: string; message: string }>(`/v1/orders/${encodeURIComponent(orderId)}/seller-review`, { method: 'POST', body: JSON.stringify({ rating, review_text }) }),
  reportSellerReview: (reviewId: string, reason_code: string, details: string) => request<{ id: string; status: string; review_hidden_for_moderation: boolean }>(`/v1/seller-reviews/${encodeURIComponent(reviewId)}/reports`, { method: 'POST', body: JSON.stringify({ reason_code, details }) }),
  createAuction: (input: AuctionDraftInput) => request<Auction>('/v1/auctions', { method: 'POST', body: JSON.stringify(input) }),
  updateAuction: (id: string, input: AuctionDraftInput) => request<Auction>(`/v1/auctions/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(input) }),
  publishAuction: (id: string) => request<Auction>(`/v1/auctions/${encodeURIComponent(id)}/publish`, { method: 'POST' }),
  login: (input: LoginInput) =>
    request<AuthToken>("/v1/auth/token", {
      method: "POST",
      body: JSON.stringify(input),
      authenticated: false,
    }),
  me: () => request<User>("/v1/me"),
  categories: () => request<Page<string>>("/v1/categories", { authenticated: false }),
  mySellerAuctions: () => request<Page<Auction>>("/v1/me/seller/auctions"),
  cancelAuction: (id: string) => request<{ id: string; status: AuctionStatus }>(`/v1/auctions/${encodeURIComponent(id)}/cancel`, { method: "POST" }),
  auctions: (filters: { q?: string; category?: string; city?: string; condition?: string; min_price?: number; max_price?: number; sort?: string; ending_before?: string; page?: number; page_size?: number } = {}) => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(filters)) {
      if (value !== undefined && value !== "") query.set(key, String(value));
    }
    const suffix = query.size ? `?${query.toString()}` : "";
    return request<AuctionPage>(`/v1/auctions${suffix}`, { authenticated: false });
  },
  auction: (id: string) => request<Auction>(`/v1/auctions/${encodeURIComponent(id)}`, { authenticated: false }),
  bidHistory: (id: string) => request<Page<BidHistoryItem>>(`/v1/auctions/${encodeURIComponent(id)}/bids`, { authenticated: false }),
  placeBid: (id: string, amount_paise: number, idempotencyKey: string) =>
    request<BidResult>(`/v1/auctions/${encodeURIComponent(id)}/bids`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify({ amount_paise }),
    }),
  addToWatchlist: (id: string) =>
    request<{ auction_id: string; watching: boolean }>(`/v1/auctions/${encodeURIComponent(id)}/watchlist`, { method: "PUT" }),
  removeFromWatchlist: (id: string) =>
    request<{ auction_id: string; watching: boolean }>(`/v1/auctions/${encodeURIComponent(id)}/watchlist`, { method: "DELETE" }),
  myWatchlist: () => request<Page<Auction>>("/v1/me/watchlist"),
  myBids: () => request<Page<UserBid>>("/v1/me/bids"),
  myOrders: () => request<Page<Order>>("/v1/me/orders"),
  simulatePayment: (id: string) => request<Order>(publicPractice ? `/v1/practice/pay/${encodeURIComponent(id)}` : `/v1/orders/${encodeURIComponent(id)}/simulate-payment`, { method: 'POST' }),
  confirmDelivery: (id: string) => request<Order>(`/v1/orders/${encodeURIComponent(id)}/confirm-delivery`, { method: 'POST' }),
  checkoutSummary: (id: string) => request<CheckoutSummary>(`/v1/orders/${encodeURIComponent(id)}/checkout-summary`),
  saveShipping: (id: string, shipping: { full_name: string; phone_e164: string; address: string; city: string; pincode: string }) =>
    request<Order>(`/v1/orders/${encodeURIComponent(id)}/shipping`, { method: "PUT", body: JSON.stringify(shipping) }),
  markShipped: (id: string, trackingCode: string) => {
    const query = new URLSearchParams({ tracking_code: trackingCode.trim() });
    return request<Order>(`/v1/orders/${encodeURIComponent(id)}/mark-shipped?${query.toString()}`, { method: "POST" });
  },
  updateShipment: (id: string, carrier_name: string, tracking_reference: string) =>
    request<Order>(`/v1/orders/${encodeURIComponent(id)}/shipment`, { method: "PUT", body: JSON.stringify({ carrier_name, tracking_reference }) }),
};
