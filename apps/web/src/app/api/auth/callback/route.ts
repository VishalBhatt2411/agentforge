import { handleOidcCallback } from "@/lib/auth/handlers";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

// UNVERIFIED against a live IdP.
export async function GET(req: Request): Promise<Response> {
  return handleOidcCallback(req, process.env);
}
