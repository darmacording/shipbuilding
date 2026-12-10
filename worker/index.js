// Cloudflare Workers 진입점: public/ 정적 파일은 Workers Static Assets 가 먼저 응답하고,
// 일치하는 파일이 없는 요청(예: /api/refresh)만 이 Worker 로 들어온다.
import { onRequest, onRequestPost } from "../functions/api/refresh.js";

export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/refresh") {
      return request.method === "POST" ? onRequestPost({ request, env }) : onRequest();
    }
    return env.ASSETS.fetch(request);
  },
};
