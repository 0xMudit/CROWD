import { Dialog } from './components/ui/dialog';
import { NativeSelect } from './components/ui/native-select';
import { Label } from './components/ui/label';
import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError, publicPractice, hasAccessToken, setAccessToken, type User } from './lib/api';
import AuctionBrowser from './components/AuctionBrowser';
import BuyerActivity from './components/BuyerActivity';
import SellerListingWizard from './components/SellerListingWizard';
import SellerDashboard from './components/SellerDashboard';
import CheckoutSummary from './components/CheckoutSummary';
import './styles.css';
import './vtron.css';
import { Button } from './components/ui/button';
import { Input } from './components/ui/input';
import { Plus, Heart } from 'lucide-react';

type ConnectionState = 'checking' | 'online' | 'offline';
type AuthMode = 'login' | 'register';
type AuthStage = 'credentials' | 'verify';
type Page = 'market' | 'buyer' | 'seller';

function pageFromPath(pathname: string): Page {
  if (pathname.startsWith('/seller')) return 'seller';
  if (pathname.startsWith('/account')) return 'buyer';
  return 'market';
}

function Icon({ name, size = 20 }: { name: 'search' | 'arrow' | 'spark' | 'menu' | 'close'; size?: number }) {
  const common = { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true as const };
  if (name === 'search') return <svg {...common}><circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4.2 4.2"/></svg>;
  if (name === 'arrow') return <svg {...common}><path d="M5 12h14M13 6l6 6-6 6"/></svg>;
  if (name === 'spark') return <svg {...common}><path d="m12 2 1.8 6.2L20 10l-6.2 1.8L12 18l-1.8-6.2L4 10l6.2-1.8L12 2Z"/><path d="m19 16 .8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16Z"/></svg>;
  if (name === 'menu') return <svg {...common}><path d="M4 7h16M4 12h16M4 17h16"/></svg>;
  return <svg {...common}><path d="m6 6 12 12M18 6 6 18"/></svg>;
}

