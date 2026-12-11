// CloudFront Function (viewer-request, cloudfront-js-2.0)
// /ai/v1/internal/* 는 인터넷에서 403 (docs/spec/02-architecture.md D30 2겹째).
// /ai/v1/internal/* 와 /ai/* 두 동작에 붙인다: 퍼센트 인코딩(%2F)·중복 슬래시·점 세그먼트로
// 경로 패턴을 피해 /ai/* 로 들어온 요청도 앱(Starlette)이 보는 모양으로 풀어서 검사한다.
var PREFIX = "/ai/v1/internal";

function normalize(uri) {
  var decoded = uri;
  try {
    decoded = decodeURIComponent(uri);
  } catch (e) {
    decoded = uri;
  }
  var out = [];
  var parts = decoded.split("/");
  for (var i = 0; i < parts.length; i++) {
    var part = parts[i];
    if (part === "" || part === ".") {
      continue;
    }
    if (part === "..") {
      out.pop();
      continue;
    }
    out.push(part);
  }
  return "/" + out.join("/");
}

function handler(event) {
  var request = event.request;
  var path = normalize(request.uri);
  if (path === PREFIX || path.indexOf(PREFIX + "/") === 0) {
    return {
      statusCode: 403,
      statusDescription: "Forbidden",
      headers: {
        "content-type": { value: "application/json; charset=utf-8" },
        "cache-control": { value: "no-store" }
      },
      body: {
        encoding: "text",
        data: JSON.stringify({
          error: {
            code: "FORBIDDEN",
            message: "접근할 수 없는 경로예요.",
            details: {},
            trace_id: event.context.requestId || ""
          }
        })
      }
    };
  }
  return request;
}
