# Autores: Eduardo Fino (2025256902), Nicolas Zuza (2025100986)

import argparse
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from influx_client import get_influx_client, load_settings


def fetch_measurement(measurement: str, row_keys: list[str], range_expr: str) -> pd.DataFrame:
    settings = load_settings()
    influx_cfg = settings["influxdb"]
    client = get_influx_client()
    query_api = client.query_api()

    keys_flux = ", ".join(f'"{k}"' for k in row_keys)
    flux = f'''
    from(bucket: "{influx_cfg["bucket"]}")
      |> range(start: -{range_expr})
      |> filter(fn: (r) => r["_measurement"] == "{measurement}")
      |> pivot(rowKey:[{keys_flux}], columnKey: ["_field"], valueColumn: "_value")
    '''
    df = query_api.query_data_frame(flux)
    client.close()

    if isinstance(df, list):
        df = pd.concat(df, ignore_index=True) if df else pd.DataFrame()
    if df.empty:
        return df

    drop_cols = [c for c in ["result", "table", "_start", "_stop", "_measurement"] if c in df.columns]
    df = df.drop(columns=drop_cols)
    df["_time"] = pd.to_datetime(df["_time"])
    return df.sort_values("_time").reset_index(drop=True)


def _sum_monotonic_counter(series: pd.Series) -> float:
    """Soma incrementos de contadores acumulados mesmo que o processo hvac.py tenha reiniciado."""
    s = pd.to_numeric(series, errors="coerce").dropna()
    if s.empty:
        return 0.0
    diff = s.diff()
    increments = np.where(diff.isna() | (diff < 0), s, diff)
    return float(np.sum(increments))


