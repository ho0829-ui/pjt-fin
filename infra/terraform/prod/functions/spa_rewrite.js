// CloudFront Function (viewer-request, cloudfront-js-2.0) — 기본 동작(S3)에만 붙인다.
// SPA 라우팅: 마지막 세그먼트에 점(.)이 없는 경로(/campus, /lab/os 등)는 /index.html 로 바꾼다.
// 배포 전체의 사용자 지정 오류 응답(403/404 → index.html)을 쓰지 않는 이유: 그 설정은
// /api·/ai·/rt 오리진의 403·404 JSON 오류까지 index.html(200)로 바꿔 버린다.
function handler(event) {
  var request = event.request;
  var uri = request.uri;
  var last = uri.substring(uri.lastIndexOf("/") + 1);
  if (last.indexOf(".") === -1) {
    request.uri = "/index.html";
  }
  return request;
}
