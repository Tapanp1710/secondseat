-- Sunday: the seeder may merge local-language product aliases (Devanagari/Telugu) into an existing demo catalogue.
-- Column-level only; the API role (ss_api) is unchanged.
grant update (aliases) on sd.products to ss_seeder;
