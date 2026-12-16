# Source document 2 — Final MVP Architecture & Implementation Blueprint (text extraction)

> Plain-text extraction of docs/source/doc2_*.docx for searchability. The .docx is authoritative. Tables are flattened (one cell per line).

AgentForge – Final MVP Architecture &amp; Implementation Blueprint
Architecture finalized  |  MVP development plan
# 0. How to use this document
This document is the build specification for the AgentForge MVP. It is written to be handed to an AI coding assistant (such as Claude) or a developer, who should be able to build the application from it without further explanation.
## Reading rules
Sections 1–7 describe what to build. Section 8 records decisions that resolve gaps and conflicts in Sections 1–7. Section 9 sets the order in which to build. Section 10 lists questions the product owner must answer.
If two parts of this document disagree, follow this order of precedence: Section 8, then Section 1 (scope), then Sections 5–6 (data model and API), then code samples.
Code samples (JSON, SQL, API examples, folder tree) are starting points. Keep their names and structure, and complete them where needed.
MUST and MUST NOT mark rules that cannot be relaxed. SHOULD marks a strong default that may change only with a written reason.
Do not build anything marked “Later release” or “No” in the Product scope table. If something is not described in this document, ask before building it.
## Non-negotiable rules
MUST NOT deploy to, or modify, a Salesforce production org. The MVP targets sandboxes only.
MUST record a human approval before any deployment is executed.
MUST scope every database query and API call to the caller’s organization (tenant), enforced in application code and by PostgreSQL Row Level Security.
MUST encrypt Salesforce access and refresh tokens at rest (envelope encryption) and never log or return them.
MUST produce Salesforce files only through versioned templates. The AI proposes structured values; it never writes raw metadata directly into a deployment package.
MUST validate every AI output against a JSON schema before it is stored or used.
MUST run generation, validation, testing and deployment as asynchronous background jobs.
MUST NOT overwrite an approved specification or artifact set; create a new version instead.
MUST write an audit event for every connection change, approval, generation and deployment.
## Glossary
Key terms used throughout this document:
Term
Meaning
Organization (partner)
A Salesforce consulting company using AgentForge. This is the tenant.
Client
A customer of the partner. Owns one or more Salesforce connections.
Salesforce connection (org)
A client’s Salesforce environment connected through OAuth. MVP: sandboxes only.
Project
One implementation effort: one client, one connection, one agent.
Requirement
Versioned business-requirement text entered or uploaded by a user.
Agent spec
Versioned, structured JSON design of the agent, produced by the AI and approved by an architect.
Template
Versioned Jinja2 template that turns agent-spec values into Salesforce source files.
Artifact
A generated source file: Agent Script, metadata XML, Flow, Apex, permission set, test definition or manifest.
Agentforce
Salesforce’s platform for building AI agents inside Salesforce.
Agent Script
Salesforce’s script format for defining an Agentforce agent’s topics, instructions and actions.
Flow / Invocable Apex
Salesforce automation (declarative / code) that agent actions call.
Metadata API / Salesforce CLI
Salesforce tools used to retrieve and deploy configuration.
Job
A background task (Celery) whose status the frontend polls through GET /api/v1/jobs/{id}.
## Product summary
Build AgentForge as a multi-tenant, AI-assisted Agentforce implementation platform for Salesforce consulting companies.
The product's core promise:
Convert a Salesforce consulting partner's business requirements into a validated Agentforce implementation package, with AI-generated configurations, automated tests, documentation and controlled sandbox deployment.
We will not try to replace Salesforce Agentforce Builder or Salesforce DX. We will orchestrate them, add intelligence, and make the implementation process repeatable.
# 1. Final product definition
## AgentForge
The Agentforce Implementation Factory
## Target customer
Salesforce consulting companies, Salesforce implementation partners and Salesforce development teams.
## Primary user personas
Salesforce Solution Architect
Salesforce Technical Architect
Salesforce Developer
Salesforce QA Engineer
Project Manager / Delivery Lead
## MVP outcome
One natural-language requirement → one complete, validated Agentforce implementation package → human approval → sandbox deployment.
## Product scope: what we will and won't build
Capability
MVP decision
Multiple consulting companies
Yes
Multiple client Salesforce orgs
Yes
OAuth-based Salesforce connection
Yes
Business requirement analyzer
Yes
Agent architecture generator
Yes
Template-driven metadata generation
Yes
Agent Script generation
Yes, for supported agent types
Flow/Apex generation
Limited, template-based
Automated test generation
Yes
Sandbox deployment
Yes
Human deployment approval
Mandatory
Production deployment
Later release
Agent runtime monitoring
Later release
Marketplace for templates
Later release
Autonomous production modifications
No
Scope discipline: The first release supports one well-defined internal sales productivity agent. We will not claim to support every Agentforce agent type until we have validated the metadata and deployment process for each.
# 2. Final architecture
## Architecture layers
Layer
Technology
Responsibility
Frontend
Next.js + React + TypeScript
User experience
UI components
Tailwind CSS + component library
Consistent application design
Backend
Python + FastAPI
Business APIs
AI orchestration
Structured LLM workflows
Requirements and artifact generation
Template engine
Jinja2 + versioned JSON schemas
Deterministic Salesforce artifact generation
Salesforce integration
Salesforce CLI, REST API, Metadata API
Org discovery and deployment
Database
PostgreSQL
Multi-tenant application data
Background processing
Redis + Celery
Scans, generation and deployment
File storage
S3-compatible object storage
Generated source and deployment packages
Authentication
OIDC-compatible identity provider
Application authentication
Monitoring
OpenTelemetry + centralized logs
Reliability and observability
## The most important architecture principle
Separate the AI engine from the Salesforce deployment engine.
The AI engine proposes what to build.
The deterministic template engine creates the actual files.
The validation engine checks those files.
The deployment engine executes approved operations.
This separation makes AgentForge safer, easier to debug and more commercially credible.
## Complete implementation workflow
Consulting Partner Login
   ↓
