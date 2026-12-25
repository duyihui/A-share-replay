import { computed, reactive, ref, watch, watchEffect } from "vue";

export const labels = {
  stock_name: "股票", price: "现价", pct_change: "涨跌幅", speed: "涨速", volume: "成交量(手)",
};
export type Column = keyof typeof labels;
export const fields = Object.keys(labels) as Column[];
export const defaults = () => ({
  dark: false, compact: false, split: 34, showList: false,
  showOverview:false, showFlow:false, side:false, hideRanks:false, hideMarket:false, hideStats:false,
  hidden: [] as Column[],
  widths: { stock_name: 106, price: 70, pct_change: 80, speed: 72, volume: 105 },
});
type Layout = ReturnType<typeof defaults>;
type Group = {name: string; codes: string[]};
export const storageError = ref("");
function load<T>(key: string, fallback: T): T {
  try { return JSON.parse(localStorage.getItem(key) ?? "null") ?? fallback; }
  catch { return fallback; }
}
function persist(key: string, value: unknown) {
  try { localStorage.setItem(key, JSON.stringify(value)); }
  catch { storageError.value = "浏览器存储不可用，本次偏好更改可能无法保存。"; }
}
export const desk = reactive({...defaults(), ...load("replay.desk.v1", defaults())});
export const backup = ref<Layout | null>(load("replay.layout.v1", null));
export function saveLayout() {
  backup.value = JSON.parse(JSON.stringify(desk));
  persist("replay.layout.v1", backup.value);
}
export function restore(layout: Layout) {
  Object.assign(desk, defaults(), JSON.parse(JSON.stringify(layout)));
}
export const spaces = ["综合看盘","板块联动","异动盯盘","专注分时"] as const;
export const space = ref(Math.max(0, spaces.indexOf(load<typeof spaces[number]>("replay.space","综合看盘"))));
function preset(i:number):Layout {
  return {...defaults(), compact:i!==0, side:i===1 || i===2, split:i===1?48:i===2?40:34,
    hideRanks:i!==0, hideMarket:i===3, hideStats:i>=2};
}
export function setSpace(i:number, reset=false){
  if(!spaces[i]) return;
  if(!reset) persist("replay.space."+space.value,desk);
  const layout=reset?preset(i):load("replay.space."+i,preset(i));
  restore({...layout,dark:desk.dark,showList:desk.showList});
  space.value=i;
  persist("replay.space",spaces[i]);
}
export const visible = computed(() => fields.filter(k => !desk.hidden.includes(k)));
watch(desk, () => persist("replay.desk.v1", desk));
watchEffect(() => {
  document.documentElement.dataset.theme = desk.dark ? "dark" : "light";
  document.documentElement.classList.toggle("compact", desk.compact);
});

export const lists = reactive(load("replay.groups.v1", {
  index: 0, groups: [{name:"我的自选", codes:[]}] as Group[],
}));
export const currentGroup = computed(() => lists.groups[lists.index]);
export const watching = computed(() => desk.showList ? currentGroup.value.codes.slice() : []);
watch(lists, () => persist("replay.groups.v1", lists));
export function star(code: string) {
  const codes = currentGroup.value.codes;
  const index = codes.indexOf(code);
  if (index >= 0) codes.splice(index, 1);
  else {
    if (codes.length >= 200) {
      storageError.value = "每组最多 200 只，请切换分组或新建分组。";
      return;
    }
    codes.push(code);
    desk.showList = true;
  }
  storageError.value = "";
}

export function drag(e: PointerEvent, apply: (delta:number) => void) {
  if (e.button !== 0) return;
  const handle = e.currentTarget as HTMLElement;
  handle.setPointerCapture(e.pointerId);
  const move = (event: PointerEvent) => apply(event.clientX - e.clientX);
  handle.addEventListener("pointermove", move);
  handle.addEventListener("lostpointercapture", () => handle.removeEventListener("pointermove", move), {once:true});
}
