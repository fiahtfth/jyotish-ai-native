"use client";
import { useEffect, useState, type ReactNode } from "react";
import { ApiError, errMsg, exportOrders } from "@/lib/api";
import { bill, inr, when, type Balance, type Costs, type CreditEntry, type Mode, type Order, type Pack } from "@/lib/billing";
import "./billing.css";

type Config = { unit_paise: number; daily: number; welcome: number; costs: Costs; mode: Mode; packs: Pack[];
  fee_percent: number; input_inr_million: number; output_inr_million: number; hosting_inr: number };
type Metrics = { gross: number; refunds: number; buyers: number; sales: number; reads: number; inputs: number;
  outputs: number; active: number; paying: number; unmetered: number; free_inputs: number; free_outputs: number };
type Account = { email: string; id: number; balance: Balance; history: CreditEntry[]; orders: Order[] };
type Overview = {
  version: number; config: Config; server: Mode; connected: boolean; suggested: Costs; accounts: number; outstanding: number;
  today: Metrics; month: Metrics; previous: Metrics; lifetime: Metrics;
  versions: { version: number; at: string; config: Config }[];
  orders: Order[]; issues: Order[];
  coupons: {prefix: string; uses: number; limit: number; amount: number; disabled: boolean; expired: boolean; expires: string; recipient?: number}[];
  audit: {at: string; actor: number; action: string; subject: number | null; reason: string}[];
};
type Check = { sku: string; expected: number; play: number | null; match: boolean };
type Access = {session: string; expires: number};
const labels: Record<keyof Costs, string> = {question: "Chat reading", palm: "Repeat palm scan", numerology: "Detailed numerology",
  combined: "Combined reading", compatibility: "Palm compatibility"};
const tabs = ["Overview", "Pricing", "Accounts", "Coupons", "Orders", "Audit log"] as const;
const change = (reason: string) => ({ request_id: crypto.randomUUID(), reason });
const number = (value: number) => value.toLocaleString("en-IN");

function Field({label, value, set, min=0, max=1000000}: {
  label:string; value:number; set:(v:number)=>void; min?:number; max?:number;
}) {
  return <label>{label}<input type="number" min={min} max={max} step="1" required value={Number.isFinite(value) ? value : ""}
    onChange={e => set(e.currentTarget.valueAsNumber)} /></label>;
}

function Grid({headers, rows}: {headers:string[]; rows:ReactNode[][]}) {
  return rows.length ? <div className="bill-scroll" tabIndex={0}><table>
    <thead><tr>{headers.map(h => <th key={h}>{h}</th>)}</tr></thead>
    <tbody>{rows.map((row, i) => <tr key={i}>{row.map((cell,j) => <td key={j}>{cell}</td>)}</tr>)}</tbody>
  </table></div> : <p className="bill-note">No records yet.</p>;
}

function Orders({orders}: {orders:Order[]}) {
  return <Grid headers={["Date", "Play order", "Status", "Mode", "Credits", "Charged", "Proceeds¹", "Shortfall"]}
    rows={orders.map(o => [when(o.at), o.order || o.sku, o.status, o.mode, o.credits, o.paid == null ? "—" : inr(o.paid),
      o.net == null ? "—" : inr(o.net), o.shortfall || "—"])} />;
}

