import axios, {
  AxiosHeaders,
  type AxiosAdapter,
  type AxiosInstance,
  type AxiosResponse,
  type InternalAxiosRequestConfig,
} from "axios";

import { ApiError, normalizeApiError } from "./errors";

export const DEFAULT_REFRESH_TIMEOUT_MS = 10_000;

export interface AuthUser {
  id: number;
  email: string | null;
  nickname: string;
  role: string;
  email_verified: boolean;
  auth_provider: "local" | "google";
  created_at: string;
}

export interface AuthSession {
  access_token: string;
  token_type: "Bearer";
  expires_in: number;
  user: AuthUser;
}

export interface ApiEnvelope<T, M = Record<string, unknown>> {
  data: T;
  meta: M;
}

export interface UnwrappedResponse<T, M = Record<string, unknown>> {
  data: T;
  meta: M;
}

export interface ApiAuthBridge {
  getAccessToken: () => string | null;
  setSession: (session: AuthSession) => void;
  clear: () => void;
}

export interface ApiRequestConfig extends InternalAxiosRequestConfig {
  _skipAuthRefresh?: boolean;
  _retried?: boolean;
  _sentToken?: string | null;
}

export interface CreateApiClientOptions {
  baseURL?: string;
  adapter?: AxiosAdapter;
  auth?: ApiAuthBridge;
  refreshTimeoutMs?: number;
}

const REFRESH_PATH = "/auth/token/refresh";

function isRefreshRequestUrl(url?: string): boolean {
  if (!url) return false;
  return url === REFRESH_PATH || url.endsWith(REFRESH_PATH);
}

/**
 * 성공 응답 `{ data, meta }`를 꺼낸다. 204(본문 없음)는 `{ data: null, meta: {} }`.
 */
export function unwrap<T, M = Record<string, unknown>>(
  res: AxiosResponse<ApiEnvelope<T, M> | "" | null | undefined>,
): UnwrappedResponse<T, M> {
  if (res.status === 204 || res.data == null || res.data === "") {
    return {
      data: null as T,
      meta: {} as M,
    };
  }

  const body = res.data;
  if (typeof body === "object" && "data" in body) {
    return {
      data: body.data,
      meta: (body.meta ?? {}) as M,
    };
  }

  return {
    data: body as T,
    meta: {} as M,
  };
}

export interface ApiClientBundle {
  client: AxiosInstance;
  refreshSession: () => Promise<AuthSession>;
  bindAuth: (bridge: ApiAuthBridge) => void;
}