function AuthDialog({ onClose, onLogin }: { onClose: () => void; onLogin: (user: User) => void }) {
  const [mode, setMode] = useState<AuthMode>('login');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [phone, setPhone] = useState('');
  const [stage, setStage] = useState<AuthStage>('credentials');
  const [verificationSession, setVerificationSession] = useState('');
  const [devCodes, setDevCodes] = useState<{ email?: string; phone?: string } | null>(null);
  const [channel, setChannel] = useState<'email' | 'phone'>('email');
  const [verified, setVerified] = useState({ email: false, phone: false });
  const [code, setCode] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);


  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(''); setNotice(''); setBusy(true);
    try {
      if (stage === 'verify') {
        const result = await api.confirmVerification(verificationSession, channel, code);
        setVerified({ email: result.email_verified, phone: result.phone_verified });
        setCode('');
        if (result.complete && result.access_token) {
          setAccessToken(result.access_token);
          const user = await api.me();
          onLogin(user);
        } else {
          const nextChannel = result.email_verified ? 'phone' : 'email';
          setChannel(nextChannel);
          setCode(devCodes?.[nextChannel] ?? '');
          setNotice(result.email_verified ? 'Email verified. Now verify your Indian mobile number.' : 'Contact verified. Continue with the other code.');
        }
      } else if (mode === 'register') {
        const result = await api.register({ display_name: name, email, phone_e164: phone, password });
        setVerificationSession(result.verification_session);
        setDevCodes(result.dev_codes ?? null);
        setVerified({ email: false, phone: false });
        setChannel('email');
        setCode(result.dev_codes?.email ?? '');
        setStage('verify');
        setNotice(result.message);
      } else {
        const token = await api.login({ email, password });
        setAccessToken(token.access_token);
        const user = await api.me();
        onLogin(user);
      }
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 403 && stage === 'credentials') {
        setMode('register');
        setNotice('Add your Indian mobile number to request fresh verification codes.');
      }
      setError(reason instanceof ApiError ? reason.message : 'Something went wrong. Try again.');
    } finally {
      setBusy(false);
    }
  }

  async function resendCodes() {
    setError(''); setNotice(''); setBusy(true);
    try {
      const result = await api.resendVerification(email, phone);
      setVerificationSession(result.verification_session);
      const nextChannel = verified.email ? 'phone' : 'email';
      if (result.dev_codes) setDevCodes(result.dev_codes);
      setChannel(nextChannel);
      setCode(result.dev_codes?.[nextChannel] ?? code);
      setNotice(result.message);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Something went wrong. Try again.');
    } finally {
      setBusy(false);
    }
  }

  if (publicPractice) {
    async function join() {
      setBusy(true); setError('');
      try {
        setAccessToken((await api.guest()).access_token);
        onLogin(await api.me());
      } catch (reason) {
        setError(reason instanceof ApiError ? reason.message : 'Please try again.');
      } finally { setBusy(false); }
    }
    return <Dialog className="auth-dialog" title="Guest account" onClose={onClose}>
      <Button variant="ghost" className="dialog-close icon-button" aria-label="Close" onClick={onClose}>×</Button>
      <h2 id="guest-title">Try a practice auction</h2>
      <p>Bid with a fictional identity for up to three hours in this tab. Closing the tab or signing out ends access. No payments or deliveries.</p>
      {error && <p role="alert">{error}</p>}
      <Button className="button button-wide" disabled={busy} onClick={() => void join()}>Continue as guest</Button>
    </Dialog>;
  }

  return (
    <Dialog className="auth-dialog" title="CROWD account" onClose={onClose}>
      <Button variant="ghost" className="dialog-close icon-button" aria-label="Close sign in" onClick={onClose}><Icon name="close" /></Button>
      <p className="eyebrow">YOUR PLACE IN THE CROWD</p>
      <h2 id="auth-title">{stage === 'verify' ? 'Verify your details.' : mode === 'login' ? 'Welcome back.' : 'Come on in.'}</h2>
      <p className="dialog-copy">{stage === 'verify' ? 'Check your email and Indian mobile for a one-time code.' : 'Good things find their people.'}</p>
      <form onSubmit={submit} className="auth-form">
        {stage === 'verify' ? <>
          <div className="verification-channel" role="group" aria-label="Verification method">
            <Button variant="ghost" type="button" aria-pressed={channel === 'email'} onClick={() => { setChannel('email'); setCode(devCodes?.email ?? ''); }}>Email</Button>
            <Button variant="ghost" type="button" aria-pressed={channel === 'phone'} onClick={() => { setChannel('phone'); setCode(devCodes?.phone ?? ''); }}>Mobile</Button>
          </div>
          <Label>6-digit {channel === 'email' ? 'email' : 'mobile'} code<Input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))} pattern="[0-9]{6}" maxLength={6} required /></Label>
          <Button variant="ghost" type="button" className="text-link" disabled={busy} onClick={() => void resendCodes()}>{busy ? 'Sending…' : 'Resend verification codes'}</Button>
        </> : <>
          {mode === 'register' && <Label>Name<Input autoComplete="name" value={name} onChange={(event) => setName(event.target.value)} minLength={2} maxLength={80} required /></Label>}
          <Label>Email<Input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></Label>
          {mode === 'register' && <Label>Indian mobile (+91)<Input type="tel" inputMode="tel" autoComplete="tel" value={phone} onChange={(event) => setPhone(event.target.value)} placeholder="+919876543210" pattern="\+91[6-9][0-9]{9}" required /></Label>}
          <Label>Password<Input type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} value={password} onChange={(event) => setPassword(event.target.value)} minLength={12} maxLength={128} required /></Label>
        </>}
        {error && <p className="form-message form-error" role="alert">{error}</p>}
        {notice && <p className="form-message form-success" role="status">{notice}</p>}
        <Button className="button button-dark button-wide" type="submit" disabled={busy}>{busy ? 'One moment…' : stage === 'verify' ? `Verify ${channel}` : mode === 'login' ? 'Sign in' : 'Create account'}<Icon name="arrow" size={17} /></Button>
      </form>
      {stage === 'credentials' ? <p className="switch-auth">{mode === 'login' ? 'New to CROWD?' : 'Already a member?'} <Button variant="ghost" onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError(''); setNotice(''); }}>{mode === 'login' ? 'Create an account' : 'Sign in'}</Button></p> : <p className="switch-auth">{verified.email ? 'Email verified.' : 'Email verification pending.'} {verified.phone ? 'Mobile verified.' : 'Mobile verification pending.'} <Button variant="ghost" onClick={() => { setStage('credentials'); setMode('login'); setError(''); setNotice(''); }}>Back to sign in</Button></p>}
      <p className="auth-footnote">Verification codes expire after 10 minutes. Your sign-in token stays in memory for this tab.</p>
    </Dialog>
  );
}

