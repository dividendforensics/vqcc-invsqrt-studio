import React from "react";

export interface StageItem {
  id: string;
  label: string;
  peak_qubits: number;
  alloc_qubits: number;
  delta_toffoli: number;
  cum_toffoli: number;
  z_pow_gt3: number;
  note: string;
}

interface Props {
  stages: StageItem[];
  selectedId: string;
  onSelect: (id: string) => void;
}

const COLORS = ["#22d3ee", "#f5b82e", "#10b981", "#34d399", "#f5b82e", "#94a3b8"];

export const QuantumPipelineViz: React.FC<Props> = ({ stages, selectedId, onSelect }) => {
  const W = 1140;
  const H = 210;
  const boxW = 166;
  const boxH = 112;
  const gap = 22;
  const startX = 16;
  const yTop = 44;

  const active = stages.find((s) => s.id === selectedId) ?? stages[0];
  const totalT = Math.max(1, stages[stages.length - 1]?.cum_toffoli ?? 1);

  return (
    <div>
      <div className="svg-wrap">
        <svg viewBox={`0 0 ${W} ${H}`} className="flow-svg" role="img" aria-label="Compiled kickmix invsqrt pipeline">
          <defs>
            <marker id="qArrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
              <path d="M0,0 L8,4 L0,8 Z" fill="#f5b82e" />
            </marker>
          </defs>
          <text x={16} y={24} fill="#94a3b8" fontSize={12} fontFamily="JetBrains Mono, monospace">
            REAL KICKMIX 1.0.0 PIPELINE — CLICK ANY STAGE TO INSPECT EXACT MEASURED QUBITS &amp; TOFFOLIS
          </text>
          {stages.map((st, idx) => {
            const x = startX + idx * (boxW + gap);
            const col = COLORS[idx % COLORS.length];
            const isSel = st.id === active.id;
            const barW = Math.max(6, Math.round((st.delta_toffoli / totalT) * (boxW - 24)));
            return (
              <g key={st.id} style={{ cursor: "pointer" }} onClick={() => onSelect(st.id)}>
                <rect
                  x={x}
                  y={yTop}
                  width={boxW}
                  height={boxH}
                  rx={12}
                  fill={isSel ? "#152235" : "#0d1522"}
                  stroke={isSel ? "#f5b82e" : col}
                  strokeWidth={isSel ? 2.5 : 1.2}
                />
                <text x={x + 12} y={yTop + 24} fill={col} fontSize={11} fontWeight={700} fontFamily="JetBrains Mono, monospace">
                  {`STAGE ${idx + 1}`}
                </text>
                <text x={x + 12} y={yTop + 44} fill="#f1f5f9" fontSize={12} fontWeight={700}>
                  {st.label.length > 22 ? st.label.slice(0, 21) + "…" : st.label}
                </text>
                <text x={x + 12} y={yTop + 68} fill="#cbd5e1" fontSize={11} fontFamily="JetBrains Mono, monospace">
                  {`+${st.delta_toffoli} Toff · ${st.peak_qubits}Q`}
                </text>
                <rect x={x + 12} y={yTop + 82} width={boxW - 24} height={8} rx={4} fill="#1e293b" />
                <rect x={x + 12} y={yTop + 82} width={barW} height={8} rx={4} fill={col} />
                <text x={x + 12} y={yTop + 104} fill="#94a3b8" fontSize={10} fontFamily="JetBrains Mono, monospace">
                  {`${((st.delta_toffoli / totalT) * 100).toFixed(1)}% of total`}
                </text>
                {idx < stages.length - 1 && (
                  <line
                    x1={x + boxW + 2}
                    y1={yTop + boxH / 2}
                    x2={x + boxW + gap - 4}
                    y2={yTop + boxH / 2}
                    stroke="#f5b82e"
                    strokeWidth={2}
                    markerEnd="url(#qArrow)"
                  />
                )}
              </g>
            );
          })}
          <text x={16} y={190} fill="#64748b" fontSize={11} fontFamily="JetBrains Mono, monospace">
            {`TOTAL: ${stages[stages.length - 1]?.cum_toffoli.toLocaleString()} Toffoli-like · ${stages[stages.length - 1]?.peak_qubits} peak qubits · ${stages[stages.length - 1]?.z_pow_gt3} arbitrary Z_POW · 0 dirty ancillas`}
          </text>
        </svg>
      </div>
      {active && (
        <div className="subcard cyan" style={{ marginTop: 12 }}>
          <div className="subcard-head">
            <strong>{active.label}</strong>
            <span className="badge badge-gold">{`+${active.delta_toffoli} Toffoli · Peak ${active.peak_qubits}Q`}</span>
          </div>
          <div className="panel-subtitle" style={{ marginTop: 0 }}>{active.note}</div>
          <div className="kv-row" style={{ marginTop: 8 }}>
            <span className="kv-key">Cumulative Toffoli-like</span>
            <span className="kv-val">{active.cum_toffoli.toLocaleString()}</span>
          </div>
          <div className="kv-row">
            <span className="kv-key">Live Allocated Qubits (End of Stage)</span>
            <span className="kv-val">{active.alloc_qubits} qubits</span>
          </div>
          <div className="kv-row">
            <span className="kv-key">Arbitrary Z_POW (Level ≥ 4)</span>
            <span className="kv-val">{active.z_pow_gt3}</span>
          </div>
        </div>
      )}
    </div>
  );
};
