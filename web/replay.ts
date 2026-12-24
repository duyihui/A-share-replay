import { computed, reactive, ref, shallowRef, watch } from "vue";
import { defineStore } from "pinia";

export const clock = (n: number) =>
  new Date(n * 1000).toISOString().slice(11, 19);
export const seconds = (s: string) =>
  s.split(":").reduce((a, v, i) => a + Number(v) * [3600, 60, 1][i], 0);
export const pct = (n: number) =>
  Number.isFinite(n) ? (n > 0 ? "+" : "") + n.toFixed(2) + "%" : "—";
export const color = (n: number) => (n > 0 ? "up" : n < 0 ? "down" : "");
export const fmt = (n: number) => n?.toLocaleString("zh-CN");
export const kinds = { industry: "行业", concept: "概念", region: "地区" };
export type Kind = keyof typeof kinds;
export interface Quote {
  stock_code: string;
  stock_name: string;
  price: number;
  pct_change: number;
  volume: number;
  speed: number;
  open_price: number;
  open_pct_change: number;
}
export interface Sector {
  sector: string;
  avg_pct_change: number;
  stock_count: number;
  total_volume: number;
}
interface Frame {
  second: number;
  mood?: {
    hit: number;
    sealed: number;
    broken: string[];
    depth: number;
    ladder: [string, number][];
  };
  momentum: { name: string; speed: number; count: number; rising: number }[];
  speed_percent: boolean;
  stats: Record<string, number>;
  leaders: Quote[];
  members: Quote[];
  events: string[][];
  sectors: Record<Kind, Sector[]>;
  rapid: Record<Kind, [string, string[]][]>;
}
export interface Tape {
  times: number[];
  prices: number[];
  sides: number[];
  volumes: number[];
  close: number;
}
export function tradeCount(times: number[], until: number) {
  let lo = 0,
    hi = times.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (times[mid] <= until) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}
