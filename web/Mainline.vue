<script setup lang="ts">
import { computed } from "vue";
import Leadership from "./Leadership.vue";
import { clock, color, useReplay } from "./replay";
const r = useReplay(),
  s = r.settings;
const opened = computed({
  get: () => r.leadName,
  set: (v: string) => (r.leadName = v),
});
const data = computed(() => {
  const d = r.frame?.mainline;
  return d?.kind === s.kind && d.source === s.source ? d : null;
});
</script>
<template>
  <section v-if="data">
    <div class="row wrap">
      <b
        >{{ clock(data.at) }} · 市场上涨
        {{ data.total ? data.breadth + "%" : "—" }}</b
      >
      <span>封板 {{ data.sealed }} / 触板 {{ data.touched }}</span>
      <small
        >有效 {{ data.total }} 只 · 昨收不可靠排除 {{ data.excluded }} 只</small
      >
    </div>
    <template v-if="opened">
      <Leadership
        v-if="data.linked?.name === opened"
        :key="opened"
        :data="data.linked"
      />
      <p v-else>正在对齐 {{ opened }} 的情绪与领封记录…</p>
    </template>
    <details>
      <summary>评分与跟随口径</summary>
      至少 3 只有效成分股且当日已触及涨停。上涨率占 30 分，当前封板数占 40 分（5
      只满分），封板率占 30 分（10%
      满分），各项线性计分。相对强度为上涨率减市场上涨率。跟随只统计首封之后首次触板的其他股票，同秒并列，回封不重复计数。涨停按成交估算，板块可重叠，先后顺序不代表因果。
    </details>
    <details>
      <summary>带动性与阶段如何判定</summary>
      点击阶段展开。以板块首次封板为起点，剔除全部同秒首封股，只统计起点已有成交、昨收可靠的其他成分股。按最新成交价计算等权区间涨幅，竞价首封从
      09:30 起计时，跳过午休。带动分为上涨占比×50分，加均涨幅得分（−1% 至 +1%
      线性映射至 0 至 50 分），不足 3
      只不评分。阶段按封板数变化标记，首次为启动，增加为发酵，达到至少 3
      只且追平或刷新峰值为高潮，减少为分歧，降至峰值一半及以下为退潮，回升但未达高潮时标记修复或发酵。仅描述日内联动。
    </details>
    <div class="scroll" v-if="data.rows.length">
      <table>
        <thead>
          <tr>
            <th>板块</th>
            <th>阶段 · 联动</th>
            <th>5分后带动</th>
            <th>评分</th>
            <th>上涨率</th>
            <th>相对强度<br />百分点</th>
            <th>封 / 触</th>
            <th>首封股</th>
            <th>首封时间</th>
            <th>跟随</th>
            <th>首次跟随</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="g in data.rows" :key="g.name"
            ><tr>
              <td>
                <button class="link" @click="s.sector = g.name">
                  {{ g.name }}
                </button>
              </td>
              <td>
                <button
                  :aria-expanded="opened === g.name"
                  @click="opened = opened === g.name ? '' : g.name"
                >
                  {{ g.phases[g.phases.length - 1]?.label }}
                  {{ opened === g.name ? "−" : "+" }}
                </button>
              </td>
              <td>
                {{
                  g.windows[2].score ??
                  (g.windows[2].status === "完成"
                    ? "样本少"
                    : g.windows[2].status)
                }}
              </td>
              <td>
                <b>{{ g.score.toFixed(1) }}</b><meter
                  min="0"
                  max="100"
                  :value="g.score"
                />
              </td>
              <td>{{ g.up }}%</td>
              <td :class="color(g.edge)">
                {{ g.edge > 0 ? "+" : "" }}{{ g.edge }}
              </td>
              <td>{{ g.sealed }} / {{ g.touched }}</td>
              <td>
                <button
                  class="link"
                  v-for="c in g.pioneers"
                  :key="c"
                  @click="r.select(c)"
                >
                  {{ r.names[c] || c }}
                </button>
              </td>
              <td>
                <button class="link" @click="r.seek(g.start)">
                  {{ clock(g.start) }}
                </button>
              </td>
              <td>{{ g.followers }}</td>
              <td>
                <button
                  class="link"
                  v-if="g.next_at != null"
                  @click="r.seek(g.next_at)"
                >
                  {{ clock(g.next_at) }}</button><span v-else>—</span>
              </td>
            </tr>
            <tr v-if="opened === g.name">
              <td colspan="11" class="detail">
                <div class="row wrap">
                  <b>{{ g.name }} · 封板变化</b>
                  <button
                    v-for="(p, i) in g.phases"
                    :key="i"
                    @click="r.seek(p.at)"
                  >
                    {{ clock(p.at) }} {{ p.label }} · {{ p.count }}只
                  </button>
                </div>
                <details open>
                  <summary>个股角色 · 点击名称看分时</summary>
                  <small
                    >龙头候选须首封且当前封板，5 分钟带动分至少
                    60，并在该窗口内出现跟随首封。连板核心为昨日及当前均封板的股票。其首次封板后触板且昨日未封、当前封板的为补涨候选。容量核心按最新价
                    × 累计成交量估算居首。标签仅描述当前板块内的表现。</small
                  >
                  <div class="row wrap" v-for="x in g.roles" :key="x.code">
                    <button class="link" @click="r.select(x.code)">
                      {{ r.names[x.code] || x.code }}
                    </button>
                    <b>{{ x.labels.join(" · ") }}</b>
                    <span>约 {{ x.amount }} 亿</span>
                    <button
                      class="link"
                      v-if="x.at != null"
                      @click="r.seek(x.at)"
                    >
                      {{ clock(x.at) }}
                    </button>
                  </div>
                </details>
                <div class="windows">
                  <article v-for="w in g.windows" :key="w.minutes">
                    <b>首封后 {{ w.minutes }} 分钟</b>
                    <template v-if="w.status === '完成'">
                      <button class="link" @click="r.seek(w.end)">
                        {{ clock(w.end) }}
                      </button>
                      <strong>带动分 {{ w.score ?? "样本不足" }}</strong>
                      <span v-if="w.mean != null" :class="color(w.mean)"
                        >均涨幅 {{ w.mean }}% · 上涨 {{ w.ratio }}%</span
                      >
                      <small>有效 {{ w.n }} 只</small> </template
                    ><span v-else>{{ w.status }}</span>
                  </article>
                </div>
              </td>
            </tr></template
          >
        </tbody>
      </table>
    </div>
    <p v-else>当前没有满足条件的板块。</p>
  </section>
  <p v-else>正在读取主线数据…</p>
</template>
<style scoped>
.detail {
  text-align: left;
  white-space: normal;
  background: rgba(100, 140, 180, 0.06);
}
.detail .row {
  max-width: 680px;
}
.detail button {
  margin: 0;
}
.windows {
  display: flex;
  gap: 10px;
  margin: 10px 0;
  flex-wrap: wrap;
}
article {
  display: grid;
  gap: 5px;
  padding: 10px;
  border: 1px solid #8293a644;
  border-radius: 8px;
  min-width: 185px;
}

section {
  margin-top: 12px;
}
details {
  margin: 8px 0;
  font-size: 12px;
  line-height: 1.7;
}
summary {
  cursor: pointer;
}
td,
th {
  white-space: nowrap;
}
meter {
  display: block;
  width: 44px;
  margin-left: auto;
}
td button {
  display: block;
  margin-left: auto;
}
</style>
