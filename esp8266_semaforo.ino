#include <ESP8266WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>

// =====================================================
// CONFIGURACION WIFI
// =====================================================

const char* SSID     = "TU_WIFI";
const char* PASSWORD = "TU_PASSWORD";

// =====================================================
// CONFIGURACION MQTT
// =====================================================

const char* BROKER = "broker.hivemq.com";

const int PORT = 1883;

const char* CLIENT_ID = "ESP8266_Semaforo_Loayza";

// TOPIC DECISION IA
const char* TOPIC_DECISION =
"quispe_ivan/semaforo/interseccion2/decision";

// TOPIC INVASION PEATON
const char* TOPIC_INVASION =
"quispe_ivan/semaforo/interseccion2/invasion";

// =====================================================
// OBJETOS
// =====================================================

WiFiClient espClient;

PubSubClient mqtt(espClient);

// =====================================================
// CONECTAR WIFI
// =====================================================

void conectarWiFi()
{
  Serial.println();
  Serial.println("Conectando WiFi...");

  WiFi.begin(SSID, PASSWORD);

  while (WiFi.status() != WL_CONNECTED)
  {
    delay(500);

    Serial.print(".");
  }

  Serial.println();
  Serial.println("WiFi conectado!");

  Serial.print("IP: ");

  Serial.println(WiFi.localIP());
}

// =====================================================
// CALLBACK MQTT
// Recibe mensajes y los reenvía al STM32 por Serial
// =====================================================

void callback(char* topic,
              byte* payload,
              unsigned int length)
{
  // ===============================================
  // CONVERTIR PAYLOAD A STRING
  // ===============================================

  String mensaje = "";

  for (unsigned int i = 0; i < length; i++)
  {
    mensaje += (char)payload[i];
  }

  Serial.println();
  Serial.println("================================");
  Serial.println("TOPIC MQTT:");
  Serial.println(topic);
  Serial.println("PAYLOAD:");
  Serial.println(mensaje);

  // ===============================================
  // DECODIFICAR JSON
  // ===============================================

  StaticJsonDocument<512> doc;

  DeserializationError error =
  deserializeJson(doc, mensaje);

  if (error)
  {
    Serial.println("ERROR JSON");
    return;
  }

  // ===============================================
  // TOPIC DECISION
  // Formato enviado al STM32: VERDE:AVENIDA:20
  // ===============================================

  if (String(topic).indexOf("decision") >= 0)
  {
    String fase_verde =
    doc["fase_verde"].as<String>();

    int tiempo =
    doc["tiempo_verde_seg"].as<int>();

    String tipo =
    doc["tipo"].as<String>();

    Serial.println("FASE VERDE: " + fase_verde);
    Serial.println("TIEMPO: " + String(tiempo));
    Serial.println("TIPO: " + tipo);

    // Enviar comando al STM32 por Serial
    if (fase_verde == "FASE_AVENIDA")
    {
      Serial.println("VERDE:AVENIDA:" + String(tiempo));
    }
    else
    {
      Serial.println("VERDE:CALLE:" + String(tiempo));
    }
  }

  // ===============================================
  // TOPIC INVASION
  // Solo activa advertencia en pantalla si es
  // Calle Loayza (interseccion 2) en ROJO
  // Formato enviado al STM32: INVASION:paso
  // ===============================================

  if (String(topic).indexOf("invasion") >= 0)
  {
    String paso =
    doc["paso_invadido"].as<String>();

    String fase_verde =
    doc["fase_verde"].as<String>();

    Serial.println("INVASION: " + paso);
    Serial.println("FASE VERDE: " + fase_verde);

    // Solo activar pantalla si es el paso de la
    // Calle Loayza estando la avenida en verde
    // (calle en rojo = conductor debe detenerse)
    if (paso.indexOf("Loayza") >= 0 &&
        fase_verde == "FASE_AVENIDA")
    {
      Serial.println("INVASION:" + paso);
    }
  }
}

// =====================================================
// CONECTAR MQTT
// =====================================================

void conectarMQTT()
{
  while (!mqtt.connected())
  {
    Serial.print("Conectando MQTT...");

    if (mqtt.connect(CLIENT_ID))
    {
      Serial.println("OK");

      mqtt.subscribe(TOPIC_DECISION);
      mqtt.subscribe(TOPIC_INVASION);

      Serial.println("Suscrito a topics MQTT");
    }
    else
    {
      Serial.print("ERROR MQTT: ");
      Serial.println(mqtt.state());
      delay(3000);
    }
  }
}

// =====================================================
// SETUP
// =====================================================

void setup()
{
  Serial.begin(9600);
  delay(1000);

  Serial.println();
  Serial.println("=== ESP8266 SEMAFORO LOAYZA ===");

  conectarWiFi();

  mqtt.setServer(BROKER, PORT);
  mqtt.setCallback(callback);
  mqtt.setBufferSize(512);

  conectarMQTT();

  Serial.println("Sistema listo");
}

// =====================================================
// LOOP
// =====================================================

void loop()
{
  // Reconexion WiFi
  if (WiFi.status() != WL_CONNECTED)
  {
    Serial.println("WiFi perdido");
    conectarWiFi();
  }

  // Reconexion MQTT
  if (!mqtt.connected())
  {
    conectarMQTT();
  }

  // MQTT loop — mantiene la conexion activa
  mqtt.loop();
}
