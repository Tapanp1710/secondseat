'use client';
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, ComposedChart, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Scatter,
  ScatterChart, Tooltip, XAxis, YAxis, ZAxis,
} from 'recharts';
import { COLORS } from './ui';
import { shortDate } from '@/lib/format';

export type Series = { key: string; name: string; color?: string; yAxisId?: 'left' | 'right'; type?: 'line' | 'bar' };
const PALETTE = [COLORS.indigo, COLORS.slate, COLORS.emerald, COLORS.amber, COLORS.red];

const axisProps = { tick: { fontSize: 11, fill: '#64748b' }, tickLine: false, axisLine: { stroke: COLORS.grid } } as const;

function Frame({ height, label, children }: { height: number; label: string; children: React.ReactElement }) {
  return (
    <div role="img" aria-label={label} style={{ height }} className="w-full" data-testid="chart">
      <ResponsiveContainer width="100%" height="100%">{children}</ResponsiveContainer>
    </div>
  );
}

export function LineSeries({
  data, xKey, series, height = 260, label, xFormat = shortDate, yFormat, rightFormat,
}: {
  data: object[]; xKey: string; series: Series[]; height?: number; label: string;
  xFormat?: (v: string) => string; yFormat?: (v: number) => string; rightFormat?: (v: number) => string;
}) {
  const hasRight = series.some((s) => s.yAxisId === 'right');
  return (
    <Frame height={height} label={label}>
      <LineChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke={COLORS.grid} vertical={false} />
        <XAxis dataKey={xKey} {...axisProps} tickFormatter={xFormat} minTickGap={32} />
        <YAxis yAxisId="left" {...axisProps} tickFormatter={yFormat} width={64} />
        {hasRight && <YAxis yAxisId="right" orientation="right" {...axisProps} tickFormatter={rightFormat} width={48} />}
        <Tooltip labelFormatter={(v) => xFormat(String(v))} formatter={(v: number, n) => [yFormat && !String(n).includes('orders') ? yFormat(v) : v, n]} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        {series.map((s, i) => (
          <Line
            key={s.key} type="monotone" dataKey={s.key} name={s.name} yAxisId={s.yAxisId ?? 'left'} dot={false} strokeWidth={2}
            stroke={s.color ?? PALETTE[i % PALETTE.length]} isAnimationActive={false}
          />
        ))}
      </LineChart>
    </Frame>
  );
}

export function AreaSeries({ data, xKey, yKey, name, height = 220, label, yFormat }: { data: object[]; xKey: string; yKey: string; name: string; height?: number; label: string; yFormat?: (v: number) => string }) {
  return (
    <Frame height={height} label={label}>
      <AreaChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke={COLORS.grid} vertical={false} />
        <XAxis dataKey={xKey} {...axisProps} tickFormatter={shortDate} minTickGap={32} />
        <YAxis {...axisProps} tickFormatter={yFormat} width={56} />
        <Tooltip labelFormatter={(v) => shortDate(String(v))} />
        <Area type="monotone" dataKey={yKey} name={name} stroke={COLORS.indigo} fill={COLORS.indigo} fillOpacity={0.12} strokeWidth={2} isAnimationActive={false} />
      </AreaChart>
    </Frame>
  );
}

export function Bars({
  data, xKey, series, height = 260, label, xFormat, yFormat, stacked,
}: {
  data: object[]; xKey: string; series: Series[]; height?: number; label: string; xFormat?: (v: string) => string; yFormat?: (v: number) => string; stacked?: boolean;
}) {
  return (
    <Frame height={height} label={label}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke={COLORS.grid} vertical={false} />
        <XAxis dataKey={xKey} {...axisProps} tickFormatter={xFormat} minTickGap={24} />
        <YAxis {...axisProps} tickFormatter={yFormat} width={56} />
        <Tooltip labelFormatter={(v) => (xFormat ? xFormat(String(v)) : String(v))} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        {series.map((s, i) => (
          <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color ?? PALETTE[i % PALETTE.length]} stackId={stacked ? 'a' : undefined} isAnimationActive={false} />
        ))}
      </BarChart>
    </Frame>
  );
}

/** Predicted vs observed with a y = x reference diagonal. */
export function CalibrationChart({ bins }: { bins: { mean_predicted: number; observed_rate: number; n: number }[] }) {
  const data = bins.map((b) => ({ x: b.mean_predicted, y: b.observed_rate, n: b.n }));
  return (
    <Frame height={260} label="Calibration chart: predicted probability against observed frequency">
      <ScatterChart margin={{ top: 8, right: 12, left: 0, bottom: 16 }}>
        <CartesianGrid stroke={COLORS.grid} />
        <XAxis type="number" dataKey="x" domain={[0, 1]} {...axisProps} name="Predicted" label={{ value: 'Predicted probability', position: 'insideBottom', offset: -8, fontSize: 11, fill: '#64748b' }} />
        <YAxis type="number" dataKey="y" domain={[0, 1]} {...axisProps} name="Observed" width={40} />
        <ZAxis type="number" dataKey="n" range={[50, 220]} name="n" />
        <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke={COLORS.slate} strokeDasharray="5 4" />
        <Tooltip cursor={{ strokeDasharray: '3 3' }} />
        <Scatter data={data} fill={COLORS.indigo} line={{ stroke: COLORS.indigo }} isAnimationActive={false} />
      </ScatterChart>
    </Frame>
  );
}

/** Bars on the left axis plus lines on the right axis, each series with its own value formatter (e.g. ₹ bars, % line). */
export function ComboSeries({
  data, xKey, bars, lines, height = 280, label, xFormat = shortDate, leftFormat, rightFormat,
}: {
  data: object[]; xKey: string; bars: Series[]; lines: Series[]; height?: number; label: string;
  xFormat?: (v: string) => string; leftFormat?: (v: number) => string; rightFormat?: (v: number) => string;
}) {
  const fmtByName: Record<string, ((v: number) => string) | undefined> = {};
  bars.forEach((s) => { fmtByName[s.name] = leftFormat; });
  lines.forEach((s) => { fmtByName[s.name] = s.yAxisId === 'left' ? leftFormat : rightFormat; });
  return (
    <Frame height={height} label={label}>
      <ComposedChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke={COLORS.grid} vertical={false} />
        <XAxis dataKey={xKey} {...axisProps} tickFormatter={xFormat} minTickGap={24} />
        <YAxis yAxisId="left" {...axisProps} tickFormatter={leftFormat} width={60} />
        {lines.some((s) => s.yAxisId !== 'left') && <YAxis yAxisId="right" orientation="right" {...axisProps} tickFormatter={rightFormat} width={44} />}
        <Tooltip labelFormatter={(v) => xFormat(String(v))}
          formatter={(v, n) => {
            const name = String(n);
            const f = fmtByName[name];
            return [v == null ? 'Not recorded' : f && typeof v === 'number' ? f(v) : String(v), name];
          }} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        {bars.map((s, i) => (
          <Bar key={s.key} yAxisId="left" dataKey={s.key} name={s.name} fill={s.color ?? PALETTE[i % PALETTE.length]} isAnimationActive={false} />
        ))}
        {lines.map((s, i) => (
          <Line key={s.key} yAxisId={s.yAxisId === 'left' ? 'left' : 'right'} type="monotone" dataKey={s.key} name={s.name} dot={false} strokeWidth={2}
            stroke={s.color ?? PALETTE[(bars.length + i) % PALETTE.length]} isAnimationActive={false} connectNulls={false} />
        ))}
      </ComposedChart>
    </Frame>
  );
}
