-- Create the unprivileged application role used at runtime.
-- The admin role (agenterp) is created by the POSTGRES_USER env var.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agent_erp_app') THEN
        CREATE ROLE agent_erp_app LOGIN PASSWORD 'agenterp_app'
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT;
    END IF;
END $$;
