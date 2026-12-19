import axios, {
  AxiosHeaders,
  type AxiosAdapter,
  type AxiosInstance,
  type AxiosResponse,
  type InternalAxiosRequestConfig,
} from "axios";

import { normalizeApiError } from "./errors";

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
}

export interface CreateApiClientOptions {
  baseURL?: string;
  adapter?: AxiosAdapter;
  auth?: ApiAuthBridge;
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

    const request = client
      .post<ApiEnvelope<AuthSession>>(REFRESH_PATH, undefined, {
        _skipAuthRefresh: true,
      } as Partial<ApiRequestConfig>)
      .then((res) => {
        const { data } = unwrap<AuthSession>(res);
        authBridge.setSession(data);
        return data;
      })
      .catch((err: unknown) => {
        authBridge.clear();
        throw normalizeApiError(err);
      })
      .finally(() => {
        inFlightRefresh = null;
      });

    inFlightRefresh = request;
    return request;
  }

  client.interceptors.request.use((config) => {
    const reqConfig = config as ApiRequestConfig;
    if (reqConfig._skipAuthRefresh || isRefreshRequestUrl(reqConfig.url)) {
      return reqConfig;
    }

    const headers = AxiosHeaders.from(reqConfig.headers);
    if (!headers.has("Authorization")) {
      const token = authBridge.getAccessToken();
      if (token) {
        headers.set("Authorization", `Bearer ${token}`);
      }
    }
    reqConfig.headers = headers;
    return reqConfig;
  });

  client.interceptors.response.use(
    (response) => response,
    async (error: unknown) => {
      const apiError = normalizeApiError(error);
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

      try {
        const session = await refreshSession();
        const headers = AxiosHeaders.from(config.headers);
        headers.set("Authorization", `Bearer ${session.access_token}`);
        config.headers = headers;
        return await client.request(config);
      } catch {
        authBridge.clear();
        throw apiError;
      }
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
