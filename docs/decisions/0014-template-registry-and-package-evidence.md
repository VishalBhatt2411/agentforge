# ADR-0014: Template registry immutability and package-level CLI evidence

- **Status:** Accepted (refines ADR-0010)
- **Date:** 2026-12-16

## Context
ADR-0010 gates unverified templates and says a successful CLI validation "flips the template version to `cli_verified`". Doing that
literally has two problems: (1) a template version would become trusted globally after a single run in one org, and (2) mutating a
registered template row breaks "versions are immutable", on which package reproducibility (same inputs ⇒ byte-identical package and
checksum) depends.

## Decision
1. **Template versions are immutable.** `sync_registry` inserts `(template_key, version)` once; the `source_checksum` of the files is
   stored and a changed source with an unchanged version is rejected. Packages pin the exact set (`template_set`) and the worker
   detects drift (`load_pinned`). The registry is written only with the **owner** DB role; app roles can only `SELECT`.
2. **Verification is evidence about a *package checksum*, not a mutable flag on a template.** A package built from an `unverified`
   template is *deployable* only when a `ValidationRun(kind = cli_agent_validate, status = passed)` exists for **that exact checksum**
   (any non-production org of the tenant; agent validation never runs against production). Evidence is queried fresh at request,
   approval, execution request and again by the worker pre-flight (`TEMPLATES_UNVERIFIED`).
3. Flipping a template manifest to `cli_verified` remains a deliberate, reviewed **source change** (new template version) made after
   the first live-org proving run (M10) — not a runtime side effect.
4. The production-deploy evidence chain is unchanged (ADR-0002) and additionally requires the package-level agent validation above
   (because passing agent tests in a test org already implies it was validated and deployed there).

## Consequences
- Stronger than ADR-0010's wording: trust is scoped to one checksum and cannot leak to other packages.
- Re-generating a package after any spec change yields a new checksum and therefore needs a new validation — consistent with
  Doc 1 §7.2 ("any change invalidates").
- First live-org run (M10) is still the only way to turn "unverified" templates into verified ones.
