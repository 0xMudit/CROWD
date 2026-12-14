import { Portfolio } from './components/Portfolio'
import {SellerPage, Following} from './components/SellerPage'
import {currentItem,openItem} from './lib/item'
import {Messages, InboxLink} from './components/Messages'
import {DemoBar, RoleDialog} from './components/Demo';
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
import './market.css';
import Footer from './components/Footer'
import { SearchLibrary } from './components/SearchTools'
import { BookOpen } from 'lucide-react'
import {House, Store, UserRound, Gavel, Package, Search} from 'lucide-react';
import { Button } from './components/ui/button';
import { Input } from './components/ui/input';
import { Plus, Heart } from 'lucide-react';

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

  if(publicPractice) return <RoleDialog onClose={onClose} onLogin={onLogin}/>;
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

const messagesPage=/^\/messages\/?$/.test(location.pathname)
const sellerId=location.pathname.match(/^\/seller\/([^/]+)\/?$/)?.[1]
const itemId=currentItem()
const accountPage=/^\/account\/?$/.test(location.pathname)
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
    if (publicPractice && hasAccessToken()) {
      void api.me().then(profile => { if (active) setUser(profile); }).catch(() => {});
    }
    api.health().then(() => { if (active) setConnection('online'); }).catch(() => { if (active) setConnection('offline'); });
    api.categories().then((result) => { if (active) setCategories(result.items); }).catch(() => { if (active) setCategories([]); });
    return () => { active = false; };
  }, []);

  const [saveAfterLogin,saveLater]=useState('')
  const [saveMessage,notifySave]=useState('')
  useEffect(()=>{
    if(!saveMessage)return
    const timer=setTimeout(()=>notifySave(''),4500)
    return ()=>clearTimeout(timer)
  },[saveMessage])
  const [searchHost,host]=useState<HTMLDivElement|null>(null)
  const [activityTab,setActivityTab]=useState<'watchlist'|'orders'|'bids'>('watchlist')
  function visit(tab:typeof activityTab){setActivityTab(tab);openActivity()}
  function openActivity() {
    if (user?.demo_role==="admin"){setAuthOpen(true);return;}
    if (!user) { setActivityAfterLogin(true); setAuthOpen(true); }
    else setActivityOpen(true);
  }

  function openSellerWizard() {
    if (!user) { setSellerWizardAfterLogin(true); setAuthOpen(true); }
    else setSellerWizardOpen(true);
  }

  const openActivityAuction=openItem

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
      {publicPractice&&<div className="utility-strip"><span>Practice auctions · No payments or shipping</span><a href="/docs"><BookOpen size={15}/> Project tour</a><a href="/architecture">Architecture</a></div>}
      {publicPractice ? <header className="storebar">
        <div className="storetop">
         <a className="wordmark" href="/" aria-label="CROWD home"><img src="/favicon.svg" alt=""/>CROWD</a>
         <div ref={host} className="search-host">{(accountPage||messagesPage||itemId||sellerId)&&<form action="/" className="find"><input aria-label="Search auctions" name="q" placeholder="Search CROWD"/><button aria-label="Search"><Search/></button></form>}</div>
         <nav aria-label="Shopping">
          {user?.demo_role!=='admin'&&<><button onClick={()=>visit('watchlist')}><Heart/>Saved</button><button onClick={()=>visit('bids')}><Gavel/>My bids</button></>}
          {user?.demo_role!=='admin'&&<InboxLink/>}
          <a href="/account#sell"><Store/>Sell</a>
          {user?<a href="/account"><UserRound/>Account</a>:<button className="join" onClick={()=>setAuthOpen(true)}><UserRound/>Sign in</button>}
         </nav>
        </div>
      </header> : <header className="site-header">
        <a className="brand" href="#top" aria-label="CROWD home"><span className="brand-mark"><img src="/logo.webp" alt="" /></span><span className="brand-word">CROWD<span className="brand-dot">.</span><small>THE GOOD STUFF GOES AROUND</small></span></a>
        <Button variant="ghost" className="mobile-menu-button icon-button" aria-label={mobileMenuOpen ? 'Close navigation' : 'Open navigation'} aria-expanded={mobileMenuOpen} onClick={() => setMobileMenuOpen(!mobileMenuOpen)}><Icon name={mobileMenuOpen ? 'close' : 'menu'} /></Button>
        <nav className={`main-nav ${mobileMenuOpen ? 'nav-open' : ''}`} aria-label="Main navigation">
          <a className="nav-active" href="#discover" onClick={() => setMobileMenuOpen(false)}>Discover</a>
          <a href="/architecture" onClick={() => setMobileMenuOpen(false)}>Architecture</a>

        </nav>
        <div className="header-actions">
          <Button variant="ghost" className="watch-button" onClick={openActivity} aria-label="Open your watchlist"><Heart size={18} /><span>Watchlist</span></Button>
          {!publicPractice && user && <Button variant="ghost" className="seller-dashboard-trigger" onClick={() => setSellerDashboardOpen(true)}>Seller studio</Button>}
          {user ? <Button variant="ghost" className="profile-pill" onClick={() => { setAccessToken(null); window.location.assign("/"); }} title="Sign out"><span>{user.display_name.slice(0, 1).toUpperCase()}</span><b>{user.display_name.split(' ')[0]}</b></Button> : <Button variant="outline" className="button button-dark sign-in" onClick={() => setAuthOpen(true)}>{publicPractice ? 'Try demo' : 'Sign in'} <Icon name="arrow" size={16} /></Button>}
          {!publicPractice && <Button className="button button-lime market-sell" onClick={openSellerWizard}><Plus /> Sell</Button>}
        </div>
      </header>}

      {sellerId?<SellerPage id={sellerId} user={user} login={()=>setAuthOpen(true)}/>:messagesPage?<Messages key={user?.id} user={user} login={()=>setAuthOpen(true)}/>:accountPage?<main className="account-view">
       <section className="account-intro">
        <div><small>{user?.wallet_address?'WALLET ACCOUNT':user?'DEMO ACCOUNT':'CROWD / PRACTICE'}</small>
        <h1>{user?user.display_name:location.hash==='#sell'?'Sell on CROWD':'My account'}</h1>
        <p>{user?.wallet_address?user.wallet_address.split(':')[0]+' · '+user.wallet_address.split(':')[1].slice(0,6)+'…'+user.wallet_address.slice(-4):user?'Practice auctions · No payments or shipping':'Sign in to save items, track your bids and sell.'}</p></div>
        {user&&user.demo_role!=='admin'&&<div className="shortcuts"><InboxLink/><button onClick={()=>visit('watchlist')}><Heart/>Saved</button><button onClick={()=>visit('bids')}><Gavel/>My bids</button><button onClick={()=>visit('orders')}><Package/>Orders</button></div>}
       </section>
       {user?.demo_role==='seller'&&<a className="my-store" href={'/seller/'+user.id}><Store size={17}/> View my public seller profile →</a>}
       {user&&user.demo_role!=='admin'&&<Following key={user.id}/>}
       <DemoBar key={user?.id} user={user} changed={setUser} login={()=>setAuthOpen(true)} open={openActivityAuction}/>
       <SearchLibrary/>
      </main>:<main id="top">
        <div id="discover">
          {publicPractice && !user && !itemId && !location.search && <Portfolio signIn={() => setAuthOpen(true)}/>}

          {connection === 'offline' && <p role="alert">Unable to connect. Refresh to reconnect to the marketplace.</p>}
          {import.meta.env.VITE_PRIVATE_BETA === 'true' && !publicPractice && user?.email === 'studio@example.com' &&
            <PracticeGenerator categories={categories} />}
          {saveMessage&&<p role="status" className="save-feedback">{saveMessage}</p>}
          <AuctionBrowser itemId={itemId} viewer={user?.id} onSaveLogin={id=>{saveLater(id);setAuthOpen(true)}} searchHost={searchHost} key={user?.id||"visitor"} readOnly={user?.demo_role==="admin"} categories={categories} isAuthenticated={user !== null} onSignIn={() => setAuthOpen(true)} />
        </div>
      </main>}
      <Footer guide={!accountPage&&!messagesPage&&!itemId&&!sellerId}/>
      <nav className="shop-dock" aria-label="Quick navigation">
        <a href="/" aria-current={!sellerId&&!accountPage&&!messagesPage&&!itemId?'page':undefined}><House/>Home</a>
        <button onClick={()=>visit('watchlist')}><Heart/>Saved</button>
        <a href="/account#sell"><Store/>Sell</a>
        <InboxLink/>
        <a href="/account"  aria-current={accountPage?'page':undefined}><UserRound/>Account</a>
      </nav>
      {authOpen && <AuthDialog onClose={() => { saveLater("");setAuthOpen(false); setActivityAfterLogin(false); setSellerWizardAfterLogin(false); }} onLogin={(nextUser) => {
        if(saveAfterLogin&&nextUser.demo_role!=='admin'){
          const auctionId=saveAfterLogin
          void api.addToWatchlist(auctionId).then(()=>{
            window.dispatchEvent(new CustomEvent('crowd:watchlist-changed',{detail:{auctionId,watching:true}}))
            notifySave('Added to Saved')
          }).catch(()=>notifySave('Could not save this item. Please try again.'))
        }
        saveLater('')
        setUser(nextUser); setAuthOpen(false); if (activityAfterLogin && nextUser.demo_role!=="admin") setActivityOpen(true); if (sellerWizardAfterLogin) setSellerWizardOpen(true); setActivityAfterLogin(false); setSellerWizardAfterLogin(false); }} />}
      {activityOpen && <BuyerActivity initialTab={activityTab} isAuthenticated={Boolean(user)} onSignIn={() => setAuthOpen(true)} onClose={() => setActivityOpen(false)} onOpenAuction={openActivityAuction} onCheckout={(orderId) => { setActivityOpen(false); setCheckoutOrderId(orderId); }} />}
      {checkoutOrderId && <CheckoutSummary orderId={checkoutOrderId} onClose={() => setCheckoutOrderId(null)} />}
      {sellerDashboardOpen && user && <SellerDashboard sellerId={user.id} onClose={() => setSellerDashboardOpen(false)} onEditDraft={(draft) => { setEditingDraft(draft); setSellerDashboardOpen(false); setSellerWizardOpen(true); }} onCreateListing={() => { setEditingDraft(null); setSellerDashboardOpen(false); setSellerWizardOpen(true); }} />}
      {sellerWizardOpen && user && <SellerListingWizard uploadsEnabled={user.uploads_enabled} ownerId={user.id} categories={categories} isSellerVerified={user.is_seller_verified} sellerKycMode={user.seller_kyc_mode} existingDraft={editingDraft} onClose={() => { setSellerWizardOpen(false); setEditingDraft(null); }} />}
    </div>
  );
}

export default App;
