# Autores: Eduardo Fino (2025256902), Nicolas Zuza (2025100986)
# Testes de validação: injeta leituras controladas na sala "teste" e verifica
# as decisões do gateway (ordens publicadas em <group>/<building>/teste/hvac).
# Requisitos: gateway.py e hvac.py em execução.
# Uso:  python test_injector.py hvac     -> T4: prioridades e histerese
#       python test_injector.py limpeza  -> T2: payloads inválidos (ver consola do gateway)
#       python test_injector.py anomalia -> T3: fronteiras de is_anomaly (ver InfluxDB)
#       python test_injector.py custo [minutos] -> T5: mantém T=26 °C (cool) durante N min (default 3);
#       python test_injector.py alerta [minutos] -> força T > 25,5 °C e CO2 > 950 ppm durante N min (default 2) para disparar alertas no Grafana.
import json, sys, time
import paho.mqtt.client as mqtt
from influx_client import load_settings

s = load_settings(); m = s["mqtt"]
T = f"{s['group_id']}/{s['building']}/teste"
BASE = dict(device_id="teste-Device01", room="teste", timestamp="2026-12-02T09:00:00Z",
            temperature_c=22.0, humidity_pct=50.0, co2_ppm=500.0, light_lux=100.0,
            voc_ppb=100.0, occupancy_simulated=0)
last = {"action": None}

def on_message(c, u, msg):
    try: last["action"] = json.loads(msg.payload)["action"]
    except Exception: pass

cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="dei-iot-test-injector")
cli.on_message = on_message
cli.connect(m["broker"], m["port"], m.get("keepalive", 60))
cli.subscribe(f"{T}/hvac", qos=1); cli.loop_start()

def send(raw=None, drop=None, wait=2.0, **kw):
    p = {**BASE, **kw}
    if drop: p.pop(drop)
    last["action"] = None
    cli.publish(T, raw if raw is not None else json.dumps(p), qos=1).wait_for_publish()
    time.sleep(wait)
    return last["action"]

mode = sys.argv[1] if len(sys.argv) > 1 else "hvac"
if mode == "hvac":
    casos = [  # (descrição, kwargs, ação esperada)
        ("T=26,0 -> arrefece", dict(temperature_c=26.0), "cool"),
        ("T=24,0 mantém cool (histerese)", dict(temperature_c=24.0), "cool"),
        ("T=22,9 desliga", dict(temperature_c=22.9), "off"),
        ("T=17,0 aquece", dict(temperature_c=17.0), "heat"),
        ("T=19,0 mantém heat (histerese)", dict(temperature_c=19.0), "heat"),
        ("T=20,6 desliga", dict(temperature_c=20.6), "off"),
        ("CO2=1000 ventila", dict(co2_ppm=1000.0), "ventilation"),
        ("CO2=700 mantém ventilation", dict(co2_ppm=700.0), "ventilation"),
        ("CO2=600 desliga", dict(co2_ppm=600.0), "off"),
        ("CO2=1000 e T=26: prioridade ao ar", dict(co2_ppm=1000.0, temperature_c=26.0), "ventilation"),
        ("tudo normal desliga", dict(), "off"),
        ("H=75 ventila", dict(humidity_pct=75.0), "ventilation"),
        ("H=60 mantém ventilation", dict(humidity_pct=60.0), "ventilation"),
        ("H=50 desliga", dict(), "off"),
    ]
    ok = 0
    for d, kw, esp in casos:
        got = send(**kw)
        r = "OK " if got == esp else "ERRO"
        ok += got == esp
        print(f"{r} | {d:38s} | esperado={esp:11s} obtido={got}")
    print(f"\n{ok}/{len(casos)} casos corretos")
elif mode == "limpeza":
    for d, kw in [("T=80 °C", dict(temperature_c=80.0)), ("CO2=100 ppm", dict(co2_ppm=100.0)),
                  ("H=120 %", dict(humidity_pct=120.0)), ("luz=-5", dict(light_lux=-5.0)),
                  ("sem campo voc_ppb", dict(drop="voc_ppb")), ("voc_ppb=null", dict(voc_ppb=None)),
                  ("texto em vez de número", dict(temperature_c="abc"))]:
        print("enviado:", d); send(**kw, wait=1)
    print("enviado: JSON inválido"); send(raw="{isto nao e json", wait=1)
    print("\nVer na consola do gateway: 8 avisos 'descartada' / 'JSON inválido'. Nada deve aparecer no InfluxDB.")
elif mode == "anomalia":
    for d, kw, esp in [("T=28,9", dict(temperature_c=28.9), 0), ("T=29,1", dict(temperature_c=29.1), 1),
                       ("T=11,9", dict(temperature_c=11.9), 1), ("CO2=1299", dict(co2_ppm=1299.0), 0),
                       ("CO2=1301", dict(co2_ppm=1301.0), 1), ("VOC=499", dict(voc_ppb=499.0), 0),
                       ("VOC=501", dict(voc_ppb=501.0), 1)]:
        send(**kw, wait=1); print(f"enviado {d:10s} -> is_anomaly esperado = {esp}")
    print("\nConferir na consola do gateway (🚨ANOMALIA) e no InfluxDB (room == 'teste').")
elif mode == "custo":
    mins = float(sys.argv[2]) if len(sys.argv) > 2 else 3.0
    fim = time.time() + mins * 60
    print(f"A manter 'teste' a 26 °C durante {mins} min (uma leitura a cada 5 s)...")
    while time.time() < fim:
        send(temperature_c=26.0, wait=5.0)
    send(temperature_c=22.0, wait=2.0)   # desliga o HVAC
    print(f"Fim. Custo esperado = {mins * 0.01:.4f} EUR (0,01 EUR/min); conferir cost_eur no Grafana/InfluxDB.")
elif mode == "alerta":
    mins = float(sys.argv[2]) if len(sys.argv) > 2 else 2.0
    fim = time.time() + mins * 60
    print(f"A injetar T=28,0 °C e CO2=1200 ppm em 'teste' durante {mins} min...")
    while time.time() < fim:
        send(temperature_c=28.0, co2_ppm=1200.0, wait=5.0)
    print("Fim. Conferir estado Firing.")
cli.loop_stop(); cli.disconnect()
