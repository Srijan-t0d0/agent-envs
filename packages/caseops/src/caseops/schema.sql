-- Composite foreign keys keep customer/order and ticket/order links consistent.
CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    email TEXT NOT NULL UNIQUE,
    tier TEXT NOT NULL CHECK (tier IN ('standard', 'premium'))
) STRICT;

CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    total_cents INTEGER NOT NULL CHECK (total_cents > 0),
    status TEXT NOT NULL CHECK (status IN ('paid', 'shipped', 'delivered', 'cancelled')),
    placed_at TEXT NOT NULL,
    UNIQUE (id, customer_id)
) STRICT;

CREATE TABLE tickets (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    order_id INTEGER,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('open', 'pending', 'closed', 'merged')),
    priority TEXT NOT NULL CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
    category TEXT CHECK (category IN ('billing', 'shipping', 'technical', 'account', 'escalation')),
    merged_into INTEGER REFERENCES tickets(id),
    created_at TEXT NOT NULL,
    CHECK ((status = 'merged') = (merged_into IS NOT NULL)),
    CHECK (merged_into <> id),
    UNIQUE (id, order_id),
    FOREIGN KEY (order_id, customer_id) REFERENCES orders(id, customer_id)
) STRICT;

CREATE INDEX tickets_by_customer ON tickets (customer_id, id);

CREATE TABLE refunds (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    ticket_id INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    FOREIGN KEY (ticket_id, order_id) REFERENCES tickets(id, order_id)
) STRICT;

CREATE TABLE audit (
    id INTEGER PRIMARY KEY,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    action TEXT NOT NULL CHECK (action IN ('update', 'refund', 'merge')),
    before TEXT NOT NULL CHECK (json_valid(before)),
    after TEXT NOT NULL CHECK (json_valid(after)),
    at TEXT NOT NULL
) STRICT;


CREATE TABLE world_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT;
