/** 시뮬레이터 종류(type_key)를 대표하는 실험의 주소. 그림을 고를 때 쓴다. */
const TYPE_EXPERIMENT: Record<string, string> = {
  cpu_scheduler: "cpu-scheduling",
  url_journey: "url-journey",
  db_index: "db-index",
  hash_table: "hash-table",
};

export function experimentSlugForType(typeKey: string): string {
  return TYPE_EXPERIMENT[typeKey] ?? typeKey;
}
