create extension if not exists "pgcrypto";

create table if not exists public.cars (
    id uuid primary key default gen_random_uuid(),
    slug text not null unique,
    brand text not null,
    model text not null,
    display_name text not null,
    body_type text,
    price_min_lakh numeric(10, 2) not null check (price_min_lakh >= 0),
    price_max_lakh numeric(10, 2) not null check (price_max_lakh >= price_min_lakh),
    fuel_types text[] not null default '{}',
    transmissions text[] not null default '{}',
    seating_capacity smallint,
    engine_min_cc integer,
    engine_max_cc integer,
    mileage_min_kmpl numeric(10, 2),
    mileage_max_kmpl numeric(10, 2),
    power_min_bhp numeric(10, 2),
    power_max_bhp numeric(10, 2),
    drive_type text,
    features text[] not null default '{}',
    specifications jsonb not null default '{}',
    summary text,
    image_url text,
    source_url text not null,
    scraped_at timestamptz not null default now(),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists cars_brand_idx on public.cars (brand);
create index if not exists cars_body_type_idx on public.cars (body_type);
create index if not exists cars_price_idx on public.cars (price_min_lakh, price_max_lakh);
create index if not exists cars_fuel_types_gin_idx on public.cars using gin (fuel_types);
create index if not exists cars_transmissions_gin_idx on public.cars using gin (transmissions);

create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

drop trigger if exists set_cars_updated_at on public.cars;
create trigger set_cars_updated_at
before update on public.cars
for each row execute function public.set_updated_at();

alter table public.cars enable row level security;

-- The browser never queries this table directly. FastAPI uses the backend-only
-- service-role key, which bypasses RLS. No public read/write policy is required.