function PracticeGenerator({ categories }: { categories: string[] }) {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  async function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    try {
      const result = await api.seed(String(form.get('scenario')), String(form.get('category')), Number(form.get('count')));
      setNotice(`${result.created} auctions added. Scheduled lots appear in 15 minutes.`);
      window.dispatchEvent(new PopStateEvent('popstate'));
    } catch (reason) {
      setNotice(reason instanceof ApiError ? reason.message : 'Generation failed.');
    } finally { setBusy(false); }
  }
  return <details className="seed-panel">
    <summary>Generate practice listings</summary>
    <form onSubmit={generate}>
      <NativeSelect aria-label="Scenario" name="scenario">{['mixed','live','ending','scheduled','reserve'].map(item => <option key={item}>{item}</option>)}</NativeSelect>
      <NativeSelect aria-label="Listing category" name="category"><option value="">All categories</option>{categories.map(item => <option key={item}>{item}</option>)}</NativeSelect>
      <Input aria-label="Listing count" name="count" type="number" required min={1} max={32} defaultValue={8} />
      <Button disabled={busy}>Generate</Button>
    </form>
    <p role="status">{notice}</p>
  </details>;
}

function App() {
  const [connection, setConnection] = useState<ConnectionState>('checking');
  const [categories, setCategories] = useState<string[]>([]);
  const [user, setUser] = useState<User | null>(null);
  const [authOpen, setAuthOpen] = useState(false);
  const [page, setPage] = useState<Page>(() => pageFromPath(window.location.pathname));
  const [afterLoginPage, setAfterLoginPage] = useState<Page | null>(null);
  const [sellerWizardOpen, setSellerWizardOpen] = useState(false);
  const [sellerWizardAfterLogin, setSellerWizardAfterLogin] = useState(false);
  const [checkoutOrderId, setCheckoutOrderId] = useState<string | null>(null);
  const [editingDraft, setEditingDraft] = useState<import('./lib/api').Auction | null>(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  useEffect(() => {
    let active = true;
    if (publicPractice && hasAccessToken()) {
      void api.me().then(profile => { if (active) setUser(profile); }).catch(() => {});
    }
    api.health().then(() => { if (active) setConnection('online'); }).catch(() => { if (active) setConnection('offline'); });
    api.categories().then((result) => { if (active) setCategories(result.items); }).catch(() => { if (active) setCategories([]); });
    return () => { active = false; };
  }, []);

  function navigate(next: Page) {
    const path = next === 'buyer' ? '/account' : next === 'seller' ? '/seller' : '/';
    if (window.location.pathname !== path) window.history.pushState(null, '', path + window.location.search + window.location.hash);
    setPage(next);
    setMobileMenuOpen(false);
  }

  useEffect(() => {
    const onPop = () => setPage(pageFromPath(window.location.pathname));
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  function openActivity() {
    if (!user) { setAfterLoginPage('buyer'); setAuthOpen(true); }
    else navigate('buyer');
  }

  function openSellerWizard() {
    if (!user) { setSellerWizardAfterLogin(true); setAuthOpen(true); }
    else setSellerWizardOpen(true);
  }

  function openActivityAuction(id: string) {
    const params = new URLSearchParams(window.location.search);
    params.set('auction', id);
    window.history.pushState(null, '', `/?${params.toString()}${window.location.hash}`);
    setPage('market');
    window.dispatchEvent(new PopStateEvent('popstate'));
  }

  useEffect(() => {
    const expired = () => {
      setUser(null); setCheckoutOrderId(null); setEditingDraft(null);
      setSellerWizardOpen(false);
      navigate('market');
      setAuthOpen(true);
    };
    window.addEventListener('crowd:auth-expired', expired);
    return () => window.removeEventListener('crowd:auth-expired', expired);
  }, []);

  return (
    <div className="site-shell">
      <div className="topline"><span>{publicPractice ? 'PRACTICE BETA · NO REAL PAYMENTS OR SHIPPING' : import.meta.env.VITE_PRIVATE_BETA === 'true' ? 'PRIVATE BETA · FAKE DATA ONLY · NO REAL PAYMENTS OR SHIPPING' : 'GOOD FINDS. FAIR BIDS. A LITTLE BIT OF LUCK.'}</span><span>MADE FOR INDIA <i aria-hidden="true">✳</i></span></div>
      <header className="site-header">
        <a className="brand" href="#top" aria-label="CROWD home"><span className="brand-mark"><img src="/logo.webp" alt="" /></span><span className="brand-word">CROWD<span className="brand-dot">.</span><small>THE GOOD STUFF GOES AROUND</small></span></a>
        <Button variant="ghost" className="mobile-menu-button icon-button" aria-label={mobileMenuOpen ? 'Close navigation' : 'Open navigation'} aria-expanded={mobileMenuOpen} onClick={() => setMobileMenuOpen(!mobileMenuOpen)}><Icon name={mobileMenuOpen ? 'close' : 'menu'} /></Button>
        <nav className={`main-nav ${mobileMenuOpen ? 'nav-open' : ''}`} aria-label="Main navigation">
          <a className={page === 'market' ? 'nav-active' : ''} href="/" onClick={(e) => { e.preventDefault(); navigate('market'); }}>Discover</a>
          <a href="/#how-it-works" onClick={() => setMobileMenuOpen(false)}>How it works</a>
          <a className={page === 'buyer' ? 'nav-active' : ''} href="/account" onClick={(e) => { e.preventDefault(); openActivity(); }}>My account</a>
          {!publicPractice && <a className={page === 'seller' ? 'nav-active' : ''} href="/seller" onClick={(e) => { e.preventDefault(); if (!user) { setAfterLoginPage('seller'); setAuthOpen(true); } else navigate('seller'); }}>Seller studio</a>}
        </nav>
        <div className="header-actions">
          <Button variant="ghost" className="watch-button" onClick={openActivity} aria-label="Open your account"><Heart size={18} /><span>{user ? 'My account' : 'Watchlist'}</span></Button>
          {!publicPractice && user && <Button variant="ghost" className="seller-dashboard-trigger" onClick={() => navigate('seller')}>Seller studio</Button>}
          {user ? <Button variant="ghost" className="profile-pill" onClick={() => { setAccessToken(null); setUser(null); navigate('market'); }} title="Sign out"><span>{user.display_name.slice(0, 1).toUpperCase()}</span><b>{user.display_name.split(' ')[0]}</b></Button> : <Button variant="outline" className="button button-dark sign-in" onClick={() => setAuthOpen(true)}>{publicPractice ? 'Join beta' : 'Sign in'} <Icon name="arrow" size={16} /></Button>}
          {!publicPractice && <Button className="button button-lime market-sell" onClick={openSellerWizard}><Plus /> Sell</Button>}
        </div>
      </header>

      <main id="top">
        {page === 'buyer' ? (
          <BuyerActivity variant="page" isAuthenticated={Boolean(user)} onSignIn={() => setAuthOpen(true)} onClose={() => navigate('market')} onOpenAuction={openActivityAuction} onCheckout={(orderId) => { setCheckoutOrderId(orderId); }} />
        ) : page === 'seller' && user ? (
          <SellerDashboard variant="page" sellerId={user.id} onClose={() => navigate('market')} onEditDraft={(draft) => { setEditingDraft(draft); setSellerWizardOpen(true); }} onCreateListing={() => { setEditingDraft(null); setSellerWizardOpen(true); }} />
        ) : page === 'seller' && !user ? (
          <section className="account-page"><div className="account-page-card"><p>Please sign in to view your seller studio.</p><Button className="button button-dark" onClick={() => { setAfterLoginPage('seller'); setAuthOpen(true); }}>Sign in</Button></div></section>
        ) : (
        <>
        <div id="discover">
          <h1 className="sr-only">CROWD live auctions in India</h1>
          {connection === 'offline' && <p role="alert">Unable to connect. Refresh to reconnect to the marketplace.</p>}
          {import.meta.env.VITE_PRIVATE_BETA === 'true' && !publicPractice && user?.email === 'studio@example.com' &&
            <PracticeGenerator categories={categories} />}
          <AuctionBrowser categories={categories} isAuthenticated={user !== null} onSignIn={() => setAuthOpen(true)} />
        </div>
        <section id="how-it-works" className="market-guide">
          <div><h2>How auctions work</h2><p>Save an item or bid in rupees. Late bids can extend the timer. If you win, open Orders in your watchlist to check out {publicPractice ? 'before your guest session ends.' : 'within 48 hours.'}</p></div>
          {publicPractice ? <Button className="button" onClick={openActivity}>My activity</Button> : <Button className="button button-dark" onClick={openSellerWizard}>List an item <Icon name="arrow" /></Button>}
        </section>
        </>
        )}
      </main>

      <footer className="site-footer"><a className="footer-brand" href="#top">CROWD<span>.</span></a><p>Good things go around.</p><div><a href="https://github.com/0xMudit/CROWD" target="_blank" rel="noreferrer">Built in the open ↗</a><span>© CROWD 2026</span></div></footer>
            <nav className="mobile-tabbar" aria-label="Quick navigation"><Button variant="ghost" className={page==='market'?'tab-active':''} onClick={() => navigate('market')}><span>?</span>Explore</Button><Button variant="ghost" className={page==='buyer'?'tab-active':''} onClick={openActivity}><span>?</span>Account</Button>{publicPractice ? <a href="#how-it-works"><span>?</span>Guide</a> : <><Button variant="ghost" onClick={openSellerWizard}><span>?</span>Sell</Button><Button variant="ghost" className={page==='seller'?'tab-active':''} onClick={() => user ? navigate('seller') : setAuthOpen(true)}><span>?</span>{user ? 'Studio' : 'Sign in'}</Button></>}</nav>
      {authOpen && <AuthDialog onClose={() => { setAuthOpen(false); setAfterLoginPage(null); setSellerWizardAfterLogin(false); }} onLogin={(nextUser) => { setUser(nextUser); setAuthOpen(false); if (afterLoginPage) navigate(afterLoginPage); if (sellerWizardAfterLogin) setSellerWizardOpen(true); setAfterLoginPage(null); setSellerWizardAfterLogin(false); }} />}
      {checkoutOrderId && <CheckoutSummary orderId={checkoutOrderId} onClose={() => setCheckoutOrderId(null)} />}
      {sellerWizardOpen && user && <SellerListingWizard uploadsEnabled={user.uploads_enabled} ownerId={user.id} categories={categories} isSellerVerified={user.is_seller_verified} sellerKycMode={user.seller_kyc_mode} existingDraft={editingDraft} onClose={() => { setSellerWizardOpen(false); setEditingDraft(null); }} />}
    </div>
  );
}

export default App;
