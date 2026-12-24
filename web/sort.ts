import { computed, shallowRef, watch, type WatchSource } from "vue";

// Hold the entire displayed frame so rank and price always refer to the same time.
export function useHoverHold<T>(source: () => T, reset: WatchSource[]) {
  const held = shallowRef<{ rows: T; at: number }>();
  const rows = computed(() => held.value?.rows ?? source());
  function hold(event: PointerEvent, playing: boolean, at: number) {
    if (playing && event.pointerType === "mouse") held.value = { rows: source(), at };
  }
  function release() { held.value = undefined; }
  watch(reset, release);
  return { held, rows, hold, release };
}

// The server sorts the full market before applying the requested row limit.
export function useRanking<K extends string>(order: { key: K; ascending: boolean }) {
  function reset(key: K, ascending = false) {
    order.key = key;
    order.ascending = ascending;
  }
  function toggle(column: K) {
    reset(column, order.key === column && !order.ascending);
  }
  function direction(column: K) {
    return order.key !== column ? "none" : order.ascending ? "ascending" : "descending";
  }
  return { toggle, reset, direction };
}
