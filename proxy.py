from flask import Flask, request, Response
import requests
import paho.mqtt.client as mqtt
import logging
import os

# --- KONFIGURACJA ---
CAMERA_IP = "192.168.1.103"    # Prawdziwy adres kamery VIGI
CAMERA_PORT = 2020             # Prawdziwy port ONVIF kamery
PROXY_IP = "192.168.1.102"     # Adres Twojego Ubuntu (Proxy)
PROXY_PORT = 2021              # Port tego skryptu Proxy
MQTT_BROKER = "192.168.1.102"   # Adres brokera Mosquitto
MQTT_PORT = 1883
MQTT_TOPIC = "kamery/vigi_camera_1/ptz/ruch"

# --- LOGOWANIE ---
os.makedirs("logs", exist_ok=True)
logger = logging.getLogger("OnvifProxy")
logger.setLevel(logging.INFO)
formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')

file_handler = logging.FileHandler("logs/proxy.log")
file_handler.setFormatter(formatter)
logger.addHandler(file_handler)

stream_handler = logging.StreamHandler()
stream_handler.setFormatter(formatter)
logger.addHandler(stream_handler)

app = Flask(__name__)
logging.getLogger('werkzeug').setLevel(logging.ERROR) 

# --- MQTT KLIENT ---
mqtt_client = mqtt.Client()
try:
    mqtt_client.connect(MQTT_BROKER, MQTT_PORT, 60)
    mqtt_client.loop_start()
    logger.info(f"Połączono z MQTT na {MQTT_BROKER}!")
except Exception as e:
    logger.error(f"Błąd połączenia z MQTT: {e}")

@app.route('/<path:path>', methods=['GET', 'POST'])
def proxy(path):
    # 1. Przechwytywanie komend POST (PTZ)
    if request.method == 'POST':
        try:
            mqtt_client.publish(MQTT_TOPIC, "RUCH", qos=0)
            logger.info("Wykryto komendę PTZ z Frigate! Wysłano flagę 'RUCH' na MQTT.")
        except Exception as e:
            logger.error(f"Błąd publikacji na MQTT: {e}")

    # 2. Przekazanie żądania do prawdziwej kamery
    url = f"http://{CAMERA_IP}:{CAMERA_PORT}/{path}"
    headers = {key: value for (key, value) in request.headers if key.lower() != 'host'}

    try:
        resp = requests.request(
            method=request.method,
            url=url,
            headers=headers,
            data=request.get_data(),
            verify=False,
            timeout=5
        )
    except requests.exceptions.RequestException as e:
        logger.error(f"Błąd komunikacji z kamerą: {e}")
        return Response("Błąd komunikacji z kamerą", status=502)

    # 3. OSZUSTWO ONVIF: Podmieniamy w locie prawdziwy adres kamery na adres Proxy
    # Dzięki temu Frigate pomyśli, że usługi PTZ są na porcie 2021 i nie ominie nas
    old_target = f"{CAMERA_IP}:{CAMERA_PORT}".encode('utf-8')
    new_target = f"{PROXY_IP}:{PROXY_PORT}".encode('utf-8')
    modified_content = resp.content.replace(old_target, new_target)

    # Zwrócenie zmodyfikowanej odpowiedzi do Frigate
    excluded_headers = ['content-encoding', 'content-length', 'transfer-encoding', 'connection']
    resp_headers = [(name, value) for (name, value) in resp.raw.headers.items()
                    if name.lower() not in excluded_headers]

    return Response(modified_content, resp.status_code, resp_headers)

if __name__ == '__main__':
    logger.info(f"ONVIF Proxy wystartowało i nasłuchuje na {PROXY_IP}:{PROXY_PORT}...")
    app.run(host='0.0.0.0', port=PROXY_PORT)