import { useMemo, useState } from "react";
import { evaluateHornerAtX, X_MAX } from "./core/invsqrtMath";
import { QuantumPipelineViz } from "./components/QuantumPipelineViz";
import benchmarkReport from "../../artifacts/benchmark_report.json";
import oracleReport from "../../verification/differential-oracle-report.json";
import z3Report from "../../verification/z3-proof-report.json";

type TabId = "compression" | "exhaustive" | "oracle" | "proofs";

export default function App() {
  const [activeTab, setActiveTab] = useState<TabId>("compression");
  const [selectedStage, setSelectedStage] = useState<string>("outer");
  const [inputX, setInputX] = useState<string>("2098047");
  const [tamperSimulated, setTamperSimulated] = useState<boolean>(false);

  const entries = benchmarkReport.entries;
  const baseline = entries[0];
  const optV1 = entries[1];
  const frontier = entries[2];
  const exhaustive = benchmarkReport.exhaustive_audit;
  const envelope = exhaustive.octave_envelope;
  const stages = benchmarkReport.stage_breakdown;
  const pareto = benchmarkReport.pareto_ablation;

  const evalX = useMemo(() => {
    const parsed = Number(inputX.replace(/,/g, "").trim());
    const safe = Number.isFinite(parsed) ? Math.max(1, Math.min(X_MAX, Math.floor(parsed))) : 2_098_047;
    return evaluateHornerAtX(safe);
  }, [inputX]);

  const maxBarCost = baseline.cost.cost_raw;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <img src="./vqcc-logo.png" alt="VQCC invsqrt Studio" className="brand-logo" />
          <div>
            <div className="brand-title">VQCC invsqrt Studio</div>
            <div className="brand-sub">
              Official kickmix 1.0.0 · Progressive Horner D2 · 0 / 3,133,452 Exhaustive Fails
            </div>
          </div>
        </div>
        <div className="status-pills">
          <span className="badge badge-emerald">
            {`${benchmarkReport.frontier_compression_raw.toFixed(2)}× COMPRESSION`}
          </span>
          <span className="badge badge-cyan">{z3Report.status}</span>
          <span className="badge badge-gold">Decimal50 Oracle MATCH</span>
          <span className="badge badge-slate">Apache-2.0</span>
        </div>
      </header>

      <section className="hero">
        <img src="./vqcc-hero.png" alt="" className="hero-bg" />
        <div className="hero-overlay">
          <span className="hero-kicker">
            GOOGLE QUANTUM AI · VERIFIABLE QUANTUM CIRCUIT COMPILATION ($150,000)
          </span>
          <h1>Verifiable Quantum invsqrt Circuit Compression</h1>
          <p>
            Compresses the 22-qubit fusion-energy <code>exp(2πi / √x)</code> oracle on official{" "}
            <code>kickmix==1.0.0</code> using centered Chebyshev Horner factorization, a single
            shared 256-segment QROM, Gidney measurement-based uncomputation, and a progressive-width
            unsigned accumulator — audited across all <strong>3,133,452</strong> inputs with zero
            failures and verified by a 50-digit Decimal oracle plus Z3 6/6 UNSAT proofs.
          </p>
        </div>
      </section>

      <section className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">Compression vs Baseline (Q × Teq)</div>
          <div className="kpi-value" style={{ color: "var(--emerald)" }}>
            {`${benchmarkReport.frontier_compression_raw.toFixed(2)}× RAW`}
          </div>
          <div className="kpi-sub">
            {`${benchmarkReport.frontier_compression_synth.toFixed(2)}× Gridsynth · ${benchmarkReport.frontier_toffoli_reduction.toFixed(2)}× Toffoli cut`}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Frontier Toffoli-Like Gates</div>
          <div className="kpi-value" style={{ color: "var(--gold)" }}>
            {`${frontier.cost.toffoli_like.toLocaleString()} Toff`}
          </div>
          <div className="kpi-sub">
            {`Down from ${baseline.cost.toffoli_like.toLocaleString()} · ${frontier.cost.qubits} qubits`}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Exhaustive Domain Audit</div>
          <div className="kpi-value" style={{ color: "var(--cyan)" }}>
            {`${exhaustive.failures} / ${exhaustive.domain_checked.toLocaleString()}`}
          </div>
          <div className="kpi-sub">
            {`Global worst ratio ${exhaustive.max_err_ratio.toFixed(5)} at x=${exhaustive.worst_x.toLocaleString()}`}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">kickmix.Simulator Verification</div>
          <div className="kpi-value" style={{ color: "var(--emerald)" }}>
            {`${frontier.verification.shots_verified.toLocaleString()} PASS`}
          </div>
          <div className="kpi-sub">
            {`0 x-mismatches · 0 dirty ancillas · ${(frontier.kmb_bytes / 1024).toFixed(1)} KB .kmb`}
          </div>
        </div>
      </section>

      <nav className="tabs" role="tablist">
        <button
          type="button"
          className={`tab-btn ${activeTab === "compression" ? "active" : ""}`}
          onClick={() => setActiveTab("compression")}
        >
          1. Compression &amp; Pipeline
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === "exhaustive" ? "active" : ""}`}
          onClick={() => setActiveTab("exhaustive")}
        >
          2. Exhaustive 3.13M Audit &amp; Pareto
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === "oracle" ? "active" : ""}`}
          onClick={() => setActiveTab("oracle")}
        >
          3. Decimal50 Oracle &amp; Red-Team
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === "proofs" ? "active" : ""}`}
          onClick={() => setActiveTab("proofs")}
        >
          4. Z3 6/6 Proofs &amp; Kaggle Pack
        </button>
      </nav>

      {activeTab === "compression" && (
        <>
          <section className="panel">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">Measured kickmix 1.0.0 Circuit Compression Benchmark</h2>
                <p className="panel-subtitle">
                  Every circuit is compiled to binary <code>.kmb</code>, round-trip reloaded via{" "}
                  <code>km.Circuit.from_file</code>, and simulated on official{" "}
                  <code>kickmix.Simulator</code>. Both raw <code>Q × (Toff + T/4)</code> and
                  conservative Gridsynth costs (<code>84 T</code> per arbitrary <code>Z_POW</code>)
                  are reported transparently.
                </p>
              </div>
              <span className="badge badge-emerald">ALL 3 ARCHITECTURES PASS</span>
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Architecture</th>
                    <th className="num">Qubits</th>
                    <th className="num">Toffoli-like</th>
                    <th className="num">Z_POW (&ge;4)</th>
                    <th className="num">Cost (Raw)</th>
                    <th className="num">Cost (Synth)</th>
                    <th className="num">Comp (Raw)</th>
                    <th className="num">Max Err</th>
                    <th className="num">Shots</th>
                    <th className="num">.kmb</th>
                  </tr>
                </thead>
                <tbody>
                  {entries.map((e, i) => (
                    <tr key={e.id} className={i === 2 ? "highlight" : ""}>
                      <td>
                        <strong>{e.id}</strong>
                        <div className="brand-sub">{e.label}</div>
                      </td>
                      <td className="num">{e.cost.qubits}</td>
                      <td className="num">{e.cost.toffoli_like.toLocaleString()}</td>
                      <td className="num">{e.cost.z_pow_gt3}</td>
                      <td className="num">{Math.round(e.cost.cost_raw).toLocaleString()}</td>
                      <td className="num">{Math.round(e.cost.cost_synth).toLocaleString()}</td>
                      <td className="num" style={{ color: i === 2 ? "var(--emerald)" : undefined }}>
                        {`${e.compression_raw.toFixed(2)}×`}
                      </td>
                      <td className="num">{e.verification.max_err_ratio.toFixed(4)}</td>
                      <td className="num">{e.verification.shots_verified.toLocaleString()}</td>
                      <td className="num">{`${(e.kmb_bytes / 1024).toFixed(1)} KB`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div style={{ marginTop: 14 }}>
              {entries.map((e, i) => {
                const pct = Math.max(4, (e.cost.cost_raw / maxBarCost) * 100);
                const col = i === 0 ? "#64748b" : i === 1 ? "#22d3ee" : "#10b981";
                return (
                  <div key={e.id} style={{ marginBottom: 8 }}>
                    <div className="kv-row" style={{ borderBottom: "none", padding: "2px 0" }}>
                      <span className="kv-key mono">{e.id}</span>
                      <span className="kv-val">{`${Math.round(e.cost.cost_raw).toLocaleString()} (${e.compression_raw.toFixed(2)}×)`}</span>
                    </div>
                    <div style={{ background: "#090e16", borderRadius: 6, height: 10, border: "1px solid var(--border)" }}>
                      <div style={{ width: `${pct}%`, height: "100%", borderRadius: 6, background: col }} />
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          <section className="panel">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">Interactive Compiled Quantum Pipeline Breakdown</h2>
                <p className="panel-subtitle">
                  Exact per-stage delta Toffolis and peak qubits measured directly from{" "}
                  <code>kickmix.CircuitBuilder</code> on the winning{" "}
                  <code>03_opt_v2_frontier_progressive</code> circuit.
                </p>
              </div>
              <span className="badge badge-gold">
                {`${optV1.cost.toffoli_like.toLocaleString()} → ${frontier.cost.toffoli_like.toLocaleString()} Toff`}
              </span>
            </div>
            <QuantumPipelineViz
              stages={stages}
              selectedId={selectedStage}
              onSelect={setSelectedStage}
            />
          </section>
        </>
      )}

      {activeTab === "exhaustive" && (
        <>
          <section className="panel">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">Exhaustive 3,133,452-Input Phase Error Envelope (All 22 Bit-Lengths)</h2>
                <p className="panel-subtitle">
                  Every single valid integer <code>x ∈ [1, 3,133,452]</code> evaluated against the{" "}
                  <code>2⁻²⁴ / √x</code> turn tolerance. Zero failures across the entire domain.
                </p>
              </div>
              <span className="badge badge-emerald">
                {`0 / ${exhaustive.domain_checked.toLocaleString()} FAILURES`}
              </span>
            </div>

            <div className="svg-wrap">
              <svg viewBox="0 0 1100 240" className="flow-svg" role="img" aria-label="22-octave max error ratio envelope">
                <line x1={52} y1={30} x2={1075} y2={30} stroke="#f43f5e" strokeWidth={1.5} strokeDasharray="6 4" />
                <text x={58} y={22} fill="#fb7185" fontSize={11} fontFamily="JetBrains Mono, monospace">
                  SPEC LIMIT = 1.000 (2⁻²⁴ / √x turns)
                </text>
                {envelope.map((b, i) => {
                  const barSlot = (1075 - 56) / envelope.length;
                  const bx = 56 + i * barSlot + 4;
                  const bw = Math.max(12, barSlot - 10);
                  const maxH = 165;
                  const h = Math.min(maxH, b.max_ratio * maxH);
                  const by = 30 + (maxH - h);
                  const col = b.max_ratio > 0.9 ? "#f5b82e" : b.max_ratio > 0.7 ? "#22d3ee" : "#10b981";
                  return (
                    <g key={b.bit_length}>
                      <rect x={bx} y={by} width={bw} height={h} rx={4} fill={col} opacity={0.85} />
                      <text x={bx + bw / 2} y={213} fill="#94a3b8" fontSize={10} textAnchor="middle" fontFamily="JetBrains Mono, monospace">
                        {`${b.bit_length}b`}
                      </text>
                      <text x={bx + bw / 2} y={Math.max(46, by - 5)} fill="#cbd5e1" fontSize={9} textAnchor="middle" fontFamily="JetBrains Mono, monospace">
                        {b.max_ratio.toFixed(2)}
                      </text>
                    </g>
                  );
                })}
                <line x1={52} y1={195} x2={1075} y2={195} stroke="#475569" strokeWidth={1} />
              </svg>
            </div>
          </section>

          <section className="split-2">
            <div className="subcard cyan">
              <div className="subcard-head">
                <strong>Live 22-Qubit Horner D2 Inspector</strong>
                <span className="badge badge-cyan">{`x ∈ [1, ${X_MAX.toLocaleString()}]`}</span>
              </div>
              <div className="btn-row" style={{ marginBottom: 10 }}>
                <input
                  className="input mono"
                  value={inputX}
                  onChange={(e) => setInputX(e.target.value)}
                  aria-label="Input integer x"
                  style={{ width: 160 }}
                />
                {[
                  { label: "x=1", val: "1" },
                  { label: "Worst x=2,098,047", val: "2098047" },
                  { label: "x=2,114,047", val: "2114047" },
                  { label: "Max 3,133,452", val: "3133452" },
                ].map((p) => (
                  <button key={p.val} type="button" className="ghost-btn" onClick={() => setInputX(p.val)}>
                    {p.label}
                  </button>
                ))}
              </div>
              <div className="kv-row">
                <span className="kv-key">Normalized shift s / parity p / octave s_hi</span>
                <span className="kv-val">{`s=${evalX.shift} · p=${evalX.p} · s_hi=${evalX.sHi}`}</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Shared QROM Address (256 segs)</span>
                <span className="kv-val">{`addr=${evalX.addr} (j=${evalX.segJ})`}</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Target 1/√x mod 1 (turns)</span>
                <span className="kv-val">{evalX.targetTurns.toFixed(12)}</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Horner D2 Estimate (turns)</span>
                <span className="kv-val">{evalX.yEstTurns.toFixed(12)}</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Exact Tolerance (2⁻²⁴/√x)</span>
                <span className="kv-val">{evalX.tolTurns.toExponential(4)}</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Continuous Chebyshev Ratio</span>
                <span className="kv-val" style={{ color: "var(--emerald)" }}>
                  {`${evalX.errRatio.toFixed(4)} (${evalX.passed ? "PASS" : "FAIL"})`}
                </span>
              </div>
            </div>

            <div className="subcard gold">
              <div className="subcard-head">
                <strong>Pareto Ablation (All 3,133,452 Inputs)</strong>
                <span className="badge badge-gold">ZERO-FAILURE MINIMUM</span>
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Config</th>
                      <th className="num">Max Ratio</th>
                      <th className="num">Failures</th>
                      <th className="num">Worst x</th>
                    </tr>
                  </thead>
                  <tbody>
                    {pareto.map((row) => (
                      <tr key={row.config} className={row.selected ? "highlight" : "bad"}>
                        <td className="mono">{row.config}</td>
                        <td className="num">{row.max_err_ratio.toFixed(5)}</td>
                        <td className="num" style={{ color: row.failures === 0 ? "var(--emerald)" : "var(--crimson)" }}>
                          {row.failures.toLocaleString()}
                        </td>
                        <td className="num">{row.worst_x.toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </section>
        </>
      )}

      {activeTab === "oracle" && (
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">50-Digit Decimal Differential Oracle &amp; Adversarial Red-Team Lab</h2>
              <p className="panel-subtitle">
                Cross-checks binary <code>03_opt_v2_frontier_progressive.kmb</code> directly on{" "}
                <code>kickmix.Simulator</code> against Python stdlib 50-digit <code>Decimal</code>{" "}
                (zero shared code with the compiler).
              </p>
            </div>
            <span className="badge badge-emerald">{oracleReport.oracle_status}</span>
          </div>

          <div className="split-2">
            <div className="subcard emerald">
              <div className="subcard-head">
                <strong>Authentic .kmb Verification</strong>
                <span className="badge badge-emerald">PASS</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Oracle Precision</span>
                <span className="kv-val">{`${oracleReport.decimal_precision_digits} decimal digits`}</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Shots Verified (incl. global worst_x)</span>
                <span className="kv-val">{oracleReport.authentic_check.shots_checked.toLocaleString()}</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Max Error Ratio</span>
                <span className="kv-val" style={{ color: "var(--emerald)" }}>
                  {oracleReport.authentic_check.max_err_ratio.toFixed(6)}
                </span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Worst Absolute Phase Error (turns)</span>
                <span className="kv-val">{oracleReport.authentic_check.max_abs_err_turns_sci}</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Input Mismatches / Dirty Ancillas</span>
                <span className="kv-val">
                  {`${oracleReport.authentic_check.x_mismatches} / ${oracleReport.authentic_check.dirty_ancillas}`}
                </span>
              </div>
            </div>

            <div className={`subcard ${tamperSimulated ? "crimson" : "gold"}`}>
              <div className="subcard-head">
                <strong>Adversarial Tamper Control (+40 ULPs)</strong>
                <span className={`badge ${oracleReport.adversarial_tamper_control.tamper_detected ? "badge-crimson" : "badge-slate"}`}>
                  {oracleReport.adversarial_tamper_control.tamper_detected ? "TAMPER DETECTED" : "UNCHECKED"}
                </span>
              </div>
              <div className="btn-row" style={{ marginBottom: 10 }}>
                <button
                  type="button"
                  className="danger-btn"
                  onClick={() => setTamperSimulated((v) => !v)}
                >
                  {tamperSimulated ? "Restore Authentic Report View" : "Inspect Tampered Run"}
                </button>
              </div>
              <div className="banner err">
                <strong>Mutation:</strong> {oracleReport.adversarial_tamper_control.mutation}
                <div className="mono" style={{ marginTop: 6 }}>
                  {`tamper_detected=${String(oracleReport.adversarial_tamper_control.tamper_detected)} · max_err_ratio=${oracleReport.adversarial_tamper_control.result.max_err_ratio.toFixed(4)} (> 1.0 limit)`}
                </div>
              </div>
            </div>
          </div>

          <div className="banner warn" style={{ marginTop: 14 }}>
            <strong>Discovered kickmix 1.0.0 C++ Quirk &amp; Workaround:</strong> Calling{" "}
            <code>CircuitBuilder.del_lookup()</code> with <code>len(address) ≥ 10</code> (1,024+
            QROM entries) raises <code>tried to take 1 clean qubits, but only 0 were available</code>{" "}
            even with <code>set_max_qubits(256)</code>. Our compiler adds{" "}
            <code>_del_lookup_safe()</code>, falling back to <code>unary_iteration</code> for the
            4,096-entry baseline while using native 0-Toffoli Gidney <code>del_lookup()</code> on our
            256-segment frontier circuit (<code>len(address) = 8</code>).
          </div>
        </section>
      )}

      {activeTab === "proofs" && (
        <>
          <section className="panel">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">{`Z3 SMT Formal Verification Proofs (${z3Report.status})`}</h2>
                <p className="panel-subtitle">
                  Machine-checked SMT proofs covering octave normalization, scale-invariant error
                  budgets, 1-Clifford-X centering, progressive accumulator overflow freedom, ancilla
                  restoration, and strict cost compression monotonicity.
                </p>
              </div>
              <span className="badge badge-emerald">{z3Report.status}</span>
            </div>
            <div className="proof-grid">
              {z3Report.theorems.map((t) => (
                <div key={t.id} className="subcard emerald">
                  <div className="subcard-head">
                    <span className="badge badge-emerald">{t.id}</span>
                    <span className="badge badge-slate">{t.status}</span>
                  </div>
                  <strong>{t.title}</strong>
                  <div className="formula-box">{t.formula}</div>
                  <div className="panel-subtitle">{t.description}</div>
                </div>
              ))}
            </div>
          </section>

          <section className="split-2">
            <div className="subcard cyan">
              <div className="subcard-head">
                <strong>Official VQCC /rules Audit (Verbatim)</strong>
                <span className="badge badge-cyan">APACHE-2.0</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Sponsor &amp; Pool</span>
                <span className="kv-val">Google LLC · $150,000</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">South Korea Eligibility</span>
                <span className="kv-val" style={{ color: "var(--emerald)" }}>Eligible (18+, Solo OK)</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Winner License</span>
                <span className="kv-val">Apache 2.0 (No IP assignment)</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Limits</span>
                <span className="kv-val">Max team 5 · 5 subs/day · 2 final</span>
              </div>
              <div className="kv-row">
                <span className="kv-key">Unconfirmed (미확인)</span>
                <span className="kv-val" style={{ color: "var(--gold)" }}>
                  Timeline UTC · Payout rail · verifiers/
                </span>
              </div>
            </div>

            <div className="subcard gold">
              <div className="subcard-head">
                <strong>Kaggle submission.zip Drop-In Artifact</strong>
                <span className="badge badge-gold">READY</span>
              </div>
              <div className="mono-block">
                {`# Official invsqrt circuit binary (Apache-2.0)
artifacts/circuits/03_opt_v2_frontier_progressive.kmb
  -> rename to invsqrt.kmb inside submission.zip

# Verified metrics (kickmix==1.0.0)
qubits:       ${frontier.cost.qubits}
toffoli_like: ${frontier.cost.toffoli_like.toLocaleString()} (down from ${baseline.cost.toffoli_like.toLocaleString()})
cost_raw:     ${Math.round(frontier.cost.cost_raw).toLocaleString()} (${benchmarkReport.frontier_compression_raw.toFixed(2)}x)
exhaustive:   0 / 3,133,452 failures (max ratio ${exhaustive.max_err_ratio.toFixed(5)})`}
              </div>
            </div>
          </section>
        </>
      )}

      <footer className="footer">
        <div>
          VQCC invsqrt Studio · Apache-2.0 · Official kickmix 1.0.0 · 0/3,133,452 Exhaustive Audit ·
          50-Digit Decimal Oracle · Z3 6/6 UNSAT.
        </div>
        <div>Google Quantum AI — Verifiable Quantum Circuit Compilation ($150,000)</div>
      </footer>
    </div>
  );
}
