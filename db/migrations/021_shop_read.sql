-- Additive: lets the shop service read back its own committed checkout (idempotent replay) without table access.
BEGIN;
CREATE FUNCTION shop.get_checkout(p_run uuid, p_req uuid)
RETURNS TABLE(state text, amount bigint, order_amount bigint, charge_amount bigint, order_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
  SELECT i.state, i.amount, o.amount, c.amount, o.id
    FROM shop.intent i
    LEFT JOIN shop.shop_order o ON o.run=i.run AND o.req=i.req
    LEFT JOIN shop.charge c ON c.run=i.run AND c.req=i.req
   WHERE i.run=p_run AND i.req=p_req $$;
REVOKE EXECUTE ON FUNCTION shop.get_checkout FROM PUBLIC;
GRANT EXECUTE ON FUNCTION shop.get_checkout TO nw_shop;
COMMIT;
