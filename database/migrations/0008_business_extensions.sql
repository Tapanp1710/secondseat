-- 0008: business extensions for richer synthetic organisations (e.g. the WovenWhale environment).
-- Strictly additive and backward compatible:
--   * new tables only, plus NULLable / defaulted columns on existing tables;
--   * no existing row, constraint, policy or grant is changed or removed;
--   * an organisation that does not use these concepts simply has empty tables / NULL columns.
-- Every derived figure (revenue, margin, CAC, LTV, ROAS, courier performance) is a VIEW over source
-- transactions, never a stored total, so summaries are always reproducible from the records.

-- ───────────────────────── Catalogue ─────────────────────────
alter table ss.products
  add column if not exists subcategory   text,
  add column if not exists audience      text,
  add column if not exists season        text,
  add column if not exists description   text,
  add column if not exists rating        numeric(2,1) check (rating is null or (rating >= 1 and rating <= 5)),
  add column if not exists review_count  int check (review_count is null or review_count >= 0),
  add column if not exists status        text check (status is null or status in ('active','draft','archived')),
  add column if not exists lead_days     int check (lead_days is null or lead_days > 0),
  add column if not exists mrp           numeric(10,2);

create table ss.product_variants (
  id             int primary key,
  product_id     int not null references ss.products(id),
  variant_sku    text not null unique,
  size           text not null,
  colour         text not null,
  stock_on_hand  int  not null default 0 check (stock_on_hand >= 0),
  is_active      boolean not null default true,
  unique (product_id, size, colour)
);
create index on ss.product_variants (product_id);

alter table ss.order_items add column if not exists variant_id int references ss.product_variants(id);
create index if not exists order_items_variant_id_idx on ss.order_items (variant_id);

-- ───────────────────────── Customers ─────────────────────────
alter table ss.customers
  add column if not exists email         text,
  add column if not exists loyalty_tier  text check (loyalty_tier is null or loyalty_tier in ('none','silver','gold','platinum'));

-- ───────────────────────── Marketing ─────────────────────────
create table ss.marketing_campaigns (
  id            int primary key,
  code          text not null unique,
  name          text not null,
  channel       text not null check (channel in ('instagram','paid_search','organic_search','email','influencer','marketplace','retargeting','whatsapp')),
  objective     text not null,
  audience      text not null,
  starts_on     date not null,
  ends_on       date not null check (ends_on >= starts_on),
  budget        numeric(12,2) not null check (budget >= 0),
  owner_id      int references ss.employees(id),
  promotion_id  int references ss.promotions(id),
  notes         text
);
create index on ss.marketing_campaigns (owner_id);
create index on ss.marketing_campaigns (promotion_id);

-- Only what cannot be derived from orders: spend and ad-platform delivery. Conversions, attributed
-- revenue and new customers come from ss.orders.campaign_id (single last-touch attribution, so no
-- order is credited to two campaigns).
create table ss.campaign_daily (
  campaign_id  int  not null references ss.marketing_campaigns(id),
  day          date not null,
  spend        numeric(12,2) not null check (spend >= 0),
  impressions  int not null check (impressions >= 0),
  clicks       int not null check (clicks >= 0 and clicks <= impressions),
  primary key (campaign_id, day)
);

alter table ss.orders
  add column if not exists campaign_id     int references ss.marketing_campaigns(id),
  add column if not exists shipping_fee    numeric(10,2) not null default 0 check (shipping_fee >= 0),
  add column if not exists payment_method  text check (payment_method is null or payment_method in ('prepaid','cod'));
create index if not exists orders_campaign_id_idx on ss.orders (campaign_id);

-- ───────────────────────── Payments and refunds ─────────────────────────
-- One row per payment attempt or refund. Amounts are positive; kind says the direction.
create table ss.payments (
  id           bigint primary key,
  order_id     bigint not null references ss.orders(id),
  occurred_at  timestamptz not null,
  kind         text not null check (kind in ('charge','refund')),
  method       text not null check (method in ('upi','card','netbanking','wallet','cod','bank_transfer')),
  status       text not null check (status in ('succeeded','failed','duplicate_reversed')),
  amount       numeric(12,2) not null check (amount > 0),
  gateway_fee  numeric(10,2) not null default 0 check (gateway_fee >= 0),
  return_id    int references ss.returns(id),
  failure_reason text,
  reference    text not null unique
);
create index on ss.payments (order_id);
create index on ss.payments (return_id);
create index on ss.payments (occurred_at);

