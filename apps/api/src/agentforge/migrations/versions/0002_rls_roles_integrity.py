"""Row-level security, split DB roles, bootstrap functions and integrity triggers (ADR-0006, ADR-0008).

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

APP = "agentforge_app"
WORKER = "agentforge_worker"
ROLES = f"{APP}, {WORKER}"

# Standard tenant tables: organization_id = current org. `jobs` gets an extra worker policy below.
TENANT_TABLES = [
    "invitations",
    "clients",
    "sf_connections",
    "oauth_states",
    "org_inventory_snapshots",
    "projects",
    "requirements",
    "agent_specs",
    "ai_calls",
    "generation_runs",
    "packages",
    "artifacts",
    "validation_runs",
    "test_cases",
    "test_runs",
    "deployments",
    "approvals",
    "approval_revocations",
    "deployment_attempts",
    "deployment_components",
    "job_events",
    "audit_events",
    "jobs",
]
APPEND_ONLY = ["audit_events", "approvals", "approval_revocations"]


def upgrade() -> None:
    # ── roles (login/password are provisioned out-of-band by scripts/db-bootstrap) ──
    for role in (APP, WORKER):
        op.execute(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{role}') THEN "
            f"CREATE ROLE {role} NOLOGIN NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE; END IF; END $$;"
        )
    op.execute(f"GRANT USAGE ON SCHEMA public TO {ROLES}")

    # ── context helpers ──
    op.execute(
        "CREATE FUNCTION af_current_org() RETURNS uuid LANGUAGE sql STABLE AS "
        "$$ SELECT NULLIF(current_setting('app.current_org', true), '')::uuid $$"
    )
    op.execute(
        "CREATE FUNCTION af_current_user() RETURNS uuid LANGUAGE sql STABLE AS "
        "$$ SELECT NULLIF(current_setting('app.current_user', true), '')::uuid $$"
    )
    op.execute(f"GRANT EXECUTE ON FUNCTION af_current_org(), af_current_user() TO {ROLES}")

    # ── standard tenant isolation ──
    for t in TENANT_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {t} TO {ROLES} "
            "USING (organization_id = af_current_org()) WITH CHECK (organization_id = af_current_org())"
        )
        if t in APPEND_ONLY:
            op.execute(f"GRANT SELECT, INSERT ON {t} TO {ROLES}")
        else:
            op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {t} TO {ROLES}")

    # jobs: the worker must discover queued work across tenants (claim), nothing else relaxes.
    op.execute(f"CREATE POLICY worker_claim ON jobs TO {WORKER} USING (true) WITH CHECK (true)")

    # ── users: visible to self and to fellow members of the current org; written only via af_upsert_user ──
    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE users FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY users_select ON users FOR SELECT TO {ROLES} USING ("
        "id = af_current_user() OR id IN (SELECT user_id FROM memberships WHERE organization_id = af_current_org()))"
    )
    op.execute(f"GRANT SELECT ON users TO {ROLES}")

    # ── organizations ──
    op.execute("ALTER TABLE organizations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organizations FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY org_select ON organizations FOR SELECT TO {ROLES} USING ("
        "id = af_current_org() OR id IN (SELECT organization_id FROM memberships WHERE user_id = af_current_user()))"
    )
    op.execute(
        f"CREATE POLICY org_update ON organizations FOR UPDATE TO {ROLES} "
        "USING (id = af_current_org()) WITH CHECK (id = af_current_org())"
    )
    op.execute(f"GRANT SELECT ON organizations TO {ROLES}")
    op.execute(
        f"GRANT UPDATE (name, status, production_deployments_enabled, allow_self_approval, validation_freshness_hours) "
        f"ON organizations TO {ROLES}"
    )

    # ── memberships ──
    op.execute("ALTER TABLE memberships ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE memberships FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY m_select ON memberships FOR SELECT TO {ROLES} "
        "USING (organization_id = af_current_org() OR user_id = af_current_user())"
    )
    for cmd, clause in (
        ("INSERT", "WITH CHECK (organization_id = af_current_org())"),
        (
            "UPDATE",
            "USING (organization_id = af_current_org()) WITH CHECK (organization_id = af_current_org())",
        ),
        ("DELETE", "USING (organization_id = af_current_org())"),
    ):
        op.execute(f"CREATE POLICY m_{cmd.lower()} ON memberships FOR {cmd} TO {ROLES} {clause}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON memberships TO {ROLES}")

    # ── global registry: read-only for the app ──
    op.execute(f"GRANT SELECT ON templates TO {ROLES}")

    # ── SECURITY DEFINER bootstrap functions (the only legitimate cross-tenant writes) ──
    op.execute(
        """
        CREATE FUNCTION af_upsert_user(p_subject text, p_email text, p_name text) RETURNS uuid
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
        DECLARE v_id uuid; u users%ROWTYPE;
        BEGIN
          SELECT * INTO u FROM users WHERE auth_subject = p_subject;
          IF FOUND THEN
            -- avoid a write on every request: refresh only when something changed or the stamp is stale
            IF u.email = lower(p_email) AND (p_name IS NULL OR u.name IS NOT DISTINCT FROM p_name)
               AND u.last_login_at > now() - interval '5 minutes' THEN
              RETURN u.id;
            END IF;
            UPDATE users SET email = lower(p_email), name = COALESCE(p_name, name), last_login_at = now()
            WHERE id = u.id;
            RETURN u.id;
          END IF;
          INSERT INTO users (auth_subject, email, name, last_login_at)
          VALUES (p_subject, lower(p_email), p_name, now())
          ON CONFLICT (auth_subject) DO UPDATE
            SET email = excluded.email, name = COALESCE(excluded.name, users.name), last_login_at = now()
          RETURNING id INTO v_id;
          RETURN v_id;
        END $$;
        """
    )
    op.execute(
        """
        CREATE FUNCTION af_create_organization(p_user uuid, p_name text, p_slug text) RETURNS uuid
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
        DECLARE v_org uuid;
        BEGIN
          IF p_user IS DISTINCT FROM af_current_user() THEN
            RAISE EXCEPTION 'user mismatch' USING ERRCODE = '42501';
          END IF;
          INSERT INTO organizations (name, slug) VALUES (p_name, p_slug) RETURNING id INTO v_org;
          INSERT INTO memberships (organization_id, user_id, role, status) VALUES (v_org, p_user, 'OWNER', 'active');
          INSERT INTO audit_events (organization_id, actor_id, event_type, target_type, target_id, payload)
          VALUES (v_org, p_user, 'organization.created', 'organization', v_org::text, jsonb_build_object('slug', p_slug));
          RETURN v_org;
        END $$;
        """
    )
    op.execute(
        """
        CREATE FUNCTION af_accept_invitations(p_user uuid, p_email text) RETURNS integer
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
        DECLARE r record; n integer := 0;
        BEGIN
          IF p_user IS DISTINCT FROM af_current_user() THEN
            RAISE EXCEPTION 'user mismatch' USING ERRCODE = '42501';
          END IF;
          FOR r IN SELECT id, organization_id, role FROM invitations
                   WHERE status = 'pending' AND lower(email) = lower(p_email) AND expires_at > now() LOOP
            INSERT INTO memberships (organization_id, user_id, role, status)
            VALUES (r.organization_id, p_user, r.role, 'active') ON CONFLICT DO NOTHING;
            UPDATE invitations SET status = 'accepted', accepted_at = now() WHERE id = r.id;
            INSERT INTO audit_events (organization_id, actor_id, event_type, target_type, target_id, payload)
            VALUES (r.organization_id, p_user, 'invitation.accepted', 'invitation', r.id::text,
                    jsonb_build_object('role', r.role));
            n := n + 1;
          END LOOP;
          RETURN n;
        END $$;
        """
    )
    op.execute(
        "REVOKE ALL ON FUNCTION af_upsert_user(text,text,text), af_create_organization(uuid,text,text), "
        "af_accept_invitations(uuid,text) FROM PUBLIC"
    )
    op.execute(
        f"GRANT EXECUTE ON FUNCTION af_upsert_user(text,text,text), af_create_organization(uuid,text,text), "
        f"af_accept_invitations(uuid,text) TO {ROLES}"
    )

    # ── append-only evidence ──
    op.execute(
        "CREATE FUNCTION af_block_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
        "RAISE EXCEPTION '% on % is not permitted (append-only)', TG_OP, TG_TABLE_NAME USING ERRCODE = '42501'; END $$"
    )
    for t in APPEND_ONLY:
        op.execute(
            f"CREATE TRIGGER trg_{t}_append_only BEFORE UPDATE OR DELETE ON {t} "
            "FOR EACH ROW EXECUTE FUNCTION af_block_mutation()"
        )

    # ── approved specs are read-only (they may only become 'superseded') ──
    op.execute(
        """
        CREATE FUNCTION af_agent_spec_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            IF OLD.status IN ('approved', 'superseded') THEN
              RAISE EXCEPTION 'approved agent specs cannot be deleted' USING ERRCODE = '42501';
            END IF;
            RETURN OLD;
          END IF;
          IF OLD.status = 'approved' THEN
            IF NEW.status NOT IN ('approved', 'superseded')
               OR NEW.spec_json IS DISTINCT FROM OLD.spec_json
               OR NEW.version IS DISTINCT FROM OLD.version
               OR NEW.project_id IS DISTINCT FROM OLD.project_id
               OR NEW.requirement_id IS DISTINCT FROM OLD.requirement_id
               OR NEW.approved_by IS DISTINCT FROM OLD.approved_by
               OR NEW.approved_at IS DISTINCT FROM OLD.approved_at THEN
              RAISE EXCEPTION 'approved agent specs are immutable' USING ERRCODE = '42501';
            END IF;
          ELSIF OLD.status = 'superseded' AND NEW IS DISTINCT FROM OLD THEN
            RAISE EXCEPTION 'superseded agent specs are immutable' USING ERRCODE = '42501';
          END IF;
          RETURN NEW;
        END $$;
        """
    )
    op.execute(
        "CREATE TRIGGER trg_agent_spec_guard BEFORE UPDATE OR DELETE ON agent_specs "
        "FOR EACH ROW EXECUTE FUNCTION af_agent_spec_guard()"
    )

    # ── packages & artifacts are content-addressed and immutable ──
    op.execute(
        """
        CREATE FUNCTION af_package_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'packages are immutable and cannot be deleted' USING ERRCODE = '42501';
          END IF;
          IF NEW.checksum IS DISTINCT FROM OLD.checksum OR NEW.manifest IS DISTINCT FROM OLD.manifest
             OR NEW.template_set IS DISTINCT FROM OLD.template_set OR NEW.api_version IS DISTINCT FROM OLD.api_version
             OR NEW.storage_prefix IS DISTINCT FROM OLD.storage_prefix OR NEW.file_count IS DISTINCT FROM OLD.file_count
             OR NEW.size_bytes IS DISTINCT FROM OLD.size_bytes OR NEW.spec_id IS DISTINCT FROM OLD.spec_id
             OR NEW.project_id IS DISTINCT FROM OLD.project_id THEN
            RAISE EXCEPTION 'package content is immutable' USING ERRCODE = '42501';
          END IF;
          RETURN NEW;
        END $$;
        """
    )
    op.execute(
        "CREATE TRIGGER trg_package_guard BEFORE UPDATE OR DELETE ON packages "
        "FOR EACH ROW EXECUTE FUNCTION af_package_guard()"
    )
    op.execute(
        """
        CREATE FUNCTION af_artifact_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'artifacts are immutable and cannot be deleted' USING ERRCODE = '42501';
          END IF;
          IF NEW.path IS DISTINCT FROM OLD.path OR NEW.checksum IS DISTINCT FROM OLD.checksum
             OR NEW.size_bytes IS DISTINCT FROM OLD.size_bytes OR NEW.package_id IS DISTINCT FROM OLD.package_id THEN
            RAISE EXCEPTION 'artifact content is immutable' USING ERRCODE = '42501';
          END IF;
          RETURN NEW;
        END $$;
        """
    )
    op.execute(
        "CREATE TRIGGER trg_artifact_guard BEFORE UPDATE OR DELETE ON artifacts "
        "FOR EACH ROW EXECUTE FUNCTION af_artifact_guard()"
    )

    # ── a connection's identity never changes: a different org is a different connection ──
    op.execute(
        """
        CREATE FUNCTION af_connection_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.sf_org_id IS DISTINCT FROM OLD.sf_org_id OR NEW.org_type IS DISTINCT FROM OLD.org_type
             OR NEW.client_id IS DISTINCT FROM OLD.client_id THEN
            RAISE EXCEPTION 'connection identity (org id / type / client) is immutable' USING ERRCODE = '42501';
          END IF;
          RETURN NEW;
        END $$;
        """
    )
    op.execute(
        "CREATE TRIGGER trg_connection_guard BEFORE UPDATE ON sf_connections "
        "FOR EACH ROW EXECUTE FUNCTION af_connection_guard()"
    )

    # ── deployments: binding columns immutable, DB-level state machine, DB-level approval binding ──
    op.execute(
        """
        CREATE FUNCTION af_deployment_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE a approvals%ROWTYPE; pkg_checksum text; c sf_connections%ROWTYPE;
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'deployments are never deleted (audit)' USING ERRCODE = '42501';
          END IF;

          IF TG_OP = 'INSERT' THEN
            SELECT checksum INTO pkg_checksum FROM packages WHERE id = NEW.package_id;
            IF pkg_checksum IS DISTINCT FROM NEW.package_checksum THEN
              RAISE EXCEPTION 'deployment checksum must equal the package checksum' USING ERRCODE = '23514';
            END IF;
            SELECT * INTO c FROM sf_connections WHERE id = NEW.connection_id;
            IF c.sf_org_id IS DISTINCT FROM NEW.sf_org_id OR c.org_type IS DISTINCT FROM NEW.org_type THEN
              RAISE EXCEPTION 'deployment target must equal the connection identity' USING ERRCODE = '23514';
            END IF;
            IF NEW.status <> 'draft' THEN
              RAISE EXCEPTION 'deployments are created as draft' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
          END IF;

          IF NEW.project_id IS DISTINCT FROM OLD.project_id OR NEW.package_id IS DISTINCT FROM OLD.package_id
             OR NEW.package_checksum IS DISTINCT FROM OLD.package_checksum
             OR NEW.connection_id IS DISTINCT FROM OLD.connection_id OR NEW.sf_org_id IS DISTINCT FROM OLD.sf_org_id
             OR NEW.org_type IS DISTINCT FROM OLD.org_type OR NEW.requested_by IS DISTINCT FROM OLD.requested_by THEN
            RAISE EXCEPTION 'deployment binding columns are immutable' USING ERRCODE = '42501';
          END IF;

          IF NEW.status IS DISTINCT FROM OLD.status THEN
            IF NOT ((OLD.status = 'draft' AND NEW.status = 'pending_approval')
                 OR (OLD.status = 'pending_approval' AND NEW.status IN ('approved', 'rejected'))
                 OR (OLD.status = 'approved' AND NEW.status IN ('deploying', 'failed'))
                 OR (OLD.status = 'deploying' AND NEW.status IN ('succeeded', 'failed'))) THEN
              RAISE EXCEPTION 'illegal deployment transition % -> %', OLD.status, NEW.status USING ERRCODE = '23514';
            END IF;

            IF NEW.status IN ('approved', 'deploying') THEN
              SELECT * INTO a FROM approvals WHERE deployment_id = NEW.id;
              IF NOT FOUND OR a.decision <> 'approved'
                 OR a.package_checksum <> NEW.package_checksum OR a.sf_org_id <> NEW.sf_org_id
                 OR a.connection_id <> NEW.connection_id OR a.package_id <> NEW.package_id THEN
                RAISE EXCEPTION 'no approval bound to this deployment, org and checksum' USING ERRCODE = '42501';
              END IF;
              IF NEW.status = 'deploying' AND EXISTS (SELECT 1 FROM approval_revocations r WHERE r.approval_id = a.id) THEN
                RAISE EXCEPTION 'approval has been revoked' USING ERRCODE = '42501';
              END IF;
            END IF;
          ELSIF OLD.status IN ('rejected', 'succeeded', 'failed') THEN
            RAISE EXCEPTION 'terminal deployments are never edited' USING ERRCODE = '42501';
          END IF;
          RETURN NEW;
        END $$;
        """
    )
    op.execute(
        "CREATE TRIGGER trg_deployment_guard BEFORE INSERT OR UPDATE OR DELETE ON deployments "
        "FOR EACH ROW EXECUTE FUNCTION af_deployment_guard()"
    )


def downgrade() -> None:
    for trg, tbl in (
        ("trg_deployment_guard", "deployments"),
        ("trg_connection_guard", "sf_connections"),
        ("trg_artifact_guard", "artifacts"),
        ("trg_package_guard", "packages"),
        ("trg_agent_spec_guard", "agent_specs"),
    ):
        op.execute(f"DROP TRIGGER IF EXISTS {trg} ON {tbl}")
    for t in APPEND_ONLY:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{t}_append_only ON {t}")
    for fn in (
        "af_deployment_guard()",
        "af_connection_guard()",
        "af_artifact_guard()",
        "af_package_guard()",
        "af_agent_spec_guard()",
        "af_block_mutation()",
        "af_accept_invitations(uuid,text)",
        "af_create_organization(uuid,text,text)",
        "af_upsert_user(text,text,text)",
        "af_current_user()",
        "af_current_org()",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {fn} CASCADE")