Create Client Project
   ↓
Connect Salesforce Sandbox
   ↓
Discover Org Metadata
   ↓
Enter Business Requirements
   ↓
AI Requirement Analyzer
   ↓
Structured Agent Specification
   ↓
Architect Reviews Design
   ↓
Template-Based Artifact Generator
   ↓
Static Metadata Validation
   ↓
Generate Test Scenarios
   ↓
Deploy to Sandbox
   ↓
Execute Agent Tests
   ↓
Validation Passed?
   ├── No  → Generate Fix Recommendations
   └── Yes → Human Deployment Approval → Implementation Package Ready
Production deployment is deliberately outside the MVP.
# 3. Exact MVP functional specification
The product has eight screens.
## Product screens
### 01. Partner Dashboard
Total implementation projects
Connected client orgs
Agents generated
Pending approvals
Deployment success rate
Recent project activity
### 02. Client &amp; Org Management
Create client account
Connect Salesforce sandbox through OAuth
Display org name, ID, edition and API version
Check Agentforce availability and permissions
Test connection and disconnect
### 03. Implementation Projects
Create implementation project
Select client and Salesforce org
Choose agent type
Enter business requirements
Upload BRD or process documentation
Track project status
### 04. AI Agent Designer
Requirement analysis
Suggested agent architecture
Topic and instruction generation
Action and Flow recommendations
Security and permission recommendations
Editable specification
Architect approval
### 05. Artifact Generator
Select approved templates
Generate Agent Script and metadata
Generate Flow and Apex artifacts where needed
Generate permission sets
Generate deployment manifest
Preview and download source files
### 06. Testing Center
Generate test cases
Positive and negative tests
Security tests
Multi-turn conversation tests
Run tests against sandbox
Display failures and recommendations
### 07. Deployment Center
Deployment preview
Dependency validation
Approval request
Approval or rejection
Sandbox deployment
Deployment logs and result
### 08. Documentation &amp; Reports
Solution design document
Agent architecture document
Action inventory
Test execution report
Deployment report
Implementation handover document
## MVP acceptance criteria
The MVP is complete only when it can demonstrate this end-to-end scenario:
A consulting partner logs in.
Creates a client and connects a Salesforce sandbox.
Enters the Sales Productivity Agent requirement.
AgentForge discovers the relevant Salesforce objects and fields.
AI generates a structured architecture.
An architect edits and approves the design.
AgentForge generates Salesforce source files using versioned templates.
Static validation and automated tests are executed.
A developer reviews the deployment package.
An authorized person approves deployment.
AgentForge deploys the agent to the sandbox.
The platform records deployment results and produces a handover report.
No production deployment or automatic production activation in the MVP.
# 4. AI generation strategy – how to make it reliable
This is the most important part of the technical design.
Use a four-stage generation pipeline rather than one giant AI prompt.
Business Requirement
   ↓
