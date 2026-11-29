# Autores: Eduardo Fino (2025256902), Nicolas Zuza (2025100986)

from pathlib import Path
import matplotlib.pyplot as plt
import pandas as pd
from influx_client import get_influx_client, load_settings


def fetch_historical_data(hours: int = 24) -> pd.DataFrame:
    settings = load_settings()
    influx_cfg = settings["influxdb"]
    client = get_influx_client()
    query_api = client.query_api()

    flux = f'''
    from(bucket: "{influx_cfg["bucket"]}")
      |> range(start: -{hours}h)
      |> filter(fn: (r) => r["_measurement"] == "environment_metrics")
      |> pivot(rowKey:["_time", "room", "device_id"], columnKey: ["_field"], valueColumn: "_value")
    '''
    df = query_api.query_data_frame(flux)
    client.close()

    if isinstance(df, list):
        df = pd.concat(df, ignore_index=True)
    if df.empty:
        raise RuntimeError("⚠️ Sem dados no InfluxDB para o intervalo selecionado.")

    df["_time"] = pd.to_datetime(df["_time"])
    return df.sort_values("_time")


def run_analysis():
    df = fetch_historical_data(hours=24)
    metrics = ["temperature_c", "humidity_pct", "co2_ppm", "light_lux", "voc_ppb", "occupancy_simulated"]

    print("=== 1. ESTATÍSTICAS DESCRITIVAS POR SALA (Média, Mediana, Mín, Máx) ===")
    stats = df.groupby("room")[metrics].agg(["mean", "median", "min", "max"]).round(2)
    print(stats.to_string())

    avg_temp_by_room = df.groupby("room")["temperature_c"].mean()
    hottest_room = avg_temp_by_room.idxmax()
    print(f"\n🔥 Sala com maior temperatura média: {hottest_room} ({avg_temp_by_room[hottest_room]:.2f} °C)")

    print("\n=== 2. CORRELAÇÕES ENTRE VARIÁVEIS (Pearson) ===")
    corr = df[metrics].corr().round(3)
    print(corr.to_string())
    print(f"\n🔗 Correlação Ocupação vs CO2: {corr.loc['occupancy_simulated', 'co2_ppm']:.3f}")

    out_dir = Path("analysis_output")
    out_dir.mkdir(exist_ok=True)
    stats.to_csv(out_dir / "summary_stats.csv")
    corr.to_csv(out_dir / "correlations.csv")

    # Gráfico 1: Distribuições de Temperatura e Humidade por sala
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    for room, grp in df.groupby("room"):
        axes[0].hist(grp["temperature_c"].dropna(), bins=20, alpha=0.55, label=room)
        axes[1].hist(grp["humidity_pct"].dropna(), bins=20, alpha=0.55, label=room)
    axes[0].set_title("Distribuição de Temperatura (°C)")
    axes[0].set_xlabel("°C")
    axes[0].legend()
    axes[1].set_title("Distribuição de Humidade (%)")
    axes[1].set_xlabel("%")
    axes[1].legend()
    plt.tight_layout()
    plt.savefig(out_dir / "distributions_temp_humidity.png", dpi=150)
    plt.close()

    # Gráfico 2: Evolução temporal de Temperatura e CO2 por sala
    fig, axes = plt.subplots(2, 1, figsize=(12, 7), sharex=True)
    for room, grp in df.groupby("room"):
        axes[0].plot(grp["_time"], grp["temperature_c"], label=room)
        axes[1].plot(grp["_time"], grp["co2_ppm"], label=room)
    axes[0].set_ylabel("Temperatura (°C)")
    axes[0].set_title("Variação Temporal por Sala")
    axes[0].legend()
    axes[1].set_ylabel("CO2 (ppm)")
    axes[1].set_xlabel("Tempo")
    axes[1].legend()
    plt.tight_layout()
    plt.savefig(out_dir / "time_series_rooms.png", dpi=150)
    plt.close()

    print(f"\n✅ Resultados e gráficos guardados em '{out_dir}/'.")


if __name__ == "__main__":
    run_analysis()