-- ───────────────────────── Logistics ─────────────────────────
alter table ss.shipments
  add column if not exists cost      numeric(10,2) check (cost is null or cost >= 0),
  add column if not exists attempts  smallint check (attempts is null or attempts >= 0),
  add column if not exists awb       text;

-- ───────────────────────── Support ─────────────────────────
alter table ss.support_tickets
  add column if not exists department            text,
  add column if not exists assigned_employee_id  int references ss.employees(id),
  add column if not exists first_response_at     timestamptz,
  add column if not exists csat                  smallint check (csat is null or csat between 1 and 5),
  add column if not exists root_cause            text,
  add column if not exists resolution_note       text,
  add column if not exists carrier               text;
create index if not exists support_tickets_assigned_idx on ss.support_tickets (assigned_employee_id);

-- ───────────────────────── Web analytics ─────────────────────────
create table ss.web_events (
  id           bigint primary key,
  occurred_at  timestamptz not null,
  session_id   text not null,
  customer_id  int references ss.customers(id),
  event_type   text not null check (event_type in ('page_view','product_view','search','add_to_cart','checkout_started',
                                                   'payment_started','payment_failed','order_created','checkout_abandoned')),
  page         text not null,
  product_id   int references ss.products(id),
  campaign_id  int references ss.marketing_campaigns(id),
  order_id     bigint references ss.orders(id),
  device       text not null check (device in ('mobile','desktop','tablet')),
  site_release text
);
create index on ss.web_events (occurred_at);
create index on ss.web_events (customer_id);
create index on ss.web_events (product_id);
create index on ss.web_events (campaign_id);
create index on ss.web_events (order_id);

-- ───────────────────────── Finance ─────────────────────────
-- Operating expenses that are not derivable elsewhere. Deliberately excluded (to avoid double counting):
-- COGS (order_items.unit_cost), ad spend (campaign_daily), courier cost (shipments.cost),
-- gateway fees (payments.gateway_fee) and refunds (payments kind='refund').
create table ss.expenses (
  id           int primary key,
  incurred_on  date not null,
  category     text not null check (category in ('salaries','software','warehouse','packaging','office','professional_fees',
                                                 'utilities','travel','photography','other')),
  department   text not null,
  vendor       text not null,
  amount       numeric(12,2) not null check (amount > 0),
  description  text not null
);
create index on ss.expenses (incurred_on);

-- ───────────────────────── Operations ─────────────────────────
create table ss.incidents (
  id           int primary key,
  opened_at    timestamptz not null,
  resolved_at  timestamptz check (resolved_at is null or resolved_at >= opened_at),
  kind         text not null check (kind in ('website','payment_gateway','courier','warehouse','supplier','quality','stock','customer_service')),
  severity     text not null check (severity in ('low','medium','high','critical')),
  department   text not null,
  title        text not null,
  description  text not null,
  root_cause   text,
  impact       text,
  status       text not null check (status in ('open','mitigated','resolved')),
  owner_id     int references ss.employees(id),
  entities     jsonb not null default '[]',
  evidence     jsonb not null default '[]'
);
create index on ss.incidents (opened_at);
create index on ss.incidents (owner_id);

