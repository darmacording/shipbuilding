// Vercel Serverless Function: [지금 업데이트] 버튼 → GitHub Actions workflow_dispatch
//
// Vercel 프로젝트 환경변수:
//   ADMIN_KEY        버튼 사용 시 입력할 관리자 키 (임의의 긴 문자열)
//   GH_DISPATCH_TOKEN  Fine-grained PAT — 이 저장소에 "Actions: Read and write" 권한
//   GH_REPO          예) darmacording/shipbuilding
//   GH_REF           워크플로를 실행할 브랜치 (기본 main)
const crypto = require("crypto");

function same(a, b) {
  const x = Buffer.from(String(a || ""));
  const y = Buffer.from(String(b || ""));
  return x.length === y.length && crypto.timingSafeEqual(x, y);
}

module.exports = async (req, res) => {
  if (req.method !== "POST") {
    res.setHeader("Allow", "POST");
    return res.status(405).json({ error: "POST only" });
  }
  const { ADMIN_KEY, GH_DISPATCH_TOKEN, GH_REPO, GH_REF = "main" } = process.env;
  if (!ADMIN_KEY || !GH_DISPATCH_TOKEN || !GH_REPO) {
    return res.status(500).json({ error: "server not configured" });
  }
  if (!same(req.headers["x-admin-key"], ADMIN_KEY)) {
    return res.status(401).json({ error: "unauthorized" });
  }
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
  if (r.status === 204) return res.status(202).json({ ok: true });
  return res.status(502).json({ error: `github ${r.status}`, detail: (await r.text()).slice(0, 300) });
};