Stage 1: Requirement Extraction → Validated JSON Specification
   ↓
Stage 2: Architecture Generation → Approved Agent Blueprint
   ↓
Stage 3: Template Selection
   ↓
Stage 4: Artifact Generation
   ↓
Static Validation → Valid?
   ├── No  → Correction Suggestions
   └── Yes → Ready for Architect Review
## Stage 1 – Requirement extraction
The AI must identify:
Business objective
Users and personas
Data requirements
Actions
Business rules
Exception scenarios
Security restrictions
Success criteria
Example structured output:
{
  "agent_name": "SalesProductivityAgent",
  "agent_type": "internal",
  "business_objective": "Improve sales productivity",
  "topics": [
    {
      "name": "OpportunitySummary",
      "purpose": "Summarize opportunity information",
      "required_objects": [
        "Opportunity",
        "Account"
      ]
    },
    {
      "name": "FollowUpManagement",
      "purpose": "Create follow-up tasks",
      "required_objects": [
        "Task",
        "Opportunity"
      ]
    }
  ],
  "actions": [
    "GetOpportunityDetails",
    "CreateFollowUpTask"
  ],
  "guardrails": [
    "Respect Salesforce record access",
    "Never create a task without confirmation"
  ]
}
This is an illustrative application-level specification, not deployable Salesforce metadata.
## Stage 2 – Architecture generation
The AI selects the appropriate implementation patterns:
Standard Salesforce actions
Flow
Invocable Apex
Agent Script
Prompt templates where required
The architecture generator should use a rule engine to enforce technical constraints. AI should not independently decide that every business operation requires Apex.
## Stage 3 – Template selection
Create a template registry.
Template ID
Purpose
AGT-INT-001
Internal sales agent
TOP-OPP-001
Opportunity retrieval topic
ACT-FLOW-001
Flow-backed agent action
ACT-APEX-001
Invocable Apex action
SEC-PS-001
Agent permission set
TST-AGT-001
Agent test suite
Every template needs:
Template ID and version
Compatible Salesforce API versions
Input JSON schema
Output file definitions
Dependency information
Validation rules
Unit tests
## Stage 4 – Artifact generation
The AI produces structured values.
The Jinja2 engine inserts those values into predefined Salesforce templates.
For example:
Input:
  Agent name
  Business purpose
  Topics
  Actions
  Guardrails
        ↓
Jinja2 Template Engine
        ↓
Output:
  Agent Script
  Metadata XML
  Flow source
  Apex source (if required)
  Permission set
  Test definitions
  Package manifest