-- ───────────────────────── Organisational memory: internal discussions ─────────────────────────
-- What people said. A statement is NOT a fact: verification says whether the records later bore it out.
create table ss.discussions (
  id            int primary key,
  thread_id     int not null,
  posted_at     timestamptz not null,
  author_id     int not null references ss.employees(id),
  department    text not null,
  channel       text not null check (channel in ('weekly_review','management','department_update','supplier_call','marketing',
                                                 'inventory_planning','support_escalation','incident','finance_review','strategy')),
  subject       text not null,
  body          text not null,
  stance        text check (stance is null or stance in ('proposes','supports','opposes','informs','questions','concludes')),
  entities      jsonb not null default '[]',
  evidence      jsonb not null default '[]',
  confidence    numeric(3,2) check (confidence is null or (confidence >= 0 and confidence <= 1)),
  verification  text not null check (verification in ('verified','unverified','contradicted')),
  decision_id   int references ss.decisions(id),
  meeting_id    int references ss.meetings(id),
  search        tsvector generated always as (to_tsvector('english', coalesce(subject,'') || ' ' || coalesce(body,''))) stored
);
create index on ss.discussions using gin (search);
create index on ss.discussions (thread_id);
create index on ss.discussions (author_id);
create index on ss.discussions (decision_id);
create index on ss.discussions (meeting_id);
create index on ss.discussions (posted_at);

-- Structured decision record (problem, evidence, alternatives, chosen/rejected, expected impact, risks,
-- assumptions, confidence, review date, outcome evidence, variance, lessons, outcome class).
alter table ss.decisions add column if not exists details jsonb not null default '{}';

-- ───────────────────────── Derived views (reproducible from source rows) ─────────────────────────
create view ss.finance_daily with (security_invoker = true) as
with d as (
  select (o.placed_at at time zone 'Asia/Kolkata')::date as day,
         sum(o.gross_amount) filter (where o.status <> 'cancelled')                         as gross_revenue,
         sum(o.discount_amount) filter (where o.status <> 'cancelled')                      as discounts,
         sum(o.net_amount) filter (where o.status <> 'cancelled')                           as net_sales,
         sum(o.shipping_fee) filter (where o.status <> 'cancelled')                         as shipping_fees,
         count(*) filter (where o.status <> 'cancelled')                                    as orders,
         count(*) filter (where o.status = 'cancelled')                                     as cancelled_orders
  from ss.orders o group by 1),
c as (
  select (o.placed_at at time zone 'Asia/Kolkata')::date as day, sum(i.qty * i.unit_cost) as cogs
  from ss.orders o join ss.order_items i on i.order_id = o.id where o.status <> 'cancelled' group by 1),
rc as (
  select (rt.refunded_at at time zone 'Asia/Kolkata')::date as day, sum(i.qty * i.unit_cost) as returned_cogs
  from ss.returns rt join ss.order_items i on i.id = rt.order_item_id where rt.status = 'refunded' group by 1),
r as (
  select (p.occurred_at at time zone 'Asia/Kolkata')::date as day, sum(p.amount) as refunds
  from ss.payments p where p.kind = 'refund' and p.status = 'succeeded' group by 1),
f as (
  select (p.occurred_at at time zone 'Asia/Kolkata')::date as day, sum(p.gateway_fee) as gateway_fees
  from ss.payments p where p.status = 'succeeded' group by 1),
m as (select day, sum(spend) as marketing from ss.campaign_daily group by 1),
s as (
  select (coalesce(sh.shipped_at, o.placed_at) at time zone 'Asia/Kolkata')::date as day, sum(sh.cost) as courier_cost
  from ss.shipments sh join ss.orders o on o.id = sh.order_id group by 1),
x as (select incurred_on as day, sum(amount) as opex from ss.expenses group by 1),
days as (select day from d union select day from r union select day from rc union select day from m union select day from x union select day from s)
select days.day,
       coalesce(d.orders, 0) as orders, coalesce(d.cancelled_orders, 0) as cancelled_orders,
       coalesce(d.gross_revenue, 0) as gross_revenue, coalesce(d.discounts, 0) as discounts,
       coalesce(d.net_sales, 0) as net_sales, coalesce(r.refunds, 0) as refunds,
       coalesce(d.net_sales, 0) - coalesce(r.refunds, 0) as net_revenue,
       coalesce(d.shipping_fees, 0) as shipping_fees_collected,
       coalesce(c.cogs, 0) - coalesce(rc.returned_cogs, 0) as cogs,
       coalesce(d.net_sales, 0) - coalesce(r.refunds, 0) - (coalesce(c.cogs, 0) - coalesce(rc.returned_cogs, 0)) as gross_profit,
       coalesce(m.marketing, 0) as marketing_spend,
       coalesce(s.courier_cost, 0) as courier_cost,
       coalesce(f.gateway_fees, 0) as gateway_fees,
       coalesce(x.opex, 0) as operating_expenses
