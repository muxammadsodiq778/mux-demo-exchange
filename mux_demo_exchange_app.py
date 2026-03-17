from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from typing import Literal, Dict, List
from dataclasses import dataclass, field
from itertools import count
from collections import defaultdict
from datetime import datetime

app = FastAPI(title="MUX Demo Exchange", version="1.0.0")

# ==========================================================
# MUX DEMO EXCHANGE
# Single-file demo project
# ----------------------------------------------------------
# Run:
#   pip install fastapi uvicorn pydantic
#   uvicorn mux_demo_exchange_app:app --reload
# Open:
#   http://127.0.0.1:8000
# ==========================================================

TOKEN_SYMBOL = "MUX"
TOKEN_NAME = "Mux Asset"
INITIAL_PRICE = 1.00
ADMIN_KEY = "demo-admin-key"

user_id_seq = count(1)
order_id_seq = count(1)
trade_id_seq = count(1)


class CreateUserIn(BaseModel):
    username: str = Field(min_length=3, max_length=32)


class DepositCashIn(BaseModel):
    user_id: int
    amount: float = Field(gt=0)


class MintTokenIn(BaseModel):
    user_id: int
    amount: float = Field(gt=0)
    admin_key: str


class PlaceOrderIn(BaseModel):
    user_id: int
    side: Literal["buy", "sell"]
    quantity: float = Field(gt=0)
    price: float = Field(gt=0)


class CancelOrderIn(BaseModel):
    user_id: int
    order_id: int


@dataclass
class User:
    id: int
    username: str
    cash_balance: float = 0.0
    token_balance: float = 0.0
    reserved_cash: float = 0.0
    reserved_token: float = 0.0

    def available_cash(self) -> float:
        return round(self.cash_balance - self.reserved_cash, 8)

    def available_token(self) -> float:
        return round(self.token_balance - self.reserved_token, 8)


@dataclass
class Order:
    id: int
    user_id: int
    side: str
    quantity: float
    price: float
    remaining: float
    status: str = "open"
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())


@dataclass
class Trade:
    id: int
    buy_order_id: int
    sell_order_id: int
    buyer_id: int
    seller_id: int
    quantity: float
    price: float
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())


users: Dict[int, User] = {}
orders: Dict[int, Order] = {}
trades: List[Trade] = []
price_history: List[Dict] = [{"ts": datetime.utcnow().isoformat(), "price": INITIAL_PRICE}]

buy_book: List[int] = []
sell_book: List[int] = []


def best_buys() -> List[Order]:
    open_buys = [orders[oid] for oid in buy_book if oid in orders and orders[oid].status == "open"]
    return sorted(open_buys, key=lambda o: (-o.price, o.id))


def best_sells() -> List[Order]:
    open_sells = [orders[oid] for oid in sell_book if oid in orders and orders[oid].status == "open"]
    return sorted(open_sells, key=lambda o: (o.price, o.id))


def record_price(price: float):
    price_history.append({"ts": datetime.utcnow().isoformat(), "price": round(price, 8)})


def mark_price() -> float:
    return round(price_history[-1]["price"], 8)


def serialize_user(u: User):
    return {
        "id": u.id,
        "username": u.username,
        "cash_balance": u.cash_balance,
        "token_balance": u.token_balance,
        "reserved_cash": u.reserved_cash,
        "reserved_token": u.reserved_token,
        "available_cash": u.available_cash(),
        "available_token": u.available_token(),
    }


def serialize_order(o: Order):
    return {
        "id": o.id,
        "user_id": o.user_id,
        "side": o.side,
        "quantity": o.quantity,
        "price": o.price,
        "remaining": o.remaining,
        "status": o.status,
        "created_at": o.created_at,
    }


def serialize_trade(t: Trade):
    return {
        "id": t.id,
        "buy_order_id": t.buy_order_id,
        "sell_order_id": t.sell_order_id,
        "buyer_id": t.buyer_id,
        "seller_id": t.seller_id,
        "quantity": t.quantity,
        "price": t.price,
        "created_at": t.created_at,
    }


