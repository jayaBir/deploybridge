-- Provisioned only by the dedicated installer. Shared test databases never get this pin.
CREATE TABLE b1.deployment(
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 tenant uuid NOT NULL REFERENCES b1.installations, database_name name NOT NULL DEFAULT current_database());
REVOKE ALL ON b1.deployment FROM PUBLIC,db_api,db_dispatch,db_worker,db_flow;
ALTER TABLE b1.deployment ENABLE ROW LEVEL SECURITY;
ALTER TABLE b1.deployment FORCE ROW LEVEL SECURITY;

-- The migration owner checks the complete tenant catalog, independent of caller visibility.
-- Keep the catalog stable through the transaction, including against a concurrent insert.
CREATE FUNCTION b1.regional() RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER
 SET search_path=pg_catalog AS $$
DECLARE customer uuid;
BEGIN
 LOCK TABLE bridge.tenants,b1.deployment IN SHARE MODE;
 SELECT d.tenant INTO customer FROM b1.deployment d
 JOIN bridge.tenants t ON t.id=d.tenant JOIN b1.installations i ON i.tenant=t.id
 WHERE d.database_name=current_database() AND t.name='Alder Quay Logistics'
 AND i.region='eu-west-1' AND i.worker='db_dispatch'
 AND NOT EXISTS(SELECT FROM bridge.tenants other WHERE other.id<>d.tenant)
 FOR UPDATE OF i;
 RETURN customer;
END $$;
REVOKE ALL ON FUNCTION b1.regional() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION b1.regional() TO db_api,db_dispatch;

ALTER TABLE b1.cases DROP CONSTRAINT cases_state_check,
 ADD CHECK(state IN ('hold','pending','ready','rejected','manual','uncertain','recorded','stale'));

-- Backfill existing databases without rewriting the proposal or its votes.
WITH retired AS (
 UPDATE b1.cases c SET state='stale' FROM b1.installations i
 WHERE c.tenant=i.tenant AND c.revision<>i.revision AND c.state IN ('pending','ready')
 RETURNING c.tenant,c.ticket,c.revision,i.revision AS current_revision
)
INSERT INTO b1.history(tenant,ticket,event)
SELECT tenant,ticket,format('configuration changed from revision %s to %s',revision,current_revision) FROM retired;

SET LOCAL ROLE db_flow;
CREATE FUNCTION b1.retire() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
 SET search_path=pg_catalog,b1 AS $$
BEGIN
 WITH retired AS (
   UPDATE cases SET state='stale' WHERE tenant=NEW.tenant AND revision<>NEW.revision
     AND state IN ('pending','ready') RETURNING tenant,ticket,revision
 )
 INSERT INTO history(tenant,ticket,event,principal)
 SELECT tenant,ticket,format('configuration changed from revision %s to %s',revision,NEW.revision),
   (SELECT principal FROM bridge.identity()) FROM retired;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION b1.retire() FROM PUBLIC;
RESET ROLE;
CREATE TRIGGER retire AFTER UPDATE OF revision ON b1.installations
 FOR EACH ROW WHEN (OLD.revision IS DISTINCT FROM NEW.revision) EXECUTE FUNCTION b1.retire();