from days left join d using (day) left join c using (day) left join rc using (day) left join r using (day) left join f using (day)
          left join m using (day) left join s using (day) left join x using (day);

create view ss.customer_metrics with (security_invoker = true) as
select c.id as customer_id, c.code, c.segment, c.acquired_on, c.channel as acquisition_channel, c.loyalty_tier,
       count(o.id) filter (where o.status <> 'cancelled')                      as orders,
       coalesce(sum(o.net_amount) filter (where o.status <> 'cancelled'), 0)   as net_sales,
       coalesce((select sum(p.amount) from ss.payments p join ss.orders o2 on o2.id = p.order_id
                 where o2.customer_id = c.id and p.kind = 'refund' and p.status = 'succeeded'), 0) as refunds,
       min(o.placed_at) filter (where o.status <> 'cancelled')                 as first_order_at,
       max(o.placed_at) filter (where o.status <> 'cancelled')                 as last_order_at,
       count(o.id) filter (where o.status = 'cancelled')                       as cancelled_orders
from ss.customers c left join ss.orders o on o.customer_id = c.id
group by c.id;

create view ss.campaign_performance with (security_invoker = true) as
select mc.id as campaign_id, mc.code, mc.name, mc.channel, mc.starts_on, mc.ends_on, mc.budget,
       coalesce(cd.spend, 0) as spend, coalesce(cd.impressions, 0) as impressions, coalesce(cd.clicks, 0) as clicks,
       coalesce(oo.orders, 0) as attributed_orders, coalesce(oo.revenue, 0) as attributed_net_sales,
       coalesce(oo.new_customers, 0) as new_customers
from ss.marketing_campaigns mc
left join (select campaign_id, sum(spend) spend, sum(impressions) impressions, sum(clicks) clicks
           from ss.campaign_daily group by 1) cd on cd.campaign_id = mc.id
left join (select o.campaign_id, count(*) orders, sum(o.net_amount) revenue,
                  count(*) filter (where not exists (select 1 from ss.orders p where p.customer_id = o.customer_id
                                                     and p.placed_at < o.placed_at and p.status <> 'cancelled')) new_customers
           from ss.orders o where o.campaign_id is not null and o.status <> 'cancelled' group by 1) oo on oo.campaign_id = mc.id;

-- ───────────────────────── Grants and RLS ─────────────────────────
revoke all on ss.product_variants, ss.marketing_campaigns, ss.campaign_daily, ss.payments, ss.web_events,
              ss.expenses, ss.incidents, ss.discussions from public, anon, authenticated;
revoke all on ss.finance_daily, ss.customer_metrics, ss.campaign_performance from public, anon, authenticated;
grant select on ss.product_variants, ss.marketing_campaigns, ss.campaign_daily, ss.payments, ss.web_events,
                ss.expenses, ss.incidents, ss.discussions, ss.finance_daily, ss.customer_metrics, ss.campaign_performance
  to ss_api, ss_seeder;
-- The seeder may (re)load these synthetic operational tables; the API only reads them.
grant insert, delete on ss.product_variants, ss.marketing_campaigns, ss.campaign_daily, ss.payments, ss.web_events,
                        ss.expenses, ss.incidents, ss.discussions
  to ss_seeder;

do $$
declare t text;
begin
  foreach t in array array['product_variants','marketing_campaigns','campaign_daily','payments','web_events',
                           'expenses','incidents','discussions'] loop
    execute format('alter table ss.%I enable row level security', t);
    execute format('create policy app_read on ss.%I for select to ss_api, ss_seeder using (true)', t);
    execute format('create policy seeder_insert on ss.%I for insert to ss_seeder with check (true)', t);
    execute format('create policy seeder_delete on ss.%I for delete to ss_seeder using (true)', t);
  end loop;
end $$;
