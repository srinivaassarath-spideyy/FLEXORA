import { AreaChart, Area, ResponsiveContainer, Tooltip, XAxis, YAxis, CartesianGrid } from "recharts";

function LiveChart({ data, color = "#2bd9fe", label, unit = "", fresh = false }) {
  return (
    <div className="chart-card">

      <div className="chart-header">
        <div>
          <p className="chart-label">{label}</p>

          <h3>
            {data.length > 0
              ? `${data[data.length - 1].value.toFixed(2)}${unit}`
              : "--"}
          </h3>
        </div>

        <span className="chart-live">
          <span className={fresh ? "chart-live-dot" : "chart-stale-dot"}></span>
          {fresh ? "LIVE" : data.length ? "STALE" : "NO DATA"}
        </span>
      </div>

      <div className="chart-container">
        <ResponsiveContainer width="100%" height={220}>
          <AreaChart data={data} margin={{top: 10, right: 15, bottom: 0, left: 0}}>
            <CartesianGrid stroke="#233348" strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="time" tick={{fill:"#a2b2c5", fontSize:10}} minTickGap={24} />
            <YAxis tick={{fill:"#a2b2c5", fontSize:10}} width={48} />
            
            <defs>
              <linearGradient id={`gradient-${label}`} x1="0" y1="0" x2="0" y2="1">
                <stop
                  offset="0%"
                  stopColor={color}
                  stopOpacity={0.35}
                />

                <stop
                  offset="100%"
                  stopColor={color}
                  stopOpacity={0}
                />
              </linearGradient>
            </defs>

            <Tooltip
              contentStyle={{
                background: "#0b1726",
                border: "1px solid rgba(255,255,255,0.1)",
                borderRadius: "12px",
                color: "#fff",
              }}
              formatter={(value) => [
                `${Number(value).toFixed(2)}${unit}`,
                label,
              ]}
            />

            <Area
              type="monotone"
              dataKey="value"
              stroke={color}
              strokeWidth={3}
              fill={`url(#gradient-${label})`}
              isAnimationActive={true}
              animationDuration={700}
            />

          </AreaChart>
        </ResponsiveContainer>
      </div>

    </div>
  );
}

export default LiveChart;