This hybrid approach is better than asking an LLM to write arbitrary Salesforce XML from scratch.
Version compatibility is mandatory. Salesforce's newer v68 metadata model uses AiAuthoringBundle, AiAgentDefinition and AiAgentDefinitionVersion. Agent Script agents require their authoring bundle when deployed. Older API versions use different metadata structures. AgentForge should maintain version-specific template adapters rather than assume a single format. 
# 5. Database design – exact MVP schema
Use PostgreSQL with UUID primary keys, tenant isolation and explicit relationships.
The critical multi-tenant principle:
One consulting partner can manage multiple clients, and each client can have multiple Salesforce orgs and implementation projects.
## Database entity relationship
ORGANIZATIONS ── has ──&gt; MEMBERSHIPS &lt;── belongs ── USERS
ORGANIZATIONS ── manages ──&gt; CLIENTS ── has ──&gt; SF_CONNECTIONS
CLIENTS ── owns ──&gt; PROJECTS ── targets ──&gt; SF_CONNECTIONS
PROJECTS ──&gt; REQUIREMENTS, AGENT_SPECS, ARTIFACTS, TEST_RUNS, DEPLOYMENTS
DEPLOYMENTS ── gated by ──&gt; APPROVALS &lt;── approves ── USERS
ORGANIZATIONS ── records ──&gt; AUDIT_EVENTS
TEMPLATES ── generates ──&gt; ARTIFACTS
## Table specifications
Table
Important columns
Purpose
organizations
id, name, slug, status
Consulting partner tenants
users
id, email, name, auth_subject
Application users
memberships
organization_id, user_id, role
Tenant membership and roles
clients
id, organization_id, name
Partner's end customers
sf_connections
id, client_id, instance_url, org_id, encrypted_tokens
Salesforce connections
projects
id, client_id, connection_id, name, status
Implementation projects
requirements
id, project_id, content, version, status
Business requirements
agent_specs
id, project_id, specification_json, version, status
Structured agent design
templates
id, template_key, version, api_version, status
Versioned generation templates
artifacts
id, project_id, template_id, file_path, checksum, status
Generated source files
validation_runs
id, project_id, status, results_json
Static validation
test_cases
id, project_id, test_name, test_definition
Test specifications
test_runs
id, project_id, status, results_json
Executed tests
deployments
id, project_id, target_org_id, status, metadata
Deployment records
approvals
id, deployment_id, approver_id, status
Human authorization
audit_events
id, organization_id, actor_id, event_type, payload
Audit trail
## Important database design decisions
### 1. Tenant isolation
Every partner-owned entity must have an organization_id, either directly or through a verified parent relationship.
Use PostgreSQL Row Level Security (RLS) as a second layer of protection, not just application-level filters.
### 2. Salesforce token security
Never store Salesforce access or refresh tokens in plaintext.
Use envelope encryption with a managed KMS key. The application database stores encrypted token material and key references. Restrict token access to the Salesforce connector service.
### 3. Artifact storage
Store large generated files in private object storage. The artifacts table stores:
File key
Artifact type
Template version
SHA-256 checksum
Generation version
Validation status
### 4. Versioning
Never overwrite an approved agent specification or artifact set. Generate a new version and preserve the prior version for comparison and audit.
## Core SQL migration – initial implementation
Here is a starting migration for the most important tables. It can be expanded into separate production migrations.
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE TABLE organizations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(200) NOT NULL,
    slug VARCHAR(100) UNIQUE NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    auth_subject VARCHAR(255) UNIQUE NOT NULL,
    email VARCHAR(255) NOT NULL,
    name VARCHAR(200),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE memberships (
    organization_id UUID REFERENCES organizations(id),
    user_id UUID REFERENCES users(id),
    role VARCHAR(30) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (organization_id, user_id)
);
CREATE TABLE clients (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id),
    name VARCHAR(200) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE sf_connections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id UUID NOT NULL REFERENCES clients(id),
    org_id VARCHAR(18) NOT NULL,
    instance_url TEXT NOT NULL,
    encrypted_tokens BYTEA NOT NULL,
    api_version VARCHAR(20),
    status VARCHAR(20) DEFAULT 'connected',
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_id UUID NOT NULL REFERENCES clients(id),
    connection_id UUID NOT NULL REFERENCES sf_connections(id),
    name VARCHAR(200) NOT NULL,
    agent_type VARCHAR(30) NOT NULL,
    status VARCHAR(30) DEFAULT 'draft',
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE requirements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id),
    version INTEGER NOT NULL,
    content TEXT NOT NULL,
    status VARCHAR(30) DEFAULT 'draft',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(project_id, version)
);
CREATE TABLE agent_specs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id),
    version INTEGER NOT NULL,
    specification_json JSONB NOT NULL,
    status VARCHAR(30) DEFAULT 'draft',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(project_id, version)
);
CREATE TABLE artifacts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id),
    template_key VARCHAR(100) NOT NULL,
    template_version VARCHAR(30) NOT NULL,
    file_path TEXT NOT NULL,
    checksum VARCHAR(64) NOT NULL,
    status VARCHAR(30) DEFAULT 'generated',
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE approvals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id),
    approver_id UUID NOT NULL REFERENCES users(id),
    decision VARCHAR(20) NOT NULL,
    comments TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE audit_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id),
    actor_id UUID REFERENCES users(id),
    event_type VARCHAR(100) NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW()
);
This is the foundation migration, not the complete production schema. In particular, before implementing deployment, add dedicated deployments, validation_runs, test_cases, test_runs and templates tables, foreign-key indexes, tenant-aware constraints and RLS policies.
# 6. Exact API endpoint design
Use REST APIs under /api/v1.
## Endpoints
### A. Authentication and organization
Method
Endpoint
Purpose
GET
/auth/me
Get current user
GET
/organizations
List accessible partners
POST
/organizations
Create partner organization
GET
/organizations/{id}/members
List members
POST
/organizations/{id}/members
Invite member
Roles: OWNER, ADMIN, ARCHITECT, DEVELOPER, QA, VIEWER.
Deployment approval should require a distinct permission from artifact generation.
### B. Client and Salesforce connectivity
Method
Endpoint
Purpose
POST
/clients
Create client
GET
/clients
List clients
POST
/clients/{id}/salesforce/connect
Start OAuth flow
GET
/salesforce/oauth/callback
OAuth callback
GET
/salesforce/connections/{id}
Get connection details
POST
/salesforce/connections/{id}/test
Test connection
DELETE
/salesforce/connections/{id}
Disconnect org
POST
/salesforce/connections/{id}/discover
Discover org metadata
GET
/salesforce/connections/{id}/inventory
Retrieve inventory
OAuth should use an authorization-code flow with PKCE where supported by the chosen Salesforce external-client application configuration. Validate state, redirect URIs and token audience; do not accept arbitrary callback URLs.
### C. Projects and requirements
Method
Endpoint
Purpose
POST
/projects
Create project
GET
/projects
List projects
GET
/projects/{id}
Project details
PATCH
/projects/{id}
Update project
POST
/projects/{id}/requirements
Add requirement
GET
/projects/{id}/requirements
List requirement versions
POST
/projects/{id}/requirements/analyze
Start AI analysis
### D. Agent architecture and generation
Method
Endpoint
Purpose
POST
/projects/{id}/agent-specs/generate
Generate agent design
GET
/projects/{id}/agent-specs/latest
Get latest design
PATCH
/agent-specs/{id}
Edit agent design
POST
/agent-specs/{id}/approve
Architect approves design
POST
/agent-specs/{id}/generate-artifacts
Generate files
GET
/projects/{id}/artifacts
List generated files
GET
/artifacts/{id}
Artifact metadata
GET
/artifacts/{id}/download
Download artifact
### E. Validation and testing
Method
Endpoint
Purpose
POST
/projects/{id}/validate
Static validation
GET
/projects/{id}/validation-runs
Validation history
POST
/projects/{id}/test-cases/generate
Generate tests
GET
/projects/{id}/test-cases
List tests
POST
/projects/{id}/test-runs
Execute test suite
GET
/test-runs/{id}
Test results
### F. Deployment and approval
Method
Endpoint
Purpose
POST
/projects/{id}/deployments/preview
Prepare deployment preview
POST
/projects/{id}/deployments
Create deployment request
POST
/deployments/{id}/submit-approval
Request approval
POST
/deployments/{id}/approve
Approve deployment
POST
/deployments/{id}/reject
Reject deployment
POST
/deployments/{id}/execute
Execute approved deployment
GET
/deployments/{id}
Deployment status
GET
/deployments/{id}/logs
Deployment logs
## Example: Agent generation API
Request:
POST /api/v1/projects/PROJECT_UUID/agent-specs/generate
Authorization: Bearer TOKEN
Content-Type: application/json
{
  "requirement_id": "REQUIREMENT_UUID",
  "agent_type": "internal",
  "template_family": "sales_productivity",
  "target_api_version": "68.0"
}
Response:
{
  "job_id": "JOB_UUID",
  "status": "queued",
  "message": "Agent specification generation started"
}
The client polls the job status:
GET /api/v1/jobs/JOB_UUID
{
  "status": "completed",
  "result": {
    "agent_spec_id": "SPEC_UUID",
    "version": 1,
    "review_required": true
  }
}
All generation and deployment operations should be asynchronous, with idempotency keys, retry policies and durable job state.
# 7. Final project folder structure
Use a monorepo so the frontend, backend, templates and infrastructure can evolve together.
agentforge/
│
├── apps/
│   ├── web/
│   │   ├── app/
│   │   │   ├── dashboard/
│   │   │   ├── clients/
│   │   │   ├── projects/
│   │   │   ├── agent-designer/
│   │   │   ├── artifacts/
│   │   │   ├── testing/
│   │   │   ├── deployments/
│   │   │   └── settings/
│   │   ├── components/
│   │   ├── hooks/
│   │   ├── services/
│   │   └── package.json
│   │
│   └── api/
│       ├── app/
│       │   ├── main.py
│       │   ├── config.py
│       │   │
│       │   ├── api/
│       │   │   └── v1/
│       │   │       ├── auth.py
│       │   │       ├── organizations.py
│       │   │       ├── clients.py
│       │   │       ├── connections.py
│       │   │       ├── projects.py
│       │   │       ├── requirements.py
│       │   │       ├── agents.py
│       │   │       ├── artifacts.py
│       │   │       ├── testing.py
│       │   │       └── deployments.py
│       │   │
│       │   ├── models/
│       │   ├── schemas/
│       │   ├── repositories/
│       │   │
│       │   ├── services/
│       │   │   ├── requirement_service.py
│       │   │   ├── architecture_service.py
│       │   │   ├── generation_service.py
│       │   │   ├── validation_service.py
│       │   │   ├── testing_service.py
│       │   │   └── deployment_service.py
│       │   │
│       │   ├── integrations/
│       │   │   └── salesforce/
│       │   │       ├── oauth.py
│       │   │       ├── client.py
│       │   │       ├── metadata.py
│       │   │       ├── discovery.py
│       │   │       ├── cli.py
│       │   │       └── testing_api.py
│       │   │
│       │   ├── ai/
│       │   │   ├── providers/
│       │   │   ├── prompts/
│       │   │   ├── schemas/
│       │   │   ├── analyzers/
│       │   │   └── generators/
│       │   │
│       │   ├── templates/
│       │   │   ├── registry.py
│       │   │   ├── render.py
│       │   │   └── sales/
│       │   │
│       │   ├── security/
│       │   ├── workers/
│       │   └── tests/
│       │
│       ├── migrations/
│       └── pyproject.toml
│
├── template-library/
│   ├── sales-productivity/
│   ├── customer-service/
│   ├── lead-management/
│   └── shared-actions/
│
├── docs/
│   ├── architecture/
│   └── runbooks/
│
├── infra/
│   └── docker-compose.yml
│
├── .github/
│   └── workflows/
│
├── .env.example
└── README.md
# 8. Resolved decisions and gap fills
The decisions below close gaps and conflicts in Sections 1–7. Where they differ from earlier sections, they take precedence. Items marked (default) are defaults chosen so that the build is not blocked; change them here if the product owner decides otherwise.
## 8.1 Approvals belong to deployments
The table specification links approvals to deployment_id, but the SQL migration links them to project_id. Follow the table specification: each approval is for exactly one deployment, which matches the Deployment and approval endpoints in Section 6. Use the corrected approvals table in 8.2.
Architect approval of an agent spec is not an approvals row. Record it on the agent spec (status 'approved', plus approved_by and approved_at columns) and in audit_events.
## 8.2 Remaining tables (SQL)
Add these tables. Section 5 lists them, but the foundation migration does not create them. The jobs table supports the job-status endpoint used in Section 6.
CREATE TABLE templates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    template_key VARCHAR(100) NOT NULL,
    version VARCHAR(30) NOT NULL,
    api_version VARCHAR(20) NOT NULL,
    input_schema JSONB NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(template_key, version)
);
CREATE TABLE validation_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id),
    status VARCHAR(30) NOT NULL DEFAULT 'queued',
    results_json JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE test_cases (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id),
    test_name VARCHAR(200) NOT NULL,
    test_type VARCHAR(30) NOT NULL,  -- positive | negative | security | multi_turn
    test_definition JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE test_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id),
    status VARCHAR(30) NOT NULL DEFAULT 'queued',
    results_json JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE deployments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id),
    connection_id UUID NOT NULL REFERENCES sf_connections(id),
    status VARCHAR(30) NOT NULL DEFAULT 'draft',
    metadata JSONB NOT NULL DEFAULT '{}',
    logs_key TEXT,
    created_by UUID NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Replaces the approvals table in Section 5
