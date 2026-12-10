// Cloudflare Pages Function: [지금 업데이트] 버튼 → GitHub Actions workflow_dispatch
// (Vercel 용은 api/refresh.js — 동작은 동일)
//
// Pages 프로젝트 설정 → Variables and Secrets:
//   ADMIN_KEY          버튼 사용 시 입력할 관리자 키 (임의의 긴 문자열)
//   GH_DISPATCH_TOKEN  Fine-grained PAT — 이 저장소에 "Actions: Read and write" 권한
//   GH_REPO            예) darmacording/shipbuilding
//   GH_REF             워크플로를 실행할 브랜치 (기본 main)

function same(a, b) {
  a = String(a || "");
  b = String(b || "");
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  }
  return diff === 0;
}

const json = (status, body) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

export async function onRequestPost({ request, env }) {
  const { ADMIN_KEY, GH_DISPATCH_TOKEN, GH_REPO, GH_REF = "main" } = env;
  if (!ADMIN_KEY || !GH_DISPATCH_TOKEN || !GH_REPO) return json(500, { error: "server not configured" });
  if (!same(request.headers.get("x-admin-key"), ADMIN_KEY)) return json(401, { error: "unauthorized" });
  const r = await fetch(
    `https://api.github.com/repos/${GH_REPO}/actions/workflows/briefing.yml/dispatches`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${GH_DISPATCH_TOKEN}`,
        Accept: "application/vnd.github+json",
        "User-Agent": "daily-briefing-hub",
        "X-GitHub-Api-Version": "2022-11-28",
      },
      body: JSON.stringify({ ref: GH_REF, inputs: { force: "true", only: "" } }),
    }
  );
  if (r.status === 204) return json(202, { ok: true });
  return json(502, { error: `github ${r.status}`, detail: (await r.text()).slice(0, 300) });
}

export function onRequest() {
  return json(405, { error: "POST only" });
}