interface Selection {
  code: string;
  stroke: string;
  tape?: Tape;
}
const palette = [
  "#236acf",
  "#d66a08",
  "#008578",
  "#9251bb",
  "#d73569",
  "#607b10",
  "#147eaf",
];
export async function api(path: string, init?: RequestInit) {
  const res = await fetch("/api/" + path, init);
  if (!res.ok) throw Error((await res.json()).detail || res.statusText);
  return res.json();
}
export const useReplay = defineStore("replay", () => {
  const dates = ref<{ days: string[]; merged: string[]; today: string }>({
    days: [],
    merged: [],
    today: "",
  });
  const day = ref(""),
    stocks = shallowRef<[string, string][]>([]),
    names = computed(() => Object.fromEntries(stocks.value));
  const comparing = ref(false),
    selected = shallowRef<Selection[]>([]);
  const code = ref(""),
    tape = computed(
      () => selected.value.find((item) => item.code === code.value)?.tape,
    ),
    frame = shallowRef<Frame>(),
    log = shallowRef<string[][]>([]);
  const error = ref(""),
    loading = ref(false),
    playing = ref(false),
    now = ref(34200),
    speed = ref(60);
  const start = ref("09:30:00"),
    end = ref("15:00:00"),
    minimum = ref(33900),
    full = ref(false),
    detail = ref(false);
  const section = ref("板块排行"),
    ticks = ref(false);
  const settings = reactive({
    mode: "gain",
    speed_percent: false,
    source: "iwencai",
    kind: "industry" as Kind,
    sector: "",
    count: 15,
    window: 5,
    rise: 3,
    fall: 3,
    amount: 100,
    limits: true,
    monitor: true,
    pause: "",
    extra_pause: [] as string[],
    rank_count: 20,
    axis: "auto",
    threshold: 3,
    enableRise: true,
    enableFall: true,
    enableAmount: false,
  });
  let target = 34200;
  const tapes = new Map<string, Tape>();
  let acknowledged: number | undefined;
  const stopped = ref("");
  let socket: WebSocket | undefined,
    pending = false,
    version = 0,
    sentVersion = 0,
    sentTime = 0,
    lastSend = -Infinity;
  let automatic = false;
  let dirty = true,
    anchor = 0,
    base = 0;
  function clearEvents() {
    stopped.value = "";
    log.value = [];
  }
  function invalidate() {
    version++;
    dirty = true;
  }
  function seek(t: number) {
    automatic = false;
    stopped.value = "";
    playing.value = false;
    full.value = false;
    target = Math.max(minimum.value, Math.min(t, seconds(end.value)));
    invalidate();
  }
  function play(from?: number) {
    if (playing.value && from === undefined) {
      seek(now.value);
      return;
    }
    if (from !== undefined) {
      full.value = false;
      ticks.value = false;
      seek(from);
    }
    full.value = false;
    if (target >= seconds(end.value)) seek(seconds(start.value));
    stopped.value = "";
    anchor = performance.now();
    base = target;
    playing.value = base < seconds(end.value);
    automatic = playing.value;
    acknowledged ??= base - 1;
  }
  watch(speed, () => {
    base = target;
    anchor = performance.now();
  });
  watch([start, end], () => {
    if (seconds(start.value) < seconds(end.value)) seek(seconds(start.value));
  });
  watch([settings, section], () => {
    invalidate();
  });
  function connect() {
    const ws = new WebSocket("ws://" + location.host + "/api/replay");
    socket = ws;
    ws.onopen = () => {
      dirty = true;
      pending = false;
      if (error.value.startsWith("连接")) error.value = "";
    };
    ws.onclose = () => {
      playing.value = automatic = false;
      target = frame.value ? now.value : target;
      pending = false;
      error.value = "连接中断，正在重连";
      setTimeout(connect, 1500);
    };
    ws.onmessage = (ev) => {
      pending = false;
      if (sentVersion !== version) return;
      const data = JSON.parse(ev.data);
      if (data.error) {
        error.value = "行情更新失败 " + data.error;
        playing.value = false;
        return;
      }
      if (error.value.startsWith("行情更新失败")) error.value = "";
      const confirmed = data.second ?? data.stop ?? sentTime;
      if (confirmed < now.value)
        log.value = log.value.filter((row) => seconds(row[0]) <= confirmed);
      now.value = confirmed;
      frame.value = data;
      acknowledged = confirmed;
      if (confirmed >= seconds(end.value)) playing.value = automatic = false;
      if (!playing.value) target = confirmed;
      if (data.stop != null) {
        playing.value = false;
        automatic = false;
        target = sentTime = data.stop;
        const row = data.events.find(
          (x: string[]) =>
            x[0] === clock(data.stop) &&
            [settings.pause, ...settings.extra_pause].includes(x[2]),
        );
        stopped.value = row
          ? clock(data.stop) + " · " + names.value[row[1]] + " " + row[2]
          : "";
      }
      if (data.events.length)
        log.value = data.events.reverse().concat(log.value);
    };
  }
  function update() {
    const time = performance.now();
    if (playing.value) {
      let next = base + Math.floor(((time - anchor) * speed.value) / 1000);
      if (base < 46800 && next >= 41400) next += 46800 - Math.max(base, 41400);
      target = Math.min(next, seconds(end.value));
    }
    if (!stocks.value.length || pending || socket?.readyState !== 1) return;
    if (
      !dirty &&
      (sentTime === target || (playing.value && time - lastSend < 160))
    )
      return;
    const s = settings;
    socket.send(
      JSON.stringify({
        ...s,
        day: day.value,
        second: target,
        after:
          acknowledged !== undefined && target < acknowledged
            ? target
            : acknowledged,
        extra_pause: automatic && s.pause ? s.extra_pause : [],
        pause: automatic ? s.pause : "",
        sentiment: section.value === "短线情绪",
        momentum: section.value === "板块涨速",
        rapid: section.value === "拉升板块",
        count: Math.min(50, Math.max(5, Math.round(s.count || 15))),
        window: Math.min(30, Math.max(1, Math.round(s.window || 5))),
        threshold: s.threshold || 3,
        rise: s.enableRise ? s.rise || 3 : null,
        fall: s.enableFall ? -(s.fall || 3) : null,
        amount: s.enableAmount ? s.amount || 0 : null,
      }),
    );
    pending = true;
    dirty = false;
    sentTime = target;
    lastSend = time;
    sentVersion = version;
  }
  let dayRequest = 0;
  async function chooseDay(value: string) {
    const request = ++dayRequest;
    playing.value = false;
    loading.value = true;
    error.value = "";
    tapes.clear();
    automatic = false;
    day.value = value;
    acknowledged = undefined;
    clearEvents();
    invalidate();
    stocks.value = [];
    frame.value = undefined;
    code.value = "";
    selected.value = [];
    comparing.value = false;
    resetGrid();
    settings.sector = "";
    full.value = false;
    try {
      const data = await api("day/" + value);
      if (request !== dayRequest) return;
      stocks.value = data.stocks;
      minimum.value = Math.min(seconds(data.start), 34200);
      seek(seconds(start.value));
    } catch (e) {
      if (request === dayRequest) error.value = String(e);
    } finally {
      if (request === dayRequest) loading.value = false;
    }
  }
  const grid = ref(false),
    cells = ref(4),
    pinned = ref<string[]>([]),
    follow = ref(false),
    wide = ref(false);
  function resetGrid() {
    grid.value = false;
    pinned.value = [];
    follow.value = false;
    wide.value = false;
  }
  const candidates = computed(() =>
    settings.sector
      ? [...(frame.value?.members ?? [])].sort(
          (a, b) => b.pct_change - a.pct_change,
        )
      : (frame.value?.leaders ?? []),
  );
  function fillGrid() {
    const codes = [
      ...new Set([
        ...pinned.value,
        ...candidates.value.map((x) => x.stock_code),
      ]),
    ].slice(0, cells.value);
    if (!codes.length) return;
    const entering = codes.filter(
      (c) => !selected.value.some((x) => x.code === c),
    );
    const slots = selected.value
      .slice(0, codes.length)
      .map((x) => (codes.includes(x.code) ? x.code : entering.shift()));
    slots.push(...entering);
    if (
      codes.length === selected.value.length &&
      !codes.some((c) => !selected.value.some((x) => x.code === c))
    )
      return;
    const current = code.value;
    const ticksOpen = ticks.value;
    selected.value = selected.value.filter((x) => codes.includes(x.code));
    for (const c of codes)
      if (!selected.value.some((x) => x.code === c)) void select(c, true);
    selected.value = [...selected.value].sort(
      (a, b) => slots.indexOf(a.code) - slots.indexOf(b.code),
    );
    code.value = codes.includes(current) ? current : codes[0];
    ticks.value = ticksOpen && current === code.value;
  }
  watch([candidates, follow, cells], () => {
    if (grid.value && follow.value && candidates.value.length) fillGrid();
  });
  function toggleGrid() {
    if (grid.value) {
      resetGrid();
      return;
    }
    comparing.value = true;
    grid.value = true;
    ticks.value = false;
    cells.value =
      [2, 4, 6, 9].find(
        (n) => n >= Math.max(cells.value, selected.value.length),
      ) ?? 9;
    if (!selected.value.length) fillGrid();
  }
  function toggleCompare() {
    resetGrid();
    comparing.value = !comparing.value;
    ticks.value = false;
    if (!comparing.value)
      selected.value = selected.value.filter(
        (item) => item.code === code.value,
      );
  }
  function remove(c: string) {
    follow.value = false;
    pinned.value = pinned.value.filter((x) => x !== c);
    selected.value = selected.value.filter((item) => item.code !== c);
    if (code.value === c) {
      code.value = selected.value[0]?.code ?? "";
      ticks.value = false;
    }
  }
  async function select(c: string, batch = false) {
    if (grid.value && !batch && !selected.value.some((x) => x.code === c)) {
      follow.value = false;
      if (selected.value.length >= cells.value) {
        const next = [2, 4, 6, 9].find((n) => n > selected.value.length);
        if (!next) {
          error.value = "同屏最多 9 股，请先移除一只";
          return;
        }
        cells.value = next;
      }
    }
    code.value = c;
    ticks.value = false;
    error.value = "";
    if (selected.value.some((item) => item.code === c)) return;
    const keep = comparing.value ? selected.value : [];
    const stroke =
      palette.find((color) => !keep.some((item) => item.stroke === color)) ??
      `hsl(${(Number(c) * 137.508) % 360} 65% 42%)`;
    const entry: Selection = { code: c, stroke };
    selected.value = [...keep, entry];
    try {
      const data = tapes.get(c) ?? (await api("day/" + day.value + "/" + c));
      if (selected.value.includes(entry)) {
        if (tapes.size >= 40) tapes.delete(tapes.keys().next().value!);
        tapes.set(c, data);
      }
      // Removed or re-added symbols and previous trading days have different entries.
      if (selected.value.includes(entry))
        selected.value = selected.value.map((item) =>
          item === entry ? { ...entry, tape: data } : item,
        );
    } catch (e) {
      if (selected.value.includes(entry)) {
        remove(c);
        error.value = c + " " + String(e);
      }
    }
  }
  async function refreshDates() {
    dates.value = await api("dates");
    if (!day.value && dates.value.days.length)
      await chooseDay(dates.value.days[0]);
  }
  const saved = ref<{ day: string; at: number }>();
  function init() {
    try {
      const prefs = JSON.parse(
        localStorage.getItem("replay.preferences") || "{}",
      );
      for (const key of [
        "axis",
        "rank_count",
        "window",
        "threshold",
        "speed_percent",
        "source",
      ] as const)
        if (key in prefs) Object.assign(settings, { [key]: prefs[key] });
      saved.value = JSON.parse(
        localStorage.getItem("replay.position") || "null",
      );
    } catch {}
    watch(settings, () => {
      try {
        localStorage.setItem("replay.preferences", JSON.stringify(settings));
      } catch {}
    });
    watch(frame, () => {
      if (frame.value)
        try {
          localStorage.setItem(
            "replay.position",
            JSON.stringify({ day: day.value, at: now.value }),
          );
        } catch {}
    });
    connect();
    setInterval(update, 80);
    refreshDates().catch((e) => (error.value = String(e)));
  }
  return {
    dates,
    saved,
    day,
    stocks,
    names,
    code,
    selected,
    comparing,
    grid,
    cells,
    pinned,
    follow,
    wide,
    candidates,
    toggleGrid,
    fillGrid,
    toggleCompare,
    remove,
    tape,
    frame,
    log,
    stopped,
    error,
    loading,
    playing,
    now,
    speed,
    start,
    end,
    minimum,
    full,
    detail,
    section,
    ticks,
    settings,
    seek,
    play,
    clearEvents,
    select,
    chooseDay,
    refreshDates,
    init,
  };
});