function Stats({data}: {data:Overview}) {
  const cfg = data.config, m = data.month;
  const rates = !!(cfg.input_inr_million && cfg.output_inr_million);
  const estimate = (i:number, o:number) => (i * cfg.input_inr_million + o * cfg.output_inr_million) / 10000;
  const model = estimate(m.inputs,m.outputs);
  const proceeds = (m.gross - m.refunds) * (100 - cfg.fee_percent) / 100;
  const sales = [data.today, data.month, data.previous, data.lifetime];
  const periods = ["Today · UTC", "Last 30 days", "Prior 30 days", "All time"];
  return <>
    <div className="bill-heading"><h2>Last 30 days</h2><span>Live orders only</span></div>
    <div className="bill-cards">
      {[
        ["Collected", inr(m.gross), number(m.sales) + " purchases"],
        ["After refunds", inr(m.gross-m.refunds), inr(m.refunds) + " refunded"],
        ["Paying customers", number(m.buyers), m.sales ? inr(m.gross / m.sales) + " per order" : "No orders yet"],
        ["Credits outstanding", number(data.outstanding), "Purchased · all accounts"]
      ].map(([label,value,note]) => <div key={label}><span>{label}</span><strong>{value}</strong><small>{note}</small></div>)}
    </div>
    <section><h3>Payments and usage</h3>
      <Grid headers={["Period", "Collected", "Refunds", "Orders", "Buyers", "Readings", "Paid usage²"]}
        rows={sales.map((p,i) => [periods[i], inr(p.gross), inr(p.refunds), p.sales, p.buyers, p.reads,
          p.active ? (100 * p.paying / p.active).toFixed(1) + "%" : "—"])} />
      <p>² Share of active readers who spent purchased credits. {number(data.accounts)} registered accounts.</p>
    </section>
    <section><h3>Operating estimates · 30 days</h3>
      <p>{number(m.inputs)} input and {number(m.outputs)} output tokens recorded. {number(m.unmetered)} readings have no token counts.</p>
      {rates ? <Grid headers={["AI usage", "Without purchased credits", "After fee, AI and hosting", "Gross to cover current costs"]}
        rows={[[inr(model), inr(estimate(m.free_inputs, m.free_outputs)), inr(proceeds-model-cfg.hosting_inr*100),
          cfg.fee_percent < 100 ? inr((model + cfg.hosting_inr*100)/(1-cfg.fee_percent/100)) : "—"]]} /> :
        <p>Enter both model rates in Pricing to estimate costs and break-even revenue.</p>}
      <p>Uses your current assumptions and recorded tokens. Excludes taxes and unmetered usage. Check Play reports for settlement.</p>
    </section>
  </>;
}