def match_orders():
    while True:
        buys = best_buys()
        sells = best_sells()
        if not buys or not sells:
            break

        best_buy = buys[0]
        best_sell = sells[0]

        if best_buy.price < best_sell.price:
            break

        trade_qty = min(best_buy.remaining, best_sell.remaining)
        trade_price = best_sell.price if best_sell.id < best_buy.id else best_buy.price

        buyer = users[best_buy.user_id]
        seller = users[best_sell.user_id]
        cash_spent = round(trade_qty * trade_price, 8)

        buyer.reserved_cash = round(buyer.reserved_cash - cash_spent, 8)
        buyer.cash_balance = round(buyer.cash_balance - cash_spent, 8)
        buyer.token_balance = round(buyer.token_balance + trade_qty, 8)

        seller.reserved_token = round(seller.reserved_token - trade_qty, 8)
        seller.token_balance = round(seller.token_balance - trade_qty, 8)
        seller.cash_balance = round(seller.cash_balance + cash_spent, 8)

        best_buy.remaining = round(best_buy.remaining - trade_qty, 8)
        best_sell.remaining = round(best_sell.remaining - trade_qty, 8)

        if best_buy.remaining <= 0:
            best_buy.status = "filled"
        if best_sell.remaining <= 0:
            best_sell.status = "filled"

        trades.append(
            Trade(
                id=next(trade_id_seq),
                buy_order_id=best_buy.id,
                sell_order_id=best_sell.id,
                buyer_id=buyer.id,
                seller_id=seller.id,
                quantity=trade_qty,
                price=trade_price,
            )
        )
        record_price(trade_price)


def seed_demo_data():
    if users:
        return

    u1 = User(id=next(user_id_seq), username="ali", cash_balance=10000.0, token_balance=1500.0)
    u2 = User(id=next(user_id_seq), username="vali", cash_balance=15000.0, token_balance=800.0)
    u3 = User(id=next(user_id_seq), username="sami", cash_balance=12000.0, token_balance=1200.0)
    users[u1.id] = u1
    users[u2.id] = u2
    users[u3.id] = u3

    place_seed_order(u1.id, "sell", 200, 1.10)
    place_seed_order(u2.id, "sell", 150, 1.15)
    place_seed_order(u3.id, "buy", 180, 1.05)
    place_seed_order(u1.id, "buy", 120, 1.00)


def place_seed_order(user_id: int, side: str, quantity: float, price: float):
    user = users[user_id]
    if side == "buy":
        user.reserved_cash += round(quantity * price, 8)
    else:
        user.reserved_token += round(quantity, 8)

    oid = next(order_id_seq)
    order = Order(
        id=oid,
        user_id=user_id,
        side=side,
        quantity=quantity,
        price=price,
        remaining=quantity,
    )
    orders[oid] = order
    if side == "buy":
        buy_book.append(oid)
    else:
        sell_book.append(oid)


seed_demo_data()


@app.get("/", response_class=HTMLResponse)
def index():
    return HTMLResponse(content=HTML_PAGE)


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "symbol": TOKEN_SYMBOL,
        "name": TOKEN_NAME,
        "last_price": mark_price(),
        "users": len(users),
        "orders": len(orders),
        "trades": len(trades),
    }


@app.get("/api/users")
def get_users():
    return [serialize_user(u) for u in users.values()]


@app.post("/api/users")
def create_user(payload: CreateUserIn):
    uid = next(user_id_seq)
    user = User(id=uid, username=payload.username)
    users[uid] = user
    return serialize_user(user)


