"""Harden invitation acceptance (use the stored verified email) and freeze deployment evidence once submitted.

Revision ID: 0003
Revises: 0002
"""

from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION af_accept_invitations(p_user uuid, p_email text) RETURNS integer
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
        DECLARE r record; n integer := 0; v_email text;
        BEGIN
          IF p_user IS DISTINCT FROM af_current_user() THEN
            RAISE EXCEPTION 'user mismatch' USING ERRCODE = '42501';
          END IF;
          -- Never trust the caller-supplied address: use the one stored for this user (set only from verified tokens).
          SELECT lower(email) INTO v_email FROM users WHERE id = p_user;
          IF v_email IS NULL THEN RETURN 0; END IF;
          FOR r IN SELECT id, organization_id, role FROM invitations
                   WHERE status = 'pending' AND lower(email) = v_email AND expires_at > now() LOOP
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
        """
        CREATE OR REPLACE FUNCTION af_deployment_guard() RETURNS trigger LANGUAGE plpgsql AS $$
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

          IF OLD.status <> 'draft' AND (NEW.validation_run_id IS DISTINCT FROM OLD.validation_run_id
             OR NEW.test_run_id IS DISTINCT FROM OLD.test_run_id) THEN
            RAISE EXCEPTION 'deployment evidence is frozen once submitted' USING ERRCODE = '42501';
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


def downgrade() -> None:
    raise NotImplementedError("Security hardening is not reverted; restore from backup if needed.")
