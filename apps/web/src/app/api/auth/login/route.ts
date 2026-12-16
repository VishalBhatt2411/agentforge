import { handleOidcLogin } from "@/lib/auth/handlers";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

// UNVERIFIED against a live IdP.
export async function GET(req: Request): Promise<Response> {
  return handleOidcLogin(req, process.env);
}
