import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import { backendFetch, bearer } from "@/lib/server/backend";
import { SESSION_COOKIE, setSessionCookie } from "@/lib/server/session";

/**
 * Poll an OIDC sign-in. The account token never reaches the browser: on
 * completion the guest's data is merged and the cookie is swapped here.
 * The UI must show the "your guest data will move" explanation BEFORE
 * sign-in starts, as Chainlit does.
 */
export async function GET(req: NextRequest, { params }: { params: Promise<{ flowId: string }> }) {
  const { flowId } = await params;
  const guestToken = (await cookies()).get(SESSION_COOKIE)?.value;
  const statusRes = await backendFetch(
    `/auth/login/status/${encodeURIComponent(flowId)}`,
    { headers: bearer(guestToken) },
    req,
  );
  if (!statusRes.ok) return NextResponse.json({ status: "failed" }, { status: statusRes.status });
  const body = await statusRes.json();
  if (body.status !== "completed" || !body.session) {
    return NextResponse.json({ status: body.status });
  }

  const accountToken: string = body.session.access_token;
  const merge = await backendFetch(
    "/auth/login/complete",
    {
      method: "POST",
      headers: { ...bearer(accountToken), "content-type": "application/json" },
      body: JSON.stringify({ flow_id: flowId, merge_guest_data: true }),
    },
    req,
  );
  if (!merge.ok) return NextResponse.json({ status: "merge_failed" }, { status: 409 });
  const res = NextResponse.json({ status: "completed", user: body.session.user });
  setSessionCookie(res, accountToken, body.session.expires_in);
  return res;
}