def run_analysis(range_expr: str = "24h"):
    env_df = fetch_measurement("environment_metrics", ["_time", "room", "device_id"], range_expr=range_expr)
    if env_df.empty:
        raise RuntimeError(f"⚠️ Sem dados em 'environment_metrics' para a janela -{range_expr}.")

    hvac_df = fetch_measurement("hvac_events", ["_time", "room", "hvac_mode"], range_expr=range_expr)

    env_metrics = ["temperature_c", "humidity_pct", "co2_ppm", "light_lux", "voc_ppb", "occupancy_simulated"]
    for col in env_metrics + ["is_anomaly", "hvac_active"]:
        if col in env_df.columns:
            env_df[col] = pd.to_numeric(env_df[col], errors="coerce")
        else:
            env_df[col] = 0.0

    t_start = env_df["_time"].min()
    t_end = env_df["_time"].max()
    active_minutes = (t_end - t_start).total_seconds() / 60.0

    out_dir = Path("analysis_output")
    out_dir.mkdir(exist_ok=True)

    # =========================================================================
    # 1. ESTATÍSTICAS DESCRITIVAS E ANOMALIAS POR SALA
    # =========================================================================
    print(
        f"=== 1. ESTATÍSTICAS DESCRITIVAS POR SALA "
        f"(Janela: -{range_expr} | Duração efetiva: {active_minutes:.1f} min | N={len(env_df)} leituras) ==="
    )
    stats = env_df.groupby("room")[["temperature_c", "humidity_pct", "co2_ppm", "light_lux", "voc_ppb"]].agg(
        ["mean", "median", "std", "min", "max"]
    ).round(2)

    room_kpis = env_df.groupby("room").agg(
        leituras=("temperature_c", "count"),
        ocupacao_pct=("occupancy_simulated", lambda s: round(s.mean() * 100, 1)),
        anomalias=("is_anomaly", lambda s: int(s.sum())),
        taxa_anomalias_pct=("is_anomaly", lambda s: round(s.mean() * 100, 2)),
        hvac_ativo_pct=("hvac_active", lambda s: round(s.mean() * 100, 1)),
    )
    print(stats.to_string())
    print("\n--- Indicadores Operacionais por Sala ---")
    print(room_kpis.to_string())

    avg_temp = env_df.groupby("room")["temperature_c"].mean()
    avg_co2 = env_df.groupby("room")["co2_ppm"].mean()
    print(f"\n🔥 Sala com maior temperatura média: {avg_temp.idxmax()} ({avg_temp.max():.2f} °C)")
    print(f"🌫️ Sala com maior CO2 médio: {avg_co2.idxmax()} ({avg_co2.max():.1f} ppm)")
    print(f"🚨 Total global de anomalias detetadas: {int(env_df['is_anomaly'].sum())}")

    stats.to_csv(out_dir / "summary_stats.csv")
    room_kpis.to_csv(out_dir / "room_operational_kpis.csv")

    # =========================================================================
    # 2. IMPACTO QUANTITATIVO DA OCUPAÇÃO (LIVRE vs. OCUPADA)
    # =========================================================================
    print("\n=== 2. IMPACTO DA OCUPAÇÃO NAS VARIÁVEIS AMBIENTAIS ===")
    occ_summary = (
        env_df.groupby("occupancy_simulated")[["temperature_c", "humidity_pct", "co2_ppm", "light_lux", "voc_ppb"]]
        .mean()
        .round(2)
    )
    occ_summary.index = occ_summary.index.map({0: "Livre (0)", 1: "Ocupada (1)"})
    if "Livre (0)" in occ_summary.index and "Ocupada (1)" in occ_summary.index:
        occ_summary.loc["Diferença (Ocupada - Livre)"] = (
            occ_summary.loc["Ocupada (1)"] - occ_summary.loc["Livre (0)"]
        ).round(2)
    print(occ_summary.to_string())
    occ_summary.to_csv(out_dir / "occupancy_impact.csv")

    # =========================================================================
    # 3. MATRIZ DE CORRELAÇÃO DE PEARSON
    # =========================================================================
    print("\n=== 3. MATRIZ DE CORRELAÇÃO DE PEARSON ===")
    corr_cols = env_metrics + ["hvac_active"]
    corr = env_df[corr_cols].corr().round(3)
    print(corr.to_string())
    print(f"\n🔗 Correlação Ocupação vs. CO2: {corr.loc['occupancy_simulated', 'co2_ppm']:.3f}")
    print(f"🔗 Correlação Ocupação vs. Luminosidade: {corr.loc['occupancy_simulated', 'light_lux']:.3f}")
    corr.to_csv(out_dir / "correlations.csv")

    # =========================================================================
    # 4. DESEMPENHO E CUSTOS DO SISTEMA HVAC (hvac_events)
    # =========================================================================
    print("\n=== 4. DESEMPENHO E CUSTOS DO SISTEMA HVAC ===")
    if not hvac_df.empty:
        for col in ["is_active", "active_minutes", "cost_eur"]:
            if col in hvac_df.columns:
                hvac_df[col] = pd.to_numeric(hvac_df[col], errors="coerce")

        hvac_summary = hvac_df.groupby("room").agg(
            eventos=("is_active", "count"),
            duty_cycle_pct=("is_active", lambda s: round(s.mean() * 100, 1)),
            minutos_ativos=("active_minutes", lambda s: round(_sum_monotonic_counter(s), 2)),
            custo_total_eur=("cost_eur", lambda s: round(_sum_monotonic_counter(s), 4)),
        )
        modes_pct = (
            pd.crosstab(hvac_df["room"], hvac_df["hvac_mode"], normalize="index")
            .mul(100)
            .round(1)
            .add_prefix("modo_")
            .add_suffix("_pct")
        )
        hvac_report = pd.concat([hvac_summary, modes_pct], axis=1)
        print(hvac_report.to_string())
        print(f"\n💶 Custo total acumulado (todas as salas): {hvac_report['custo_total_eur'].sum():.4f} €")
        hvac_report.to_csv(out_dir / "hvac_summary.csv")
    else:
        hvac_report = pd.DataFrame()
        print("⚠️ Sem registos em 'hvac_events' no intervalo selecionado.")

    # =========================================================================
    # GRÁFICO 1: DISTRIBUIÇÕES POR SALA (BOXPLOTS) + IMPACTO DA OCUPAÇÃO
    # =========================================================================
    rooms = sorted(env_df["room"].dropna().unique())
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.8))

    temp_data = [env_df.loc[env_df["room"] == r, "temperature_c"].dropna() for r in rooms]
    bp1 = axes[0].boxplot(temp_data, patch_artist=True)
    axes[0].set_xticklabels(rooms)
    for patch in bp1["boxes"]:
        patch.set_facecolor("#4C8CB5")
        patch.set_alpha(0.75)
    axes[0].axhline(25.5, color="#D9534F", linestyle="--", linewidth=1.2, label="Limiar Cool (25,5 °C)")
    axes[0].axhline(18.0, color="#2B6CB0", linestyle=":", linewidth=1.2, label="Limiar Heat (18,0 °C)")
    axes[0].set_title("Distribuição de Temperatura por Sala")
    axes[0].set_ylabel("Temperatura (°C)")
    axes[0].legend(fontsize=8)
    axes[0].grid(axis="y", alpha=0.25)

    co2_data = [env_df.loc[env_df["room"] == r, "co2_ppm"].dropna() for r in rooms]
    bp2 = axes[1].boxplot(co2_data, patch_artist=True)
    axes[1].set_xticklabels(rooms)
    for patch in bp2["boxes"]:
        patch.set_facecolor("#48A999")
        patch.set_alpha(0.75)
    axes[1].axhline(950.0, color="#D9534F", linestyle="--", linewidth=1.2, label="Limiar Ventilação (950 ppm)")
    axes[1].set_title("Distribuição de CO₂ por Sala")
    axes[1].set_ylabel("CO₂ (ppm)")
    axes[1].legend(fontsize=8)
    axes[1].grid(axis="y", alpha=0.25)

    if "Livre (0)" in occ_summary.index and "Ocupada (1)" in occ_summary.index:
        x = np.arange(2)
        width = 0.35
        co2_vals = [occ_summary.loc["Livre (0)", "co2_ppm"], occ_summary.loc["Ocupada (1)", "co2_ppm"]]
        voc_vals = [occ_summary.loc["Livre (0)", "voc_ppb"], occ_summary.loc["Ocupada (1)", "voc_ppb"]]

        ax3_twin = axes[2].twinx()
        b1 = axes[2].bar(x - width / 2, co2_vals, width, color="#2E7D6B", label="CO₂ Médio (ppm)")
        b2 = ax3_twin.bar(x + width / 2, voc_vals, width, color="#E09F3E", label="VOC Médio (ppb)")

        axes[2].set_xticks(x)
        axes[2].set_xticklabels(["Sala Livre (0)", "Sala Ocupada (1)"])
        axes[2].set_ylabel("CO₂ Médio (ppm)", color="#2E7D6B")
        ax3_twin.set_ylabel("VOC Médio (ppb)", color="#B7791F")
        axes[2].set_title("Impacto da Ocupação na Qualidade do Ar")
        axes[2].bar_label(b1, fmt="%.0f", padding=2, fontsize=8)
        ax3_twin.bar_label(b2, fmt="%.0f", padding=2, fontsize=8)

    plt.tight_layout()
    plt.savefig(out_dir / "distributions_and_occupancy.png", dpi=160)
    plt.close()

    # =========================================================================
    # GRÁFICO 2: HEATMAP DE CORRELAÇÕES + ANOMALIAS E CUSTO HVAC POR SALA
    # =========================================================================
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.2))

    labels_pt = ["Temp.", "Humid.", "CO₂", "Luz", "VOC", "Ocupação", "HVAC"]
    im = axes[0].imshow(corr.values, cmap="coolwarm", vmin=-1, vmax=1)
    axes[0].set_xticks(range(len(labels_pt)))
    axes[0].set_yticks(range(len(labels_pt)))
    axes[0].set_xticklabels(labels_pt, rotation=30, ha="right")
    axes[0].set_yticklabels(labels_pt)
    axes[0].set_title("Matriz de Correlação de Pearson")
    for i in range(len(labels_pt)):
        for j in range(len(labels_pt)):
            val = corr.iloc[i, j]
            txt_color = "white" if abs(val) > 0.55 else "black"
            axes[0].text(j, i, f"{val:.2f}", ha="center", va="center", fontsize=8.5, color=txt_color)
    fig.colorbar(im, ax=axes[0], fraction=0.046, pad=0.04)

    x_r = np.arange(len(rooms))
    width_r = 0.36
    anomalies_vals = [room_kpis.loc[r, "anomalias"] for r in rooms]
    b_anom = axes[1].bar(x_r - width_r / 2, anomalies_vals, width_r, color="#C53030", label="Anomalias Detetadas")
    axes[1].set_ylabel("N.º de Anomalias", color="#C53030")
    axes[1].set_xticks(x_r)
    axes[1].set_xticklabels(rooms)
    axes[1].bar_label(b_anom, fmt="%d", padding=2, fontsize=8.5)

    if not hvac_report.empty:
        ax_cost = axes[1].twinx()
        cost_vals = [hvac_report.loc[r, "custo_total_eur"] if r in hvac_report.index else 0.0 for r in rooms]
        b_cost = ax_cost.bar(x_r + width_r / 2, cost_vals, width_r, color="#2B6CB0", label="Custo HVAC (€)")
        ax_cost.set_ylabel("Custo Acumulado HVAC (€)", color="#2B6CB0")
        ax_cost.bar_label(b_cost, fmt="%.3f€", padding=2, fontsize=8.5)
        axes[1].set_title("Anomalias Detetadas e Custo HVAC por Sala")
    else:
        axes[1].set_title("Anomalias Detetadas por Sala")

    plt.tight_layout()
    plt.savefig(out_dir / "correlations_and_hvac_performance.png", dpi=160)
    plt.close()

    print(f"\n✅ Ficheiros CSV e gráficos guardados em '{out_dir}/'.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Análise estatística e energética offline do sistema IoT")
    parser.add_argument("--hours", type=int, default=24, help="Janela histórica em horas (default: 24)")
    parser.add_argument("--minutes", type=int, default=None, help="Janela histórica em minutos (sobrepõe --hours)")
    args = parser.parse_args()

    window = f"{args.minutes}m" if args.minutes is not None else f"{args.hours}h"
    run_analysis(range_expr=window)