export function createApiClient(options: CreateApiClientOptions = {}): ApiClientBundle {
  let authBridge: ApiAuthBridge = options.auth ?? {
    getAccessToken: () => null,
    setSession: () => {},
    clear: () => {},
  };

  const refreshTimeoutMs = options.refreshTimeoutMs ?? DEFAULT_REFRESH_TIMEOUT_MS;
  let inFlightRefresh: Promise<AuthSession> | null = null;

  const client = axios.create({
    baseURL: options.baseURL ?? "/api/v1",
    withCredentials: true,
    headers: {
      "Content-Type": "application/json",
    },
    ...(options.adapter ? { adapter: options.adapter } : {}),
  });

  function refreshSession(): Promise<AuthSession> {
    if (inFlightRefresh) {
      return inFlightRefresh;
    }

    // 기다리는 사이 새로 로그인하면 토큰이 바뀐다. 그때 실패는 앞 세션의 것이므로 새 세션을 지우지 않는다.
    const tokenAtStart = authBridge.getAccessToken();
    const controller = new AbortController();
    let timedOut = false;
    let timerId: ReturnType<typeof setTimeout> | undefined;

    const timeoutPromise = new Promise<never>((_resolve, reject) => {
      if (refreshTimeoutMs > 0) {
        timerId = setTimeout(() => {
          timedOut = true;
          controller.abort();
          reject(
            new ApiError({
              status: 0,
              code: "NETWORK_ERROR",
              message: "세션 갱신 시간이 초과되었어요.",
            }),
          );
        }, refreshTimeoutMs);
      }
    });

    // 서버는 refresh 토큰을 요청마다 교체한다. 응답이 오기 전에 새로고침해 요청이 끊기면 새 쿠키를
    // 받지 못하고, 다음에 옛 토큰을 보내 재사용으로 판정돼 모든 세션이 끊긴다. keepalive fetch는
    // 페이지를 떠나도 끝까지 가므로 브라우저가 새 쿠키를 저장한다(XHR에는 이 옵션이 없다).
    const injectedAdapter = client.defaults.adapter;
    const postPromise = client.post<ApiEnvelope<AuthSession>>(REFRESH_PATH, undefined, {
      adapter: typeof injectedAdapter === "function" ? injectedAdapter : "fetch",
      fetchOptions: { keepalive: true },
      _skipAuthRefresh: true,
      timeout: refreshTimeoutMs,
      signal: controller.signal,
    } as Partial<ApiRequestConfig>);
    postPromise.catch(() => undefined);

    const request = Promise.race([postPromise, timeoutPromise])
      .then((res) => {
        const { data } = unwrap<AuthSession>(res);
        authBridge.setSession(data);
        return data;
      })
      .catch((err: unknown) => {
        const apiError = timedOut
          ? new ApiError({
              status: 0,
              code: "NETWORK_ERROR",
              message: "세션 갱신 시간이 초과되었어요.",
            })
          : normalizeApiError(err);

        if (apiError.code !== "CANCELED" && authBridge.getAccessToken() === tokenAtStart) {
          authBridge.clear();
        }
        throw apiError;
      })
      .finally(() => {
        if (timerId !== undefined) {
          clearTimeout(timerId);
        }
        inFlightRefresh = null;
      });

    inFlightRefresh = request;
    return request;
  }

  client.interceptors.request.use(async (config) => {
    const reqConfig = config as ApiRequestConfig;
    if (isRefreshRequestUrl(reqConfig.url)) {
      return reqConfig;
    }

    if (inFlightRefresh && !reqConfig._retried) {
      try {
        await inFlightRefresh;
      } catch {
        // 진행 중인 갱신이 실패하면 비로그인 상태로 원래 요청을 이어간다.
      }
    }

    const headers = AxiosHeaders.from(reqConfig.headers);
    if (!headers.has("Authorization")) {
      const token = authBridge.getAccessToken();
      if (token) {
        headers.set("Authorization", `Bearer ${token}`);
        reqConfig._sentToken = token;
      } else {
        reqConfig._sentToken = null;
      }
    }
    reqConfig.headers = headers;
    return reqConfig;
  });

  client.interceptors.response.use(
    (response) => response,
    async (error: unknown) => {
      const apiError = normalizeApiError(error);
      if (apiError.code === "CANCELED") {
        throw apiError;
      }

      const config = axios.isAxiosError(error)
        ? (error.config as ApiRequestConfig | undefined)
        : undefined;

      const shouldRefresh =
        apiError.status === 401 &&
        apiError.code === "AUTH_TOKEN_EXPIRED" &&
        Boolean(config) &&
        !config?._skipAuthRefresh &&
        !config?._retried &&
        !isRefreshRequestUrl(config?.url);

      if (!shouldRefresh || !config) {
        throw apiError;
      }

      config._retried = true;

      const currentToken = authBridge.getAccessToken();
      let nextAccessToken: string;

      if (currentToken && config._sentToken && currentToken !== config._sentToken) {
        nextAccessToken = currentToken;
      } else {
        let session: AuthSession;
        try {
          session = await refreshSession();
        } catch (refreshErr) {
          const normalizedRefresh = normalizeApiError(refreshErr);
          if (normalizedRefresh.code === "CANCELED") {
            throw normalizedRefresh;
          }
          // 세션은 refreshSession이 이미 정리했다.
          throw apiError;
        }
        nextAccessToken = session.access_token;
      }

      const headers = AxiosHeaders.from(config.headers);
      headers.set("Authorization", `Bearer ${nextAccessToken}`);
      config.headers = headers;
      config._sentToken = nextAccessToken;
      return client.request(config);
    },
  );

  return {
    client,
    refreshSession,
    bindAuth(bridge: ApiAuthBridge) {
      authBridge = bridge;
    },
  };
}

const defaultBundle = createApiClient();

export const apiClient = defaultBundle.client;
export const refreshAuthSession = defaultBundle.refreshSession;
export const bindApiAuth = defaultBundle.bindAuth;
