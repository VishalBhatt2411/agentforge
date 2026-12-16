import { handleLogout } from "@/lib/auth/handlers";

export const dynamic = "force-dynamic";

export async function POST(req: Request): Promise<Response> {
  return handleLogout(req, process.env);
}
