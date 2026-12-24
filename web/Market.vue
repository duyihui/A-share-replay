<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useReplay, pct, color, fmt, kinds, seconds } from "./replay";
import type { Sector } from "./replay";
import { useRanking } from "./sort";
const r = useReplay(),
  s = r.settings;
const page = ref(0);
const lead = ref(0);
const kind = ref(""),
  search = ref(""),
  only = ref(false);
const records = computed(() =>
  r.log.filter(
    (x) =>
      (!kind.value || x[2] === kind.value) &&
      (!only.value || r.selected.some((v) => v.code === x[1])) &&
      (x[1] + r.names[x[1]]).includes(search.value.trim()),
  ),
);
watch([kind, search, only], () => (page.value = 0));
watch(
  () => records.value.length,
  (n) => {
    page.value = Math.min(page.value, Math.max(0, Math.ceil(n / 100) - 1));
  },
);
const mood = computed(() => r.frame?.mood);
const alerts = computed(() =>
  r.frame?.momentum
    ?.filter((x) => x.rising >= 3)
    .sort((a, b) => b.rising - a.rising)
    .slice(0, 5),
);
const sort = ref("涨幅降序");
const members = computed(() =>
  [...(r.frame?.members || [])].sort((a, b) =>
    sort.value === "成交量"
      ? b.volume - a.volume
      : sort.value === "涨幅降序"
        ? b.pct_change - a.pct_change
        : a.pct_change - b.pct_change,
  ),
);
const groups = computed(() => r.frame?.sectors[s.kind] || []);
const columns = {
  sector: "板块",
  avg_pct_change: "平均涨跌幅",
  stock_count: "成分股",
  total_volume: "总成交量（手）",
} as const;
const { sorted, toggle, direction } = useRanking<Sector>(
  () => groups.value.slice(0, s.count),
  "avg_pct_change",
);
const summary = computed(() => {
  const m = members.value,
    n = m.length;
  return [
    pct(m.reduce((a, b) => a + b.pct_change, 0) / n),
    m.filter((x) => x.pct_change > 0).length,
    m.filter((x) => x.pct_change < 0).length,
    fmt(m.reduce((a, b) => a + b.volume, 0)),
  ];
});
</script>
<template>
  <section class="panel market">
    <nav>
      <button
        v-for="v in [
          '板块排行',
          '板块涨速',
          '短线情绪',
          '板块热度',
          '热力图',
          '拉升板块',
          '异动监控',
        ]"
        :class="{ chosen: r.section === v }"
        @click="
          r.section = v;
          s.sector = '';
        "
      >
        {{ v }}
      </button>
    </nav>
    <template v-if="r.section === '短线情绪'">
      <template v-if="mood">
        <div class="row wrap">
          <b>触板 {{ mood.hit }}</b
          ><b class="up">封板 {{ mood.sealed }}</b>
          <b class="down">炸板未封 {{ mood.broken.length }}</b>
          <b
            >封板率
            {{
              mood.hit
                ? pct((100 * mood.sealed) / mood.hit).replace("+", "")
                : "—"
            }}</b
          >
        </div>
        <h3>连板天梯</h3>
        <small
          >按独立日线及本地分时估算，缺昨收时参考前收，已回溯
          {{ mood.depth }}
          日。缺日即停，板数为下限，特殊交易规则可能影响判断。</small
        >
        <div class="scroll">
          <div
            class="row wrap rapid"
            v-for="n in [...new Set(mood.ladder.map((x) => x[1]))]"
          >
            <b class="up">{{ n }} 板</b>
            <button
              class="link"
              v-for="[c] in mood.ladder.filter((x) => x[1] === n)"
              @click="r.select(c)"
            >
              {{ r.names[c] }}
            </button>
          </div>
          <p v-if="!mood.hit">当前暂无触板股票</p>
          <div class="row wrap rapid" v-if="mood.broken.length">
            <b>炸板未封</b
            ><button class="link" v-for="c in mood.broken" @click="r.select(c)">
              {{ r.names[c] }}
            </button>
          </div>
        </div>
      </template>
      <p v-else>正在核对历史收盘行情…</p>
    </template>
    <template v-else-if="r.section === '异动监控'">
      <div class="row wrap">
        <label
          ><input type="checkbox" v-model="s.enableRise" />拉升 ≥
          <input
            type="number"
            min="1"
            max="10"
            step=".5"
            v-model.number="s.rise"
          />
          %</label
        >
        <label
          ><input type="checkbox" v-model="s.enableFall" />下跌 ≥
          <input
            type="number"
            min="1"
            max="10"
            step=".5"
            v-model.number="s.fall"
          />
          %</label
        >
        <label><input type="checkbox" v-model="s.limits" />封板 / 炸板</label>
        <label
          ><input type="checkbox" v-model="s.enableAmount" />成交额 ≥
          <input type="number" min="0" step="50" v-model.number="s.amount" />
          万元</label
        >
        <button @click="s.monitor = !s.monitor">
          {{ s.monitor ? "暂停监控" : "恢复监控" }}
        </button>
        <button
          @click="
            r.clearEvents();
            page = 0;
          "
        >
          清空记录
        </button>
        <label
          ><select v-model="kind" aria-label="异动类型">
            <option value="">全部异动</option>
            <option
              v-for="v in [
                '封涨停',
                '炸涨停',
                '封跌停',
                '开跌停',
                '快速拉升',
                '快速下挫',
              ]"
            >
              {{ v }}
            </option>
          </select>
          <input v-model="search" type="search" placeholder="代码或名称" />
          <input type="checkbox" v-model="only" />仅已选股票</label
        ><label
          >点击时间跳转<select v-model="lead">
            <option v-for="v in [0, 30, 60, 300]" :value="v">
              {{ v ? "提前 " + v + " 秒" : "到事件时刻" }}
            </option>
          </select></label
        >
        <button :disabled="page === 0" @click="page--">上一页</button>
        <small
          >{{ page + 1 }} /
          {{ Math.max(1, Math.ceil(records.length / 100)) }}</small
        >
        <button :disabled="(page + 1) * 100 >= records.length" @click="page++">
          下一页
        </button>
      </div>
      <div class="scroll">
        <table>
          <thead>
            <tr>
              <th>时间</th>
              <th>股票</th>
              <th>异动</th>
              <th>详情</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in records.slice(page * 100, page * 100 + 100)">
              <td>
                <button
                  class="link"
                  @click="
                    r.seek(seconds(row[0]) - lead);
                    page = 0;
                  "
                >
                  {{ row[0] }}
                </button>
              </td>
              <td>
                <button class="link" @click="r.select(row[1])">
                  {{ r.names[row[1]] }} {{ row[1] }}
                </button>
              </td>
              <td :class="/涨|拉升/.test(row[2]) ? 'up' : 'down'">
                {{ row[2] }}
              </td>
              <td>{{ row[3] }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="!records.length">当前没有异动记录</p>
    </template>
    <template v-else-if="s.sector">
      <div class="row wrap">
        <button @click="s.sector = ''">← 返回</button>
        <h2>{{ s.sector }}</h2>
        <span>均涨幅 {{ summary[0] }}</span
        ><span class="up">上涨 {{ summary[1] }}</span
        ><span class="down">下跌 {{ summary[2] }}</span
        >共 {{ members.length }} 只 · {{ summary[3] }} 手
        <select v-model="sort">
          <option>涨幅降序</option>
          <option>涨幅升序</option>
          <option>成交量</option>
        </select>
      </div>
      <div class="scroll">
        <table>
          <thead>
            <tr>
              <th>股票</th>
              <th>最新价</th>
              <th>涨跌幅</th>
              <th>成交量（手）</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="x in members">
              <td>
                <button class="link" @click="r.select(x.stock_code)">
                  {{ x.stock_name }} {{ x.stock_code }}
                </button>
              </td>
              <td>{{ x.price.toFixed(2) }}</td>
              <td :class="color(x.pct_change)">{{ pct(x.pct_change) }}</td>
              <td>{{ fmt(x.volume) }}</td>
            </tr>
          </tbody>
        </table>
      </div></template
    >
    <template v-else>
      <div class="row wrap">
        <button
          v-for="(label, k) in kinds"
          :class="{ active: s.kind === k }"
          @click="s.kind = k"
        >
          {{ label }}
        </button>
        <small v-if="r.section === '拉升板块'"
          >{{ s.window }} 分钟内涨幅 ≥ {{ s.threshold }}%</small
        >
        <small v-else>点击板块查看成分股</small>
      </div>
      <template v-if="r.section === '板块涨速'">
        <small
          >近 {{ s.window }} 个交易分钟等权涨速 · 3 只及以上涨幅达到
          {{ s.threshold }}% 时预警</small
        >
        <div class="row wrap rapid" v-if="alerts?.length">
          <b class="up">集体拉升</b>
          <button v-for="g in alerts" @click="s.sector = g.name">
            {{ g.name }} · {{ g.rising }} 只
          </button>
        </div>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>板块</th>
                <th>区间涨速</th>
                <th>拉升家数</th>
                <th>成交家数</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="g in r.frame?.momentum?.slice(0, s.count)"
                :key="g.name"
              >
                <td>
                  <button class="link" @click="s.sector = g.name">
                    {{ g.name }}
                  </button>
                </td>
                <td :class="color(g.speed)">{{ pct(g.speed) }}</td>
                <td>{{ g.rising }}</td>
                <td>{{ g.count }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <div class="heat" v-else-if="r.section === '热力图'">
        <button
          v-for="g in groups"
          @click="s.sector = g.sector"
          :style="{
            background: g.avg_pct_change >= 0 ? '#c93342' : '#008966',
            flexGrow: Math.sqrt(g.stock_count),
            opacity: Math.min(1, 0.7 + Math.abs(g.avg_pct_change) / 12),
          }"
        >
          {{ g.sector }}<strong>{{ pct(g.avg_pct_change) }}</strong
          >{{ g.stock_count }} 只
        </button>
      </div>
      <template v-else-if="r.section === '拉升板块'">
        <div
          class="row wrap rapid"
          v-for="[name, codes] in r.frame?.rapid[s.kind]"
        >
          <button @click="s.sector = name">
            {{ name }} · {{ codes.length }} 只</button
          ><button class="link" v-for="c in codes" @click="r.select(c)">
            {{ r.names[c] }}
          </button>
        </div>
        <p v-if="!r.frame?.rapid[s.kind]?.length">
          暂无符合条件的拉升板块
        </p></template
      >
      <div v-else-if="r.section === '板块热度'" class="heat cards">
        <button v-for="g in groups.slice(0, 10)" @click="s.sector = g.sector">
          {{ g.sector
          }}<strong :class="color(g.avg_pct_change)">{{
            pct(g.avg_pct_change)
          }}</strong
          >{{ g.stock_count }} 只 ·
          {{ fmt(Math.round(g.total_volume / 10000)) }} 万手
        </button>
      </div>
      <div v-else class="scroll">
        <table>
          <thead>
            <tr>
              <th
                v-for="(label, k) in columns"
                :key="k"
                :aria-sort="direction(k)"
              >
                <button class="sort" @click="toggle(k)">{{ label }}</button>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="g in sorted" :key="g.sector">
              <td>
                <button class="link" @click="s.sector = g.sector">
                  {{ g.sector }}
                </button>
              </td>
              <td :class="color(g.avg_pct_change)">
                {{ pct(g.avg_pct_change) }}
              </td>
              <td>{{ g.stock_count }}</td>
              <td>{{ fmt(g.total_volume) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="!groups.length && r.section !== '拉升板块'">暂无板块数据</p>
    </template>
  </section>
</template>