CREATE TABLE approvals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    deployment_id UUID NOT NULL REFERENCES deployments(id),
    approver_id UUID NOT NULL REFERENCES users(id),
    status VARCHAR(20) NOT NULL,  -- approved | rejected
    comments TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id),
    job_type VARCHAR(50) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'queued',
    idempotency_key VARCHAR(100),
    result JSONB,
    error JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(organization_id, idempotency_key)
);
Naming notes: deployments use connection_id (the table specification’s target_org_id). Artifacts keep template_key and template_version as in the SQL (equivalent to the table specification’s template_id). Every tenant-owned table needs an index on each foreign key and an RLS policy tied to organization_id, directly or through its parent, as Section 5 requires.
## 8.3 Status values
Use exactly these status values. Store them as VARCHAR and validate them in the API schemas.
Entity
Allowed statuses
projects
draft, in_design, design_approved, generated, validated, tested, pending_approval, deployed, failed
requirements
draft, analyzed
agent_specs
draft, in_review, approved, superseded (approved specs are read-only)
artifacts
generated, valid, invalid, superseded
validation_runs, test_runs
queued, running, passed, failed, error
deployments
draft, pending_approval, approved, rejected, deploying, succeeded, failed
approvals
approved, rejected
jobs
queued, running, completed, failed
sf_connections
connected, expired, revoked, error
## 8.4 Deployment lifecycle
draft → pending_approval → approved → deploying → succeeded
                                             └── failed
