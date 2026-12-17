# Web dependencies (apps/web)

All versions are pinned exactly (`--save-exact`) and locked in `package-lock.json`. One-line justification each.

## Runtime
| Package | Why |
|---|---|
| `next` | App Router framework: server route handlers for the BFF proxy/auth, middleware, SSR shell. |
| `react`, `react-dom` | UI runtime required by Next.js 15. |
| `@tanstack/react-query` | Server-state cache, polling, retries and invalidation for every API call (no hand-rolled fetch state). |
| `openapi-fetch` | Tiny typed fetch client driven by the generated `schema.d.ts`; avoids unchecked casts of API data. |
| `zod` | Runtime validation of forms, the dev-login body, OIDC discovery/flow cookies and the client-side spec model. |
| `jose` | Server-only HS256 signing of the local dev token (never bundled for the browser). |
| `clsx` | Conditional class names without string-concatenation bugs. |
| `lucide-react` | Accessible SVG icon set (icons are `aria-hidden`; meaning is always in text). |
| `@radix-ui/react-dialog` | Accessible modal: focus trap, Esc, scroll lock, labelled title/description (approval dialogs). |
| `@radix-ui/react-dropdown-menu` | Accessible menus (user menu, org switcher, theme) with full keyboard support. |
| `@radix-ui/react-tabs` | Accessible tabs (project workspace, settings). |
| `@radix-ui/react-tooltip` | Accessible tooltips for truncated values and icon buttons. |

## Development / build / test
| Package | Why |
|---|---|
| `typescript` (5.9) | Strict type checking. Pinned to 5.9 because `typescript-eslint` 8 supports `<6.1`. |
| `@types/node`, `@types/react`, `@types/react-dom` | Type definitions. |
| `openapi-typescript` | Generates `src/lib/api/schema.d.ts` from `openapi.json` (`npm run gen:api`). |
| `tailwindcss`, `@tailwindcss/postcss`, `postcss` | Utility CSS (v4) with design tokens as CSS variables. |
| `eslint`, `eslint-config-next`, `@eslint/eslintrc`, `typescript-eslint` | Lint (no warnings allowed); bans `any` and `dangerouslySetInnerHTML`. |
| `eslint-plugin-jsx-a11y` | Full recommended accessibility lint rules (was already a transitive dependency of `eslint-config-next`; pinned because `eslint.config.mjs` imports it). |
| `axe-core` | Automated WCAG checks in component tests (`src/test/a11y.ts`); also loaded manually for browser audits. Already in the tree via jsx-a11y; pinned. |
| `vitest`, `@vitejs/plugin-react`, `jsdom` | Unit/component test runner and DOM. |
| `@testing-library/react`, `@testing-library/jest-dom`, `@testing-library/user-event` | Accessible-query component tests that interact like a user. |

## Known advisory
`npm audit` reports 2 moderate findings from the PostCSS copy bundled inside `next@15`. The fix requires `next@16` (a breaking upgrade); PostCSS only runs at build time on our own CSS. Tracked as a follow-up.
