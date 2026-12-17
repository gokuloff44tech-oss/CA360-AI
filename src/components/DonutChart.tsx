import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip } from 'recharts';

export function DonutChart({ data }: { data: { name: string; value: number; color: string }[] }) {
  const total = data.reduce((a, d) => a + d.value, 0);
  return (
    <div className="h-44 relative mt-2">
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie data={data} dataKey="value" innerRadius={52} outerRadius={72} paddingAngle={2} strokeWidth={0}>
            {data.map((d, i) => <Cell key={i} fill={d.color} />)}
          </Pie>
          <Tooltip
            formatter={(v, n) => [`${v} invoice${v === 1 ? '' : 's'}`, String(n)]}
            contentStyle={{ borderRadius: 10, border: '1px solid #E4E7EC', fontSize: 12 }}
          />
        </PieChart>
      </ResponsiveContainer>
      <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
        <span className="text-[22px] font-bold tabular text-ink-900 dark:text-white">{total}</span>
        <span className="text-[11px] text-ink-500">invoices</span>
      </div>
    </div>
  );
}
