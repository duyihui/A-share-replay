<script setup lang="ts">
import { computed, ref } from "vue";
import { useReplay, clock, color, pct, type Leadership } from "./replay";
const props = defineProps<{ data: Leadership }>();
const r = useReplay(),
  filter = ref("全部");
const events = computed(() =>
  props.data.events.filter(
    (x) => filter.value === "全部" || filter.value === x.kind,
  ),
);
const names = (codes: string[]) =>
  codes.map((c) => r.names[c] || c).join("、") || "空缺";
</script>
<template>
  <section class="linked">
    <div class="row wrap">
      <b>{{ data.name }} · 领封与情绪</b>
      <button class="right" @click="r.leadName = ''">取消跟踪</button>
    </div>
    <details>
      <summary>角色与情绪判定</summary>
      当前领封为仍封板且本轮连续封板最早的股票，同秒并列。弱转强指首笔较昨收低至少
      2%
      且当前封板。隔日反包要求前日封板、昨日未封、当前封板。昨日封板而当前未封的股票，收盘前列为晋级待定，仅收盘时记断板。
      每 5 分钟按可靠昨收统计全市场上涨率，样本至少 100 只。进入 20%
      及以下为冰点，进入 80% 及以上为高潮；前值低于 50% 且增加至少 10
      个百分点为修复，前值不低于 50% 且减少至少 10
      个百分点为分歧。相对强度按同一时刻板块上涨率减市场上涨率计算，板块少于 3
      只不展示。
    </details>
    <small v-if="!data.prior || !data.older">{{
      !data.prior
        ? "昨日有效日线不足，无法确认晋级与断板。"
        : "前日有效日线不足，无法确认隔日反包。"
    }}</small>
    <div class="chips">
      <button v-for="x in data.roles" :key="x.code" @click="r.select(x.code)">
        {{ r.names[x.code] || x.code }}
        <span :class="color(x.pct)">{{ pct(x.pct) }}</span> ·
        {{ x.labels.join(" / ") }}
      </button>
    </div>
    <div class="row wrap">
      <button
        v-for="v in ['全部', '领封', '情绪']"
        :key="v"
        :class="{ chosen: filter === v }"
        @click="filter = v"
      >
        {{ v }}
        {{ data.events.filter((x) => v === "全部" || v === x.kind).length }}
      </button>
      <small>点击时间回看 · 最新在前</small>
    </div>
    <div class="history">
      <div v-for="(x, i) in events" :key="i" class="event">
        <button class="link" @click="r.seek(x.at)">{{ clock(x.at) }}</button>
        <b>{{ x.label }}</b>
        <span v-if="x.kind === '情绪'"
          >市场涨 {{ x.share }}% · 板块涨
          {{ x.sector == null ? "—" : x.sector + "%" }}（{{ x.size }} 只）
          <strong v-if="x.edge != null" :class="color(x.edge)"
            >{{ x.edge > 0 ? "+" : "" }}{{ x.edge }} 个百分点</strong
          ></span
        >
        <span v-else
          >{{ names(x.before) }} → {{ names(x.after) }} · 封板
          {{ x.count }} 只</span
        >
      </div>
      <small v-if="!events.length">当前回放时点尚无此类事件。</small>
    </div>
  </section>
</template>
<style scoped>
.linked {
  margin: 12px 0;
  padding: 12px;
  border: 1px solid #8094b451;
  border-radius: 9px;
  background: #8294ae0a;
}
details,
small {
  font-size: 12px;
  line-height: 1.7;
}
details {
  margin: 8px 0;
}
summary {
  cursor: pointer;
}
.chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  max-height: 112px;
  overflow: auto;
  margin: 10px 0;
}
.history {
  max-height: 210px;
  overflow: auto;
  margin-top: 8px;
}
.event {
  display: grid;
  grid-template-columns: 76px 76px 1fr;
  gap: 6px;
  padding: 6px 0;
  align-items: center;
  border-top: 1px solid #8294ae33;
  font-size: 12px;
  line-height: 1.6;
}
</style>
