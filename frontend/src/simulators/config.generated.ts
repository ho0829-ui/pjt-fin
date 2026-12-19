/* 자동 생성 — 직접 수정 금지, `pnpm gen:config-types`로 갱신하세요. */

/**
 * CPU 스케줄링 시뮬레이터 설정 (docs/spec/11-experiment-types.md#cpu_scheduler)
 */
export interface CpuSchedulerConfig {
  /**
   * 스케줄링 알고리즘 (SJF = 비선점, SRTF = 선점형 SJF)
   */
  algorithm: "FCFS" | "SJF" | "SRTF" | "RR";
  /**
   * 타임 퀀텀 (RR에서만 사용)
   */
  quantum: number;
  /**
   * 문맥 교환 1회에 드는 tick
   */
  context_switch: number;
  /**
   * 실행할 프로세스 목록
   *
   * @minItems 1
   * @maxItems 8
   */
  processes: {
    /**
     * 프로세스 식별자 (예: P1)
     */
    id: string;
    /**
     * 도착 시각 (tick)
     */
    arrival: number;
    /**
     * CPU 실행 시간 (tick)
     */
    burst: number;
  }[];
}

/**
 * URL을 치면 일어나는 일 시뮬레이터 설정 (docs/spec/11-experiment-types.md#url_journey)
 */
export interface UrlJourneyConfig {
  /**
   * 표시용 요청 URL
   */
  url: string;
  /**
   * true면 DNS 단계 생략
   */
  dns_cached: boolean;
  /**
   * false면 TLS 단계 생략
   */
  https: boolean;
  /**
   * TLS 핸드셰이크 버전 (1.2: 2 RTT, 1.3: 1 RTT)
   */
  tls_version: "1.2" | "1.3";
  /**
   * 왕복 지연 시간 (ms)
   */
  rtt_ms: number;
  /**
   * 패킷 손실 확률 (0~0.5)
   */
  packet_loss: number;
  /**
   * 두 번째 요청에서 연결 재사용 여부
   */
  keep_alive: boolean;
  /**
   * 패킷 손실 재현용 난수 시드
   */
  seed: number;
}

/**
 * 데이터베이스 인덱스 시뮬레이터 설정 (docs/spec/11-experiment-types.md#db_index)
 */
export interface DbIndexConfig {
  /**
   * 테이블 행 수
   */
  rows: number;
  /**
   * 인덱스 유형
   */
  index: "none" | "btree";
  /**
   * 조회 유형 (point = WHERE id = ?, range = BETWEEN)
   */
  query: "point" | "range";
  /**
   * range 조회 시 결과 행 비율
   */
  selectivity: number;
  /**
   * B+트리 노드당 자식 수
   */
  fanout: number;
  /**
   * 페이지당 행 수
   */
  rows_per_page: number;
}

/**
 * 해시 테이블 시뮬레이터 설정 (docs/spec/11-experiment-types.md#hash_table)
 */
export interface HashTableConfig {
  /**
   * 사물함(버킷) 수
   */
  capacity: number;
  /**
   * 해시 함수 (bad = 항상 같은 칸으로 매핑해 충돌 체험)
   */
  hash: "mod" | "multiplicative" | "bad";
  /**
   * 충돌 해결 방식
   */
  collision: "chaining" | "linear_probing";
  /**
   * 임계 적재율 (초과 시 버킷 수 2배 리해시)
   */
  max_load_factor: number;
  /**
   * 초기 삽입할 키 목록 (정수 또는 문자열)
   *
   * @minItems 0
   * @maxItems 64
   */
  keys: (number | string)[];
}

/**
 * 관제실 캐시 끄기 체험 설정 (docs/spec/11-experiment-types.md#cache_toggle)
 */
export interface CacheToggleConfig {
  /**
   * 시연할 대상 API
   */
  target: "campus_map" | "experiment";
  /**
   * 캐시 활성화 여부
   */
  cache_enabled: boolean;
  /**
   * 시연 지속 시간 (초)
   */
  duration_sec: number;
}

/**
 * 일반 실험(단계 카드) 설정 (docs/spec/11-experiment-types.md#panel)
 */
export interface PanelConfig {
  /**
   * 설명 단계 카드 목록
   *
   * @minItems 1
   * @maxItems 8
   */
  steps: {
    /**
     * 단계 카드 제목
     */
    title: string;
    /**
     * 단계 카드 본문 (Markdown)
     */
    body: string;
    /**
     * 선택적 이미지 경로
     */
    image?: string;
    /**
     * 선택적 이미지 설명
     */
    caption?: string;
  }[];
}
