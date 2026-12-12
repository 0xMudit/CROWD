import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError, setAccessToken, type User } from './lib/api';
import AuctionBrowser from './components/AuctionBrowser';
import BuyerActivity from './components/BuyerActivity';
import SellerListingWizard from './components/SellerListingWizard';
import SellerDashboard from './components/SellerDashboard';
import CheckoutSummary from './components/CheckoutSummary';
import './styles.css';

type ConnectionState = 'checking' | 'online' | 'offline';
type AuthMode = 'login' | 'register';
type AuthStage = 'credentials' | 'verify';

function Icon({ name, size = 20 }: { name: 'search' | 'arrow' | 'spark' | 'menu' | 'close'; size?: number }) {
  const common = { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true as const };
  if (name === 'search') return <svg {...common}><circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4.2 4.2"/></svg>;
  if (name === 'arrow') return <svg {...common}><path d="M5 12h14M13 6l6 6-6 6"/></svg>;
  if (name === 'spark') return <svg {...common}><path d="m12 2 1.8 6.2L20 10l-6.2 1.8L12 18l-1.8-6.2L4 10l6.2-1.8L12 2Z"/><path d="m19 16 .8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16Z"/></svg>;
  if (name === 'menu') return <svg {...common}><path d="M4 7h16M4 12h16M4 17h16"/></svg>;
  return <svg {...common}><path d="m6 6 12 12M18 6 6 18"/></svg>;
}

function AuthDialog({ onClose, onLogin }: { onClose: () => void; onLogin: (user: User) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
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

  useEffect(() => { dialog.current?.showModal(); }, []);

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
          dialog.current?.close();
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
        dialog.current?.close();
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

  return (
    <dialog ref={dialog} className="auth-dialog" aria-labelledby="auth-title" onCancel={(event) => { event.preventDefault(); onClose(); }} onClose={onClose}>
      <button className="dialog-close icon-button" aria-label="Close sign in" onClick={() => dialog.current?.close()}><Icon name="close" /></button>
      <p className="eyebrow">YOUR PLACE IN THE CROWD</p>
      <h2 id="auth-title">{stage === 'verify' ? 'Verify your details.' : mode === 'login' ? 'Welcome back.' : 'Come on in.'}</h2>
      <p className="dialog-copy">{stage === 'verify' ? 'Check your email and Indian mobile for a one-time code.' : 'Good things find their people.'}</p>
      <form onSubmit={submit} className="auth-form">
        {stage === 'verify' ? <>
          <div className="verification-channel" role="group" aria-label="Verification method">
            <button type="button" aria-pressed={channel === 'email'} onClick={() => { setChannel('email'); setCode(devCodes?.email ?? ''); }}>Email</button>
            <button type="button" aria-pressed={channel === 'phone'} onClick={() => { setChannel('phone'); setCode(devCodes?.phone ?? ''); }}>Mobile</button>
          </div>
          <label>6-digit {channel === 'email' ? 'email' : 'mobile'} code<input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))} pattern="[0-9]{6}" maxLength={6} required /></label>
          <button type="button" className="text-link" disabled={busy} onClick={() => void resendCodes()}>{busy ? 'Sending…' : 'Resend verification codes'}</button>
        </> : <>
          {mode === 'register' && <label>Name<input autoComplete="name" value={name} onChange={(event) => setName(event.target.value)} minLength={2} maxLength={80} required /></label>}
          <label>Email<input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
          {mode === 'register' && <label>Indian mobile (+91)<input type="tel" inputMode="tel" autoComplete="tel" value={phone} onChange={(event) => setPhone(event.target.value)} placeholder="+919876543210" pattern="\+91[6-9][0-9]{9}" required /></label>}
          <label>Password<input type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} value={password} onChange={(event) => setPassword(event.target.value)} minLength={12} maxLength={128} required /></label>
        </>}
        {error && <p className="form-message form-error" role="alert">{error}</p>}
        {notice && <p className="form-message form-success" role="status">{notice}</p>}
        <button className="button button-dark button-wide" type="submit" disabled={busy}>{busy ? 'One moment…' : stage === 'verify' ? `Verify ${channel}` : mode === 'login' ? 'Sign in' : 'Create account'}<Icon name="arrow" size={17} /></button>
      </form>
      {stage === 'credentials' ? <p className="switch-auth">{mode === 'login' ? 'New to CROWD?' : 'Already a member?'} <button onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError(''); setNotice(''); }}>{mode === 'login' ? 'Create an account' : 'Sign in'}</button></p> : <p className="switch-auth">{verified.email ? 'Email verified.' : 'Email verification pending.'} {verified.phone ? 'Mobile verified.' : 'Mobile verification pending.'} <button onClick={() => { setStage('credentials'); setMode('login'); setError(''); setNotice(''); }}>Back to sign in</button></p>}
      <p className="auth-footnote">Verification codes expire after 10 minutes. Your sign-in token stays in memory for this tab.</p>
    </dialog>
  );
}

