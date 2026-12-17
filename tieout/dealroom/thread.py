"""Build a realistic deal-room thread, with an answer key, for one deal.

What makes real threads hard, and what each thread here contains:
  revisions        the seller lowers the ask, moves the offer date, updates occupancy
  other people's   buyers float their own prices; a broker mentions last year's listing price
  numbers
  quoted replies   replies carry old text below "On ... wrote:", stale figures included; people
                   often reply to the first offering email, not the latest one
  forwards         the original teaser is forwarded to new buyers after the price has moved
  questions        a buyer asks whether ownership is "still asking" the old price
  noise            tours, lender sizing, NDAs, scheduling: most of the thread
The answer key holds the current value of each fact and the message that set it.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta

SELLER, BROKER, BUYER, LENDER = "owner.rep", "broker", "buyer", "lender"
NOISE = [
    "Can we tour Tuesday at 10? We would bring our construction manager.",
    "Thanks, received the NDA. Signed copy attached.",
    "Is the boiler original? Any recent capital work we should know about?",
    "Running a few minutes late for the tour, sorry.",
    "Following up on the data room access, the link expired for our analyst.",
    "Please add my colleague to the distribution list.",
    "Do you have floor plans for the B line?",
    "We are still reviewing and will circle back next week.",
    "Out of office until Monday with limited access to email.",
    "Who should we coordinate the roof access with?",
]


@dataclass
class Message:
    id: str
    sender: str
    role: str
    date: datetime
    body: str


@dataclass
class Thread:
    deal: str
    messages: list[Message] = field(default_factory=list)
    key: dict = field(default_factory=dict)  # fact -> {"value", "message"}


def _money(v: int, rng: random.Random) -> str:
    return f"${v / 1e6:.2f}M" if rng.random() < 0.2 else f"${v:,}"


def build(deal: str, ask: int, occupancy: float, seed: int, n_noise: int = 40) -> Thread:
    rng = random.Random(seed)
    t, now = Thread(deal), datetime(2026, 10, 1, 9)
    msgs: list[tuple[str, str, str]] = []  # (role, kind, body)

    def seller(kind, body):
        msgs.append((SELLER, kind, body))

    ask0 = int(round(ask * rng.uniform(1.06, 1.15), -4))
    tax = int(round(ask * rng.uniform(0.012, 0.02), -2))
    occ0 = max(0.80, occupancy - rng.choice([0.02, 0.04, 0.06]))
    due0 = datetime(2026, 12, rng.choice([3, 4, 5]))
    due1 = due0 + timedelta(days=7)
    seller("ask", f"Ownership is asking {_money(ask0, rng)} and would like to close within 30 days of contract.")
    seller("tax", f"Real estate taxes for the current year are ${tax:,}.")
    seller("occ", f"Occupancy is {occ0:.0%} as of this week.")
    msgs.append((BROKER, "history", f"For context, this was listed last year at ${int(ask0 * 1.1):,} and pulled."))
    seller("due", f"Call for offers is {due0:%B} {due0.day}.")
    msgs.append((BUYER, "offer", f"We would be at ${int(round(ask * 0.9, -4)):,} all-in. Can you take that to ownership?"))
    msgs.append((LENDER, "lender", f"We would size at 65% of ${int(round(ask * 0.95, -4)):,} at today's rates."))
    seller("occ2", f"Two more units signed. Occupancy is now {occupancy:.0%}.")
    seller("ask2", f"Update from ownership: the asking price is now {_money(ask, rng)}.")
    msgs.append((BUYER, "offer", f"Revised: ${int(round(ask * 0.96, -4)):,}, no financing contingency."))
    seller("due2", f"Offers are now due {due1:%B} {due1.day}.")
    msgs.append((BUYER, "question", f"Is ownership still asking ${ask0:,}? We heard it moved."))
    msgs.append((BROKER, "forward", "Forwarding the original offering email for your team.\n\n"
                 "---------- Forwarded message ----------\nFrom: owner.rep@example.com\n"
                 f"Ownership is asking ${ask0:,}. Occupancy is {occ0:.0%} as of this week."))
    noise = [(rng.choice([BUYER, BROKER, LENDER]), "noise", rng.choice(NOISE)) for _ in range(n_noise)]
    order = msgs[:]
    for x in noise:  # noise everywhere, real messages keep their order
        order.insert(rng.randint(0, len(order)), x)
    seller_said: list[str] = []
    for i, (role, kind, body) in enumerate(order):
        now += timedelta(hours=rng.randint(3, 30))
        mid = f"{deal}-{i:03d}"
        text = body
        if role != SELLER and seller_said and rng.random() < 0.5:
            # A reply quoting something the seller said earlier: often the first email, not the latest.
            quoted = seller_said[0] if rng.random() < 0.5 else rng.choice(seller_said)
            text += f"\n\nOn {now - timedelta(days=1):%a %b %d}, owner.rep wrote:\n> " + quoted
        if role == SELLER:
            seller_said.append(body)
        t.messages.append(Message(mid, f"{role}@example.com", role, now, text))
        val = {"ask": ("asking_price", ask0), "ask2": ("asking_price", ask), "tax": ("real_estate_taxes", tax),
               "occ": ("stated_occupancy", round(occ0, 2)), "occ2": ("stated_occupancy", round(occupancy, 2)),
               "due": ("offers_due", f"{due0:%Y-%m-%d}"), "due2": ("offers_due", f"{due1:%Y-%m-%d}")}.get(kind)
        if val:
            t.key[val[0]] = {"value": val[1], "message": mid}
    return t