export default function Dashboard() {
  const [access,setAccess] = useState<Access>();
  const [pin,setPin] = useState("");
  const [tab,setTab] = useState<typeof tabs[number]>("Overview");
  const [data,setData] = useState<Overview>();
  const [cfg,setCfg] = useState<Config>();
  const [checks,setChecks] = useState<Check[]>([]);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");
  const [note,setNote] = useState("");
  const [reason,setReason] = useState("");
  const [email,setEmail] = useState("");
  const [account,setAccount] = useState<Account>();
  const [delta,setDelta] = useState(0);
  const [grant,setGrant] = useState(50);
  const [uses,setUses] = useState(1);
  const [days,setDays] = useState(30);
  const [recipient,setRecipient] = useState("");
  const [code,setCode] = useState("");
  const [filter,setFilter] = useState("");
  const [confirmMode,setConfirmMode] = useState("");

  function lock() {
    setAccess(undefined); setData(undefined); setAccount(undefined); setCfg(undefined); setCode("");
    setReason(""); setRecipient(""); setEmail(""); setNote(""); setPin(""); setDelta(0);
    setChecks([]); setConfirmMode(""); setTab("Overview");
  }
  useEffect(() => {
    if (!access) return;
    const handle = window.setTimeout(lock, Math.max(0, access.expires*1000-Date.now()));
    const hide = () => { if (document.hidden) setCode(""); };
    document.addEventListener("visibilitychange",hide);
    return () => { clearTimeout(handle); document.removeEventListener("visibilitychange",hide); };
  },[access]);

  async function run(work:()=>Promise<void>) {
    if (busy) return;
    setBusy(true); setError(""); setNote("");
    try { await work(); }
    catch (e) {
      if (e instanceof ApiError && [401,403].includes(e.status)) lock();
      setError(errMsg(e));
    } finally { setBusy(false); }
  }
  const request = <T,>(path:string, body?:unknown) => bill<T>("admin/"+path,body,access?.session);
  async function reload(refreshDraft=false, session=access?.session) {
    const next = await bill<Overview>("admin/overview",undefined,session);
    setData(next);
    if (refreshDraft) { setCfg(next.config); setChecks([]); setConfirmMode(""); }
  }

  const alerts = <div aria-live="polite" className="bill-alert">
    {busy && "Working…"}{error && <p role="alert">{error}</p>}{note && <p>{note}</p>}</div>;
  if (!access || !data || !cfg) return <main className="billing bill-gate">
    <section><a href="/chat">← Jyotish AI</a>
      <h1>Billing</h1><p>Sign in with a verified owner account, then enter the six-digit code from your authenticator.</p>
      <form onSubmit={e => {e.preventDefault(); void run(async () => {
        const login = await bill<Access>("admin/unlock",{code:pin});
        setPin(""); await reload(true,login.session); setAccess(login);
      });}}>
        <label>Authenticator code<input inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" required
          placeholder="000000" value={pin} onChange={e => setPin(e.target.value)} /></label>
        <button disabled={busy} className="primary">Unlock dashboard</button>
      </form>{alerts}<small>Access locks automatically after 10 minutes.</small>
    </section>
  </main>;

  function patch(v: Partial<Config>) { setCfg(prev => prev && {...prev,...v}); setChecks([]); setConfirmMode(""); }
  const pack = (i:number, v:Partial<Pack>) => patch({packs:cfg.packs.map((p,j) => i===j ? {...p,...v}:p)});
  const required = cfg.mode === "off" ? "APPLY" : "ENABLE " + cfg.mode.toUpperCase();
  const explanation = <label>Reason for the audit log<input required minLength={4} maxLength={180} value={reason}
    placeholder="Example · Restore an interrupted reading" onChange={e => setReason(e.target.value)} /></label>;
  function confirmed(action: string) {
    if (reason.replace(/\s/g,"").length < 4) { setError("Give a reason with at least four characters."); return false; }
    return confirm(action);
  }
  function adjust(action:"promo"|"pause"|"resume") {
    if (!account) return;
    const amount = action === "promo" ? delta : 0;
    if (!confirmed((action === "promo" ? "Change gift credits by " + amount : action + " purchases") + " for " + account.email + "?")) return;
    const payload = {...change(reason),user_id:account.id,email:account.email,action,amount};
    void run(async () => {
      await request("adjust",payload);
      setAccount(await request<Account>("account",{email:account.email})); setReason(""); setDelta(0);
      await reload(); setNote("Account updated.");
    });
  }

  return <main className="billing">
    <header><div><a href="/chat">← Jyotish AI</a><h1>Billing &amp; credits</h1></div>
      <div><b className="bill-mode">Checkout · {data.config.mode}</b><button onClick={lock}>Lock</button></div></header>
    <nav>{tabs.map(t => <button key={t} aria-pressed={tab===t}
      onClick={() => {setTab(t); setNote(""); setError(""); setReason(""); setCode("");}}>
      {t}{t==="Orders" && data.issues.length > 0 ? " · "+data.issues.length : ""}</button>)}</nav>
    {alerts}
    {tab==="Overview" && <Stats data={data}/>}
    {tab==="Pricing" && <form onSubmit={e => {
      e.preventDefault();
      if (confirmMode!==required || !confirmed("Apply version "+(data.version+1)+(cfg.mode==="test"?" to verified licence testers?":" to all accounts?")+" Existing balances and pending purchases are preserved.")) return;
      void run(async () => {
        await request("publish",{...change(reason),version:data.version,config:cfg,confirm:confirmMode});
        setReason(""); await reload(true); setNote("Pricing saved.");
      });
    }}>
      <div className="bill-heading"><h2>Pricing</h2><span>Active version {data.version} · editing a draft</span></div>
      <section><h3>Credit value</h3>
        <div className="bill-fields">
          <Field label="Paise per credit" min={1} max={100000} value={cfg.unit_paise} set={v=>patch({unit_paise:v})}/>
          <Field label="Free credits per day" min={1} value={cfg.daily} set={v=>patch({daily:v})}/>
          <Field label="Welcome gift · new users" max={10000} value={cfg.welcome} set={v=>patch({welcome:v})}/>
        </div>
        <p>1 credit = {inr(cfg.unit_paise)} · {Math.floor(cfg.daily/cfg.costs.question)} free chat readings per day. Daily changes apply at the next reset.</p>
        <div className="bill-heading"><h3>Credits per reading</h3><button type="button" onClick={()=>patch({costs:data.suggested})}>Preview suggested rates</button></div>
        <div className="bill-fields">{(Object.keys(labels) as (keyof Costs)[]).map(k=><Field key={k} label={labels[k]}
          min={1} max={10000} value={cfg.costs[k]} set={v=>patch({costs:{...cfg.costs,[k]:v}})} />)}</div>
        <p>Each profile’s first palm scan and basic number calculations stay free. Detailed numerology uses the configured rate after the first publication.</p>
      </section>
      <section><h3>Google Play packs</h3>
        <p>One-time products in India. Change the Play Console price to match each draft. Checking products reads Play prices without changing them.</p>
        {cfg.packs.map((p,i) => <div key={i} className="bill-pack">
          <label>Pack name<input required maxLength={30} value={p.name} onChange={e=>pack(i,{name:e.target.value})}/></label>
          <label>Product ID<input required pattern="jyotish_[a-z0-9_]{2,60}" value={p.sku} onChange={e=>pack(i,{sku:e.target.value})}/></label>
          <Field label="Base" value={p.credits} min={1} max={100000} set={v=>pack(i,{credits:v})}/>
          <Field label="Bonus" value={p.bonus} max={100000} set={v=>pack(i,{bonus:v})}/>
          <label className="bill-check"><input type="checkbox" checked={p.active} onChange={e=>pack(i,{active:e.target.checked})}/> Offer</label>
          <strong>{inr(cfg.unit_paise*p.credits)} <small>for {p.credits+p.bonus} credits · {inr(cfg.unit_paise*p.credits/(p.credits+p.bonus))} each</small></strong>
        </div>)}
        <button type="button" disabled={cfg.packs.length>=8} onClick={()=>patch({packs:[...cfg.packs,
          {sku:"jyotish_pack_"+(cfg.packs.length+1),name:"New pack",credits:100,bonus:0,active:false}]})}>+ Add pack</button>
        <button type="button" disabled={busy || !data.connected} onClick={()=>void run(async()=>setChecks(await request<Check[]>("check",cfg)))}>Check Play prices</button>
        {!!checks.length && <Grid headers={["Product","Draft","Google Play","Result"]} rows={checks.map(c=>[c.sku,inr(c.expected),c.play==null?"Unavailable":inr(c.play),c.match?"Matched":"Check price"])} />}
      </section>
      <section><h3>Cost assumptions</h3>
        <div className="bill-fields">
          <Field label="Play fee estimate (%)" value={cfg.fee_percent} max={100} set={v=>patch({fee_percent:v})}/>
          <Field label="Monthly hosting (₹)" value={cfg.hosting_inr} set={v=>patch({hosting_inr:v})}/>
          <Field label="Input ₹ per million tokens" value={cfg.input_inr_million} set={v=>patch({input_inr_million:v})}/>
          <Field label="Output ₹ per million tokens" value={cfg.output_inr_million} set={v=>patch({output_inr_million:v})}/>
        </div>
        <p>These estimates affect reports only. Use the provider’s current rates.</p>
      </section>
      <section><h3>Apply draft</h3>
        <p>Server mode · {data.server} · {data.connected ? "Play credentials configured" : "Play credentials missing"}. Test pricing applies only to verified accounts on the test list. Off and live versions set prices for all accounts. Turning off checkout stops new orders.</p>
        <div className="bill-fields">
          <label>Checkout<select value={cfg.mode} onChange={e=>patch({mode:e.target.value as Mode})}>
            <option value="off">Off</option>
            <option value="test" disabled={data.server!=="test" || !data.connected}>Licence testers</option>
            <option value="live" disabled={data.server!=="live" || !data.connected}>Live</option>
          </select></label>
          {explanation}
          <label>Type {required} to confirm<input required autoComplete="off" value={confirmMode} onChange={e=>setConfirmMode(e.target.value)}/></label>
        </div>
        <button className="primary" disabled={busy || confirmMode!==required}>Apply version {data.version+1}</button>
        <button type="button" onClick={()=>patch(data.config)}>Reset draft</button>
        {data.versions.length>0 && <details><summary>Pricing history</summary>
          {data.versions.map(v=><div key={v.version}><button type="button" onClick={()=>patch({...v.config,mode:"off"})}>
            Load v{v.version} as draft</button> {when(v.at)} · {inr(v.config.unit_paise)} per credit</div>)}</details>}
      </section>
    </form>}
    {tab==="Accounts" && <>
      <h2>Account support</h2>
      <section><form className="bill-search" onSubmit={e=>{e.preventDefault(); void run(async()=>{
        setAccount(await request<Account>("account",{email})); setDelta(0); setReason("");
      });}}>
        <label>Registered email<input type="email" required value={email} onChange={e=>{setEmail(e.target.value);setAccount(undefined);}}/></label>
        <button className="primary" disabled={busy}>Find account</button>
      </form></section>
      {account && <>
        <section><h3>{account.email} · #{account.id}</h3>
          <Grid headers={["Daily","Gifts","Purchased","Test","Total","Purchases"]}
            rows={[[account.balance.free,account.balance.promo,account.balance.purchased,account.balance.test,
              account.balance.total,account.balance.paused?"Paused":"Allowed"]]} />
          <div className="bill-fields"><Field label="Gift credit adjustment (+ or −)" value={delta} min={-10000} max={10000} set={setDelta}/>{explanation}</div>
          <p>A correction changes the gift balance only. Paid credit reversals follow Google Play refunds.</p>
          <button className="primary" disabled={!Number.isInteger(delta) || !delta || busy} onClick={()=>adjust("promo")}>Review adjustment</button>
          <button disabled={busy} onClick={()=>adjust(account.balance.paused?"resume":"pause")}>{account.balance.paused?"Resume":"Pause"} purchases</button>
        </section>
        <section><h3>Credit history</h3><Grid headers={["When","Action","Balance","Change"]}
          rows={account.history.map(t=>[when(t.at),t.kind.replaceAll("_"," "),t.bucket,t.amount>0?"+"+t.amount:t.amount])}/></section>
        <section><h3>Orders</h3><Orders orders={account.orders}/></section>
      </>}
    </>}
    {tab==="Coupons" && <>
      <h2>Promotional credits</h2>
      <section><form onSubmit={e=>{e.preventDefault();
        if (!confirmed("Issue "+grant+" credits per account for up to "+uses+" accounts?")) return;
        void run(async()=>{
          const result = await request<{code:string}>("coupon",{...change(reason),amount:grant,uses,days,email:recipient.trim()||null});
          setCode(result.code);setReason("");await reload();
        });
      }}>
        <div className="bill-fields">
          <Field label="Gift credits" min={1} max={10000} value={grant} set={setGrant}/>
          <Field label="Max accounts" min={1} max={10000} value={uses} set={setUses}/>
          <Field label="Valid for days" min={1} max={365} value={days} set={setDays}/>
          <label>Restrict to one email (optional)<input type="email" value={recipient} onChange={e=>setRecipient(e.target.value)}/></label>
          {explanation}
        </div>
        <p>Each account can redeem once. The code is shown once and the server stores its hash.</p>
        <button className="primary" disabled={busy}>Create coupon</button>
      </form>
      {code && <p role="status">Save this code now · <strong className="select-all">{code}</strong></p>}</section>
      <section><h3>Issued coupons</h3>
        <Grid headers={["Reference","Credits","Used","Expires","Account","Status"]} rows={data.coupons.map(c=>[
          c.prefix,c.amount,c.uses+" / "+c.limit,when(c.expires),c.recipient || "Any",
          c.disabled?"Disabled":c.uses>=c.limit?"Redeemed":c.expired?"Expired":
            <button key={c.prefix} disabled={busy} onClick={()=>{
              const why=prompt("Reason for disabling coupon "+c.prefix);
              if (why) void run(async()=>{await request("disable",{...change(why),prefix:c.prefix});setCode("");await reload();});
            }}>Disable</button>
        ])}/>
      </section>
    </>}
    {tab==="Orders" && <>
      <div className="bill-heading"><h2>Google Play orders</h2>
        <button disabled={busy} onClick={()=>void run(()=>exportOrders(access.session))}>Export CSV</button></div>
      <section><h3>Needs attention</h3>
        <p>Review duplicate or disputed charges in Play Console. Issue money refunds there, then sync to reverse credits. Review any shortfall before resuming purchases.</p>
        <button disabled={busy || !data.connected} onClick={()=>{if(confirm("Check pending payments and apply verified Google Play reversals?"))
          void run(async()=>{const r=await request<{checked:number;reversed:number;failed:number}>("reconcile",change("Manual Play sync"));
            await reload();setNote(r.checked+" checked · "+r.reversed+" reversed · "+r.failed+" failed");});}}>Sync pending orders and refunds</button>
        <Orders orders={data.issues}/>
      </section>
      <section><h3>Recent activity</h3>
        <label>Filter the last 100 orders<input type="search" placeholder="Order ID, status or product" value={filter} onChange={e=>setFilter(e.target.value)}/></label>
        <Orders orders={data.orders.filter(o=>(o.order+" "+o.sku+" "+o.status+" "+o.mode).toLowerCase().includes(filter.toLowerCase()))}/>
        <p>¹ Proceeds reported by Play when the order was verified. Refunds and final settlement may change these figures.</p>
      </section>
    </>}
    {tab==="Audit log" && <><h2>Recent owner actions</h2><section>
      <Grid headers={["When","Owner ID","Action","Account ID","Reason"]} rows={data.audit.map(a=>[when(a.at),a.actor,a.action,a.subject||"—",a.reason])}/>
    </section></>}
  </main>;
}
