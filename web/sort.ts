import { computed, ref, shallowRef } from "vue";

// Sort a copy so the same snapshot can also drive the heatmap and detail views.
export function useRanking<T>(source: () => T[], initial: keyof T) {
  const key: { value: keyof T } = shallowRef(initial);
  const ascending = ref(false);
  function reset(column: keyof T, asc = false) {
    key.value = column;
    ascending.value = asc;
  }
  function toggle(column: keyof T) {
    reset(column, key.value === column ? !ascending.value : false);
  }
  const sorted = computed(() =>
    [...source()].sort((a, b) => {
      const x = a[key.value],
        y = b[key.value];
      if (x == null || y == null) return Number(x == null) - Number(y == null);
      const diff =
        typeof x === "string"
          ? x.localeCompare(String(y), "zh-CN")
          : Number(x) - Number(y);
      return ascending.value ? diff : -diff;
    }),
  );
  function direction(column: keyof T) {
    return key.value !== column
      ? "none"
      : ascending.value
        ? "ascending"
        : "descending";
  }
  return { sorted, toggle, reset, direction };
}