@app.post("/api/wallet/deposit-cash")
def deposit_cash(payload: DepositCashIn):
    user = users.get(payload.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.cash_balance = round(user.cash_balance + payload.amount, 8)
    return serialize_user(user)


@app.post("/api/admin/mint-token")
def mint_token(payload: MintTokenIn):
    if payload.admin_key != ADMIN_KEY:
        raise HTTPException(status_code=403, detail="Invalid admin key")
    user = users.get(payload.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.token_balance = round(user.token_balance + payload.amount, 8)
    return serialize_user(user)


@app.post("/api/orders")
def place_order(payload: PlaceOrderIn):
    user = users.get(payload.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if payload.side == "buy":
        required_cash = round(payload.quantity * payload.price, 8)
        if user.available_cash() < required_cash:
            raise HTTPException(status_code=400, detail="Insufficient available cash")
        user.reserved_cash = round(user.reserved_cash + required_cash, 8)
    else:
        if user.available_token() < payload.quantity:
            raise HTTPException(status_code=400, detail="Insufficient available token")
        user.reserved_token = round(user.reserved_token + payload.quantity, 8)

    oid = next(order_id_seq)
    order = Order(
        id=oid,
        user_id=payload.user_id,
        side=payload.side,
        quantity=payload.quantity,
        price=payload.price,
        remaining=payload.quantity,
    )
    orders[oid] = order

    if payload.side == "buy":
        buy_book.append(oid)
    else:
        sell_book.append(oid)

    match_orders()
    return serialize_order(order)


@app.post("/api/orders/cancel")
def cancel_order(payload: CancelOrderIn):
    order = orders.get(payload.order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.user_id != payload.user_id:
        raise HTTPException(status_code=403, detail="Order does not belong to this user")
    if order.status != "open":
        raise HTTPException(status_code=400, detail="Only open orders can be canceled")

    user = users[order.user_id]
    if order.side == "buy":
        refund = round(order.remaining * order.price, 8)
        user.reserved_cash = round(user.reserved_cash - refund, 8)
    else:
        user.reserved_token = round(user.reserved_token - order.remaining, 8)

    order.status = "canceled"
    order.remaining = 0.0
    return serialize_order(order)


@app.get("/api/market/book")
def get_order_book():
    bid_levels = defaultdict(float)
    ask_levels = defaultdict(float)

    for o in best_buys():
        bid_levels[o.price] += o.remaining
    for o in best_sells():
        ask_levels[o.price] += o.remaining

    bids = [{"price": p, "quantity": round(q, 8)} for p, q in sorted(bid_levels.items(), key=lambda x: -x[0])]
    asks = [{"price": p, "quantity": round(q, 8)} for p, q in sorted(ask_levels.items(), key=lambda x: x[0])]

    return {
        "symbol": TOKEN_SYMBOL,
        "name": TOKEN_NAME,
        "last_price": mark_price(),
        "bids": bids[:20],
        "asks": asks[:20],
    }


@app.get("/api/market/trades")
def get_trades():
    return [serialize_trade(t) for t in reversed(trades[-50:])]


@app.get("/api/market/price-history")
def get_price_history():
    return price_history[-100:]


@app.get("/api/orders")
def get_orders():
    return [serialize_order(o) for o in sorted(orders.values(), key=lambda x: x.id, reverse=True)]


HTML_PAGE = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>MUX Demo Exchange</title>
  <style>
    :root {
      --bg: #0f172a;
      --panel: #111827;
      --panel-2: #1f2937;
      --text: #e5e7eb;
      --muted: #94a3b8;
      --green: #10b981;
      --red: #ef4444;
      --blue: #38bdf8;
      --border: #334155;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: Inter, system-ui, Arial, sans-serif;
      background: linear-gradient(180deg, #020617 0%, #0f172a 100%);
      color: var(--text);
    }
    .wrap {
      max-width: 1300px;
      margin: 0 auto;
      padding: 24px;
    }
    .hero {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
      margin-bottom: 24px;
      padding: 24px;
      border: 1px solid var(--border);
      border-radius: 22px;
      background: rgba(17,24,39,.85);
      backdrop-filter: blur(8px);
    }
    .hero h1 { margin: 0 0 8px; font-size: 34px; }
    .hero p { margin: 0; color: var(--muted); }
    .pricebox {
      min-width: 220px;
      text-align: right;
    }
    .price {
      font-size: 38px;
      font-weight: 800;
      color: var(--blue);
    }
    .grid {
      display: grid;
      grid-template-columns: 1.2fr .9fr .9fr;
      gap: 18px;
    }
    .card {
      background: rgba(17,24,39,.9);
      border: 1px solid var(--border);
      border-radius: 22px;
      padding: 18px;
      box-shadow: 0 10px 30px rgba(0,0,0,.22);
    }
    .card h2, .card h3 {
      margin-top: 0;
    }
    .row {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 12px;
      margin-bottom: 12px;
    }
    .stack {
      display: grid;
      gap: 12px;
    }
    label {
      font-size: 13px;
      color: var(--muted);
      display: block;
      margin-bottom: 6px;
    }
    input, select, button {
      width: 100%;
      padding: 12px 14px;
      border-radius: 14px;
      border: 1px solid var(--border);
      background: var(--panel-2);
      color: var(--text);
      font-size: 14px;
    }
    button {
      cursor: pointer;
      font-weight: 700;
      background: #0ea5e9;
      border: none;
    }
    button.secondary { background: #374151; }
    button.sell { background: var(--red); }
    button.buy { background: var(--green); }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 14px;
    }
    th, td {
      padding: 10px 8px;
      border-bottom: 1px solid rgba(148,163,184,.12);
      text-align: left;
    }
    th { color: var(--muted); font-weight: 600; }
    .bid { color: var(--green); }
    .ask { color: var(--red); }
    .muted { color: var(--muted); }
    .pill {
      display: inline-block;
      padding: 6px 10px;
      border-radius: 999px;
      font-size: 12px;
      background: #1e293b;
      color: #cbd5e1;
      border: 1px solid var(--border);
    }
    .notice {
      margin-top: 16px;
      color: #fca5a5;
      font-size: 13px;
    }
    .chart {
      height: 220px;
      padding: 10px;
      border-radius: 18px;
      background: #0b1220;
      border: 1px solid rgba(148,163,184,.12);
      display: flex;
      align-items: end;
      gap: 4px;
      overflow: hidden;
    }
    .bar {
      flex: 1;
      background: linear-gradient(180deg, #38bdf8, #0ea5e9);
      border-radius: 6px 6px 0 0;
      min-width: 4px;
      opacity: .9;
    }
    .cols2 {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 18px;
    }
    .mini {
      font-size: 12px;
      color: var(--muted);
    }
    @media (max-width: 1100px) {
      .grid { grid-template-columns: 1fr; }
      .cols2 { grid-template-columns: 1fr; }
      .pricebox { text-align: left; }
      .hero { flex-direction: column; align-items: flex-start; }
    }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="hero">
      <div>
        <div class="pill">Demo market • centralized • in-memory</div>
        <h1>MUX Demo Exchange</h1>
        <p>Buy/sell token orders, live order book, trades, balances and a simple market price engine.</p>
      </div>
      <div class="pricebox">
        <div class="mini">Last price</div>
        <div id="lastPrice" class="price">1.00</div>
        <div class="mini">Symbol: MUX</div>
      </div>
    </div>

    <div class="grid">
      <div class="card stack">
        <h2>Market</h2>
        <div class="chart" id="chart"></div>
        <div class="cols2">
          <div>
            <h3>Buy book</h3>
            <table>
              <thead><tr><th>Price</th><th>Qty</th></tr></thead>
              <tbody id="bids"></tbody>
            </table>
          </div>
          <div>
            <h3>Sell book</h3>
            <table>
              <thead><tr><th>Price</th><th>Qty</th></tr></thead>
              <tbody id="asks"></tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="card stack">
        <h2>Place order</h2>
        <div>
          <label>User</label>
          <select id="userId"></select>
        </div>
        <div class="row">
          <div>
            <label>Side</label>
            <select id="side">
              <option value="buy">Buy</option>
              <option value="sell">Sell</option>
            </select>
          </div>
          <div>
            <label>Price</label>
            <input id="price" type="number" step="0.01" value="1.00" />
          </div>
        </div>
        <div>
          <label>Quantity</label>
          <input id="quantity" type="number" step="1" value="100" />
        </div>
        <div class="row">
          <button class="buy" onclick="placeOrder()">Submit order</button>
          <button class="secondary" onclick="refreshAll()">Refresh</button>
        </div>

        <h3>Create user</h3>
        <div class="row">
          <input id="newUsername" type="text" placeholder="username" />
          <button onclick="createUser()">Create</button>
        </div>

        <h3>Demo funding</h3>
        <div class="row">
          <div>
            <label>Cash amount</label>
            <input id="cashAmount" type="number" step="100" value="5000" />
          </div>
          <div style="display:flex;align-items:end;">
            <button onclick="depositCash()">Deposit cash</button>
          </div>
        </div>
        <div class="row">
          <div>
            <label>Token amount</label>
            <input id="tokenAmount" type="number" step="100" value="1000" />
          </div>
          <div style="display:flex;align-items:end;">
            <button onclick="mintToken()">Mint token</button>
          </div>
        </div>
        <div class="notice">Demo only. No auth, no database, no real money, no real compliance.</div>
      </div>

      <div class="card stack">
        <h2>Selected user</h2>
        <div id="selectedUser" class="mini">No user selected</div>
        <h3>Recent trades</h3>
        <table>
          <thead><tr><th>ID</th><th>Price</th><th>Qty</th></tr></thead>
          <tbody id="trades"></tbody>
        </table>
        <h3>Recent orders</h3>
        <table>
          <thead><tr><th>ID</th><th>Side</th><th>Price</th><th>Rem</th></tr></thead>
          <tbody id="orders"></tbody>
        </table>
      </div>
    </div>
  </div>

  <script>
    async function api(path, options = {}) {
      const res = await fetch(path, {
        headers: { 'Content-Type': 'application/json' },
        ...options,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: 'Request failed' }));
        throw new Error(err.detail || 'Request failed');
      }
      return res.json();
    }

    async function refreshUsers() {
      const users = await api('/api/users');
      const select = document.getElementById('userId');
      const current = select.value;
      select.innerHTML = users.map(u => `<option value="${u.id}">${u.id} — ${u.username}</option>`).join('');
      if (current) select.value = current;
      if (!select.value && users.length) select.value = users[0].id;
      await refreshSelectedUser();
    }

    async function refreshSelectedUser() {
      const users = await api('/api/users');
      const id = Number(document.getElementById('userId').value);
      const u = users.find(x => x.id === id);
      const box = document.getElementById('selectedUser');
      if (!u) {
        box.textContent = 'No user selected';
        return;
      }
      box.innerHTML = `
        <div><strong>${u.username}</strong> (#${u.id})</div>
        <div>Cash: ${u.cash_balance.toFixed(2)}</div>
        <div>Token: ${u.token_balance.toFixed(2)}</div>
        <div>Available cash: ${u.available_cash.toFixed(2)}</div>
        <div>Available token: ${u.available_token.toFixed(2)}</div>
      `;
    }

    async function refreshBook() {
      const book = await api('/api/market/book');
      document.getElementById('lastPrice').textContent = Number(book.last_price).toFixed(4);
      document.getElementById('bids').innerHTML = book.bids.map(b => `
        <tr><td class="bid">${Number(b.price).toFixed(4)}</td><td>${Number(b.quantity).toFixed(2)}</td></tr>
      `).join('') || '<tr><td colspan="2" class="muted">No bids</td></tr>';
      document.getElementById('asks').innerHTML = book.asks.map(a => `
        <tr><td class="ask">${Number(a.price).toFixed(4)}</td><td>${Number(a.quantity).toFixed(2)}</td></tr>
      `).join('') || '<tr><td colspan="2" class="muted">No asks</td></tr>';
    }

    async function refreshTrades() {
      const data = await api('/api/market/trades');
      document.getElementById('trades').innerHTML = data.map(t => `
        <tr><td>${t.id}</td><td>${Number(t.price).toFixed(4)}</td><td>${Number(t.quantity).toFixed(2)}</td></tr>
      `).join('') || '<tr><td colspan="3" class="muted">No trades yet</td></tr>';
    }

    async function refreshOrders() {
      const data = await api('/api/orders');
      document.getElementById('orders').innerHTML = data.slice(0, 12).map(o => `
        <tr><td>${o.id}</td><td>${o.side}</td><td>${Number(o.price).toFixed(4)}</td><td>${Number(o.remaining).toFixed(2)}</td></tr>
      `).join('') || '<tr><td colspan="4" class="muted">No orders yet</td></tr>';
    }

    async function refreshChart() {
      const data = await api('/api/market/price-history');
      const prices = data.map(x => Number(x.price));
      const min = Math.min(...prices);
      const max = Math.max(...prices);
      const range = Math.max(max - min, 0.0001);
      const bars = prices.slice(-40).map(p => {
        const h = 20 + ((p - min) / range) * 180;
        return `<div class="bar" style="height:${h}px"></div>`;
      }).join('');
      document.getElementById('chart').innerHTML = bars;
    }

    async function refreshAll() {
      await refreshUsers();
      await refreshBook();
      await refreshTrades();
      await refreshOrders();
      await refreshChart();
    }

    async function createUser() {
      try {
        const username = document.getElementById('newUsername').value.trim();
        if (!username) return alert('Username kiriting');
        await api('/api/users', { method: 'POST', body: JSON.stringify({ username }) });
        document.getElementById('newUsername').value = '';
        await refreshAll();
      } catch (e) {
        alert(e.message);
      }
    }

    async function depositCash() {
      try {
        const user_id = Number(document.getElementById('userId').value);
        const amount = Number(document.getElementById('cashAmount').value);
        await api('/api/wallet/deposit-cash', { method: 'POST', body: JSON.stringify({ user_id, amount }) });
        await refreshAll();
      } catch (e) {
        alert(e.message);
      }
    }

    async function mintToken() {
      try {
        const user_id = Number(document.getElementById('userId').value);
        const amount = Number(document.getElementById('tokenAmount').value);
        await api('/api/admin/mint-token', {
          method: 'POST',
          body: JSON.stringify({ user_id, amount, admin_key: 'demo-admin-key' })
        });
        await refreshAll();
      } catch (e) {
        alert(e.message);
      }
    }

    async function placeOrder() {
      try {
        const user_id = Number(document.getElementById('userId').value);
        const side = document.getElementById('side').value;
        const quantity = Number(document.getElementById('quantity').value);
        const price = Number(document.getElementById('price').value);
        await api('/api/orders', {
          method: 'POST',
          body: JSON.stringify({ user_id, side, quantity, price })
        });
        await refreshAll();
      } catch (e) {
        alert(e.message);
      }
    }

    document.getElementById('userId').addEventListener('change', refreshSelectedUser);
    refreshAll();
    setInterval(refreshAll, 4000);
  </script>
</body>
</html>
"""