function App() {
  const [connection, setConnection] = useState<ConnectionState>('checking');
  const [categories, setCategories] = useState<string[]>([]);
  const [user, setUser] = useState<User | null>(null);
  const [authOpen, setAuthOpen] = useState(false);
  const [activityOpen, setActivityOpen] = useState(false);
  const [activityAfterLogin, setActivityAfterLogin] = useState(false);
  const [sellerWizardOpen, setSellerWizardOpen] = useState(false);
  const [sellerWizardAfterLogin, setSellerWizardAfterLogin] = useState(false);
  const [sellerDashboardOpen, setSellerDashboardOpen] = useState(false);
  const [checkoutOrderId, setCheckoutOrderId] = useState<string | null>(null);
  const [editingDraft, setEditingDraft] = useState<import('./lib/api').Auction | null>(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  useEffect(() => {
    let active = true;
    api.health().then(() => { if (active) setConnection('online'); }).catch(() => { if (active) setConnection('offline'); });
    api.categories().then((result) => { if (active) setCategories(result.items); }).catch(() => { if (active) setCategories([]); });
    return () => { active = false; };
  }, []);

  function openActivity() {
    if (!user) { setActivityAfterLogin(true); setAuthOpen(true); }
    else setActivityOpen(true);
  }

  function openSellerWizard() {
    if (!user) { setSellerWizardAfterLogin(true); setAuthOpen(true); }
    else setSellerWizardOpen(true);
  }

  function openActivityAuction(id: string) {
    const params = new URLSearchParams(window.location.search);
    params.set('auction', id);
    window.history.pushState(null, '', `${window.location.pathname}?${params.toString()}${window.location.hash}`);
    window.dispatchEvent(new PopStateEvent('popstate'));
    setActivityOpen(false);
  }

  useEffect(() => {
    const expired = () => {
      setUser(null); setCheckoutOrderId(null); setEditingDraft(null);
      setActivityOpen(false); setSellerDashboardOpen(false); setSellerWizardOpen(false);
      setAuthOpen(true);
    };
    window.addEventListener('crowd:auth-expired', expired);
    return () => window.removeEventListener('crowd:auth-expired', expired);
  }, []);

  return (
    <div className="site-shell">
      <div className="topline"><span>{import.meta.env.VITE_PRIVATE_BETA === 'true' ? 'PRIVATE BETA · FAKE DATA ONLY · NO REAL PAYMENTS OR SHIPPING' : 'GOOD FINDS. FAIR BIDS. A LITTLE BIT OF LUCK.'}</span><span>MADE FOR INDIA <i aria-hidden="true">✳</i></span></div>
      <header className="site-header">
        <a className="brand" href="#top" aria-label="CROWD home"><span className="brand-mark"><img src="/logo.webp" alt="" /></span><span className="brand-word">CROWD<span className="brand-dot">.</span><small>THE GOOD STUFF GOES AROUND</small></span></a>
        <button className="mobile-menu-button icon-button" aria-label={mobileMenuOpen ? 'Close navigation' : 'Open navigation'} aria-expanded={mobileMenuOpen} onClick={() => setMobileMenuOpen(!mobileMenuOpen)}><Icon name={mobileMenuOpen ? 'close' : 'menu'} /></button>
        <nav className={`main-nav ${mobileMenuOpen ? 'nav-open' : ''}`} aria-label="Main navigation">
          <a className="nav-active" href="#discover" onClick={() => setMobileMenuOpen(false)}>Discover</a>
          <a href="#how-it-works" onClick={() => setMobileMenuOpen(false)}>How it works</a>
          <button className="nav-text-button" onClick={() => { openSellerWizard(); setMobileMenuOpen(false); }}>Sell with us</button>
        </nav>
        <div className="header-actions">
          <button className="watch-button" onClick={openActivity} aria-label="Open your watchlist"><span className="watch-icon">♡</span><span>Watchlist</span></button>
          {user && <button className="seller-dashboard-trigger" onClick={() => setSellerDashboardOpen(true)}>Seller studio</button>}
          {user ? <button className="profile-pill" onClick={() => { setAccessToken(null); setUser(null); }} title="Sign out"><span>{user.display_name.slice(0, 1).toUpperCase()}</span><b>{user.display_name.split(' ')[0]}</b></button> : <button className="button button-dark sign-in" onClick={() => setAuthOpen(true)}>Sign in <Icon name="arrow" size={16} /></button>}
        </div>
      </header>

      <main id="top">
        <section className="hero" id="discover" aria-labelledby="hero-title">
          <div className="hero-copy">
            <p className="eyebrow"><span className="live-dot" /> THE MARKETPLACE WITH A PULSE</p>
            <h1 id="hero-title">The good stuff<br />goes <em>around.</em></h1>
            <p className="hero-intro">Rare finds, real people, and that little rush when the countdown hits zero. Find your thing. Make it yours.</p>
            <div className="hero-actions"><button className="button button-dark" onClick={() => document.querySelector('#how-it-works')?.scrollIntoView({ behavior: 'smooth' })}>How CROWD works <Icon name="arrow" size={17} /></button><button className="text-link" onClick={() => document.getElementById('auction-query')?.focus()}>Start bidding <span>↗</span></button></div>
            <div className="hero-meta"><div className="avatar-stack" aria-hidden="true"><span>R</span><span>A</span><span>M</span><span>+</span></div><p>Good finds have a way<br />of finding good people.</p></div>
          </div>
          <div className="hero-art" aria-label="CROWD marketplace illustration">
            <div className="art-caption art-caption-top"><span>01 / THE THRILL</span><Icon name="spark" size={17} /></div>
            <div className="art-ring ring-one"/><div className="art-ring ring-two"/>
            <div className="art-ticket"><span>LIVE AUCTIONS</span><strong>One of one.<br />Only for now.</strong><span className="ticket-stamp">C</span></div>
            <div className="art-sticker"><span>NO<br />TWO<br />ALIKE</span><b>✳</b></div>
            <p className="art-side-note">A GOOD FIND<br />IS A FEELING.</p>
            <div className="art-caption art-caption-bottom"><span>FOUND IN INDIA</span><span>EST. 2026</span></div>
          </div>
        </section>

        <section className="ticker" aria-label="Marketplace values"><div className="ticker-track"><span>FIND YOUR RARE</span><b>✳</b><span>BACK THE THINGS YOU LOVE</span><b>✳</b><span>GOOD FINDS. FAIR BIDS.</span><b>✳</b><span>FIND YOUR RARE</span><b>✳</b><span>BACK THE THINGS YOU LOVE</span><b>✳</b></div></section>

        <section className="intro-section" id="how-it-works">
          <div className="section-label"><span>01</span><span>WHAT IS CROWD?</span></div>
          <div className="intro-content"><h2>Not another shop.<br /><em>A little more human.</em></h2><div className="intro-side"><p>CROWD is where the things you won't find twice meet the people who know what they're worth. Every bid is a story moving forward.</p><div className={`api-status api-${connection}`} role="status"><span />{connection === 'checking' ? 'Connecting to CROWD' : connection === 'online' ? 'Marketplace API connected' : 'API offline — start the local backend'}</div></div></div>
        </section>

        <AuctionBrowser categories={categories} isAuthenticated={user !== null} onSignIn={() => setAuthOpen(true)} />

        <section className="categories-section" aria-labelledby="categories-title">
          <div className="section-head"><div><p className="eyebrow">A WORLD OF GOOD THINGS</p><h2 id="categories-title">A little of <em>everything.</em></h2></div><span className="category-count">{categories.length ? `${String(categories.length).padStart(2, '0')} CATEGORIES` : 'COMING INTO FOCUS'}</span></div>
          <div className="category-list" aria-live="polite">{categories.length ? categories.map((category, index) => <div className="category-chip" key={category}><span className="category-number">0{index + 1}</span><span>{category.replaceAll('_', ' ')}</span><Icon name="arrow" size={16} /></div>) : <p className="category-empty">Categories will appear when the CROWD API is online.</p>}</div>
          <p className="next-note"><Icon name="spark" size={17} /> New categories appear as the community lists more one-of-a-kind finds.</p>
        </section>

        <section className="closing-cta"><div className="cta-star">✳</div><p className="eyebrow">YOU'RE RIGHT ON TIME</p><h2>The next great find<br />could be <em>yours.</em></h2><button className="button button-lime" onClick={() => setAuthOpen(true)}>Get in the crowd <Icon name="arrow" size={17} /></button><p className="cta-fine">CROWD is an early marketplace prototype. Payments and seller checks are sandbox-only.</p></section>
      </main>

      <footer className="site-footer"><a className="footer-brand" href="#top">CROWD<span>.</span></a><p>Good things go around.</p><div><a href="https://github.com/0xMudit/CROWD" target="_blank" rel="noreferrer">Built in the open ↗</a><span>© CROWD 2026</span></div></footer>
      <nav className="mobile-tabbar" aria-label="Quick navigation"><a className="tab-active" href="#discover"><span>⌂</span>Explore</a><button onClick={openActivity}><span>♡</span>Saved</button><button onClick={openSellerWizard}><span>＋</span>Sell</button><button onClick={() => user ? setSellerDashboardOpen(true) : setAuthOpen(true)}><span>○</span>{user ? 'Studio' : 'Sign in'}</button></nav>
      {authOpen && <AuthDialog onClose={() => { setAuthOpen(false); setActivityAfterLogin(false); setSellerWizardAfterLogin(false); }} onLogin={(nextUser) => { setUser(nextUser); setAuthOpen(false); if (activityAfterLogin) setActivityOpen(true); if (sellerWizardAfterLogin) setSellerWizardOpen(true); setActivityAfterLogin(false); setSellerWizardAfterLogin(false); }} />}
      {activityOpen && <BuyerActivity isAuthenticated={Boolean(user)} onSignIn={() => setAuthOpen(true)} onClose={() => setActivityOpen(false)} onOpenAuction={openActivityAuction} onCheckout={(orderId) => { setActivityOpen(false); setCheckoutOrderId(orderId); }} />}
      {checkoutOrderId && <CheckoutSummary orderId={checkoutOrderId} onClose={() => setCheckoutOrderId(null)} />}
      {sellerDashboardOpen && user && <SellerDashboard sellerId={user.id} onClose={() => setSellerDashboardOpen(false)} onEditDraft={(draft) => { setEditingDraft(draft); setSellerDashboardOpen(false); setSellerWizardOpen(true); }} onCreateListing={() => { setEditingDraft(null); setSellerDashboardOpen(false); setSellerWizardOpen(true); }} />}
      {sellerWizardOpen && user && <SellerListingWizard ownerId={user.id} categories={categories} isSellerVerified={user.is_seller_verified} sellerKycMode={user.seller_kyc_mode} existingDraft={editingDraft} onClose={() => { setSellerWizardOpen(false); setEditingDraft(null); }} />}
    </div>
  );
}

export default App;