pending_approval → rejected
Only a user with the deployment-approval permission can approve or reject. (default) The approver MUST NOT be the user who created the deployment.
POST /deployments/{id}/execute is allowed only when the status is approved and the target connection is a sandbox.
A failed or rejected deployment is never edited. The user creates a new deployment; the old record stays for audit.
## 8.5 Role permissions (default)
Section 6 names the roles but not what each may do. Use this matrix:
Action
Roles allowed
Manage organization and members
OWNER, ADMIN
Connect, test or disconnect Salesforce orgs
OWNER, ADMIN, ARCHITECT
Create projects and requirements
OWNER, ADMIN, ARCHITECT, DEVELOPER
Edit and approve agent specs
ARCHITECT
Generate artifacts, run validation and tests
ARCHITECT, DEVELOPER, QA
Request a deployment
ARCHITECT, DEVELOPER
Approve or reject a deployment
OWNER, ADMIN
View all data in the organization
All roles, including VIEWER
## 8.6 Missing endpoint
Add GET /api/v1/jobs/{id} (Get job status). The example in Section 6 uses it. It returns the job’s status and, once finished, its result or error.
## 8.7 API conventions (default)
Every endpoint except the OAuth callback requires a bearer token from the OIDC provider.
The active organization is sent in the X-Organization-Id header and checked against the caller’s memberships on every request.
Long-running endpoints return 202 Accepted with a job_id and accept an Idempotency-Key header.
List endpoints are paginated with limit and cursor query parameters.
FastAPI publishes the OpenAPI schema; generate the TypeScript API client for the frontend from it.
All errors use this shape:
{
  "error": {
    "code": "VALIDATION_FAILED",
    "message": "Human-readable explanation",
    "details": {}
  }
}
## 8.8 AI layer
Call the language model only through a provider interface in apps/api/app/ai/providers, so the model can be changed. The model choice is an open question (Section 10).
Each pipeline stage in Section 4 has its own prompt file in app/ai/prompts and its own JSON schema in app/ai/schemas.
Use the model’s structured-output or tool-calling mode. Validate the output against the stage schema; on failure, retry up to two times with the validation errors included, then fail the job.
Store each prompt, response, model name and schema version with its job, for audit and debugging.
Never send Salesforce tokens or credentials to the model.
## 8.9 Environment configuration
Local development runs PostgreSQL, Redis and MinIO (S3-compatible storage) through infra/docker-compose.yml. List every variable in .env.example:
DATABASE_URL=
REDIS_URL=
S3_ENDPOINT=
S3_BUCKET=
S3_ACCESS_KEY=
S3_SECRET_KEY=
OIDC_ISSUER=
OIDC_CLIENT_ID=
OIDC_AUDIENCE=
SALESFORCE_CLIENT_ID=
SALESFORCE_CLIENT_SECRET=
SALESFORCE_REDIRECT_URI=
KMS_KEY_ID=
LLM_PROVIDER=
LLM_MODEL=
LLM_API_KEY=
# 9. MVP build plan
Build in this order. Finish each phase, including its tests, before starting the next. Each phase ends with a working, demonstrable application.
## Phase 0 – Foundation
Create the monorepo (Section 7), docker-compose, CI pipeline, linting and test runners.
Implement OIDC login, organizations, users, memberships and roles (Section 8.5).
Create the foundation migration (Section 5) with RLS policies, plus the jobs table and a Celery worker.
Write the audit-event helper.
Done when: a user can log in, create an organization and invite a member, and automated tests prove that one organization cannot read another’s data.
## Phase 1 – Clients and Salesforce connection
Build screen 02 and the endpoints in Section 6 B.
Implement OAuth with PKCE, encrypted token storage, connection test and disconnect.
Implement org discovery (objects, fields, API version, Agentforce availability) as a background job.
Done when: a user can connect a sandbox, see its details and run discovery, and tokens are stored only in encrypted form.
## Phase 2 – Projects and requirement analysis
Build screen 03 and the endpoints in Section 6 C.
Implement the AI provider interface (Section 8.8) and Stage 1 – Requirement extraction (Section 4).
Done when: a user can create a project, enter or upload requirements and receive schema-valid structured output.
## Phase 3 – Agent design
Build screen 04 and the agent-spec endpoints in Section 6 D.
Implement Stage 2 – Architecture generation with the rule engine, the spec editor, versioning and architect approval.
Done when: an architect can edit and approve a versioned agent spec, and approved specs cannot be changed.
## Phase 4 – Templates and artifact generation
Build the template registry (Stage 3) and the sales-productivity templates listed in Section 4.
Implement Stage 4 – Artifact generation, object storage, checksums and download (screen 05).
Done when: an approved spec produces a complete, downloadable set of source files from versioned templates.
## Phase 5 – Validation and testing
Build screen 06 and the endpoints in Section 6 E.
Implement static validation, test-case generation and test runs against the sandbox.
Done when: validation and test results are stored, displayed, and failures show recommendations.
## Phase 6 – Approval and sandbox deployment
Build screen 07 and the endpoints in Section 6 F, following the lifecycle in Section 8.4.
Implement deployment preview, approval, execution through the Salesforce CLI or Metadata API, and logs.
Done when: an approved deployment reaches the sandbox, an unapproved one cannot be executed, and production orgs are refused.
## Phase 7 – Reports, dashboard and end-to-end acceptance
Build screens 01 and 08 (dashboard and documentation reports).
Run the full MVP acceptance scenario in Section 3 as an automated end-to-end test.
Done when: all 12 acceptance steps pass in one run.
# 10. Open questions for the product owner
These choices are not settled by this document. An AI builder MUST ask about them, or use the stated default and record the choice in Section 8.
AI model and provider. Default: keep it configurable through LLM_PROVIDER and LLM_MODEL.
Identity provider for OIDC (for example Auth0, Okta, Microsoft Entra ID or Keycloak). Default: Keycloak for local development.
Hosting and cloud provider, including the KMS used for token encryption.
Salesforce connected app or external client app setup: who registers it, and with which OAuth scopes.
Supported Salesforce API versions. Section 4 targets the v68 metadata model; confirm whether older versions must be supported in the MVP.
How agent tests run against the sandbox (which Salesforce testing API or CLI command).
The remaining contents of the docs/ folder; the original folder tree was cut off at docs/architecture.