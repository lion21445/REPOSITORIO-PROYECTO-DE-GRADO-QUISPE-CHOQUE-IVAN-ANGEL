#include <SPI.h>
#include <MD_Parola.h>
#include <MD_MAX72XX.h>

// =====================================================
// MATRIZ LED — 4 modulos (izquierda a derecha: 3,2,1,0)
//
// ZONA_MENSAJE  = modulos 0,1  (izquierda, 16 cols) → texto rotativo
// ZONA_CONTADOR = modulos 2,3  (derecha,   16 cols) → numero fijo
// =====================================================

#define HARDWARE_TYPE MD_MAX72XX::FC16_HW
#define MAX_DEVICES   4
#define CS_PIN        PA4

#define ZONA_MENSAJE  0
#define ZONA_CONTADOR 1

MD_Parola display = MD_Parola(HARDWARE_TYPE, CS_PIN, MAX_DEVICES);

// =====================================================
// SEMAFOROS
// =====================================================

#define S1_ROJO     PB0
#define S1_AMARILLO PB1
#define S1_VERDE    PB5
#define S2_ROJO     PB6
#define S2_AMARILLO PB7
#define S2_VERDE    PB8
#define S3_ROJO     PB9
#define S3_AMARILLO PA8
#define S3_VERDE    PA11

// =====================================================
// VARIABLES
// =====================================================

String faseVerde      = "AVENIDA";
int    tiempoRestante = 0;
bool   enAmarillo     = false;
bool   enRojo         = true;
bool   hayInvasion    = false;

unsigned long ultimoSegundo = 0;
char bufContador[8];

const char* MSG_INVASION = "! RESPETE EL PASO PEATONAL !";

// =====================================================
// SEMAFOROS FISICOS
// =====================================================

void apagarTodo()
{
  digitalWrite(S1_ROJO,HIGH); digitalWrite(S1_AMARILLO,LOW); digitalWrite(S1_VERDE,LOW);
  // apagar todo realmente
  digitalWrite(S1_ROJO,LOW); digitalWrite(S1_AMARILLO,LOW); digitalWrite(S1_VERDE,LOW);
  digitalWrite(S2_ROJO,LOW); digitalWrite(S2_AMARILLO,LOW); digitalWrite(S2_VERDE,LOW);
  digitalWrite(S3_ROJO,LOW); digitalWrite(S3_AMARILLO,LOW); digitalWrite(S3_VERDE,LOW);
}

void setTodoRojo()
{
  apagarTodo();
  digitalWrite(S1_ROJO,HIGH); digitalWrite(S2_ROJO,HIGH); digitalWrite(S3_ROJO,HIGH);
}

void setAvenidaVerde()
{
  apagarTodo();
  digitalWrite(S1_VERDE,HIGH); digitalWrite(S2_VERDE,HIGH); digitalWrite(S3_ROJO,HIGH);
}

void setCalleVerde()
{
  apagarTodo();
  digitalWrite(S1_ROJO,HIGH); digitalWrite(S2_ROJO,HIGH); digitalWrite(S3_VERDE,HIGH);
}

void setAvenidaAmarillo()
{
  apagarTodo();
  digitalWrite(S1_AMARILLO,HIGH); digitalWrite(S2_AMARILLO,HIGH); digitalWrite(S3_ROJO,HIGH);
}

void setCalleAmarillo()
{
  apagarTodo();
  digitalWrite(S1_ROJO,HIGH); digitalWrite(S2_ROJO,HIGH); digitalWrite(S3_AMARILLO,HIGH);
}

// =====================================================
// DISPLAY
// =====================================================

void mostrarContador()
{
  if (tiempoRestante > 0)
    sprintf(bufContador, "%d", tiempoRestante);
  else
    sprintf(bufContador, "--");

  display.displayZoneText(ZONA_CONTADOR,
    bufContador, PA_CENTER, 0, 0,
    PA_PRINT, PA_NO_EFFECT);
  display.displayReset(ZONA_CONTADOR);
}

void activarInvasion()
{
  display.displayZoneText(ZONA_MENSAJE,
    MSG_INVASION,
    PA_LEFT, 40, 0,
    PA_SCROLL_LEFT, PA_SCROLL_LEFT);
  display.displayReset(ZONA_MENSAJE);
}

void limpiarMensaje()
{
  display.displayZoneText(ZONA_MENSAJE,
    " ", PA_LEFT, 0, 0,
    PA_PRINT, PA_NO_EFFECT);
  display.displayReset(ZONA_MENSAJE);
}

// =====================================================
// COMANDOS
// =====================================================

void procesarComando(String cmd)
{
  cmd.trim();
  if (cmd.length() == 0) return;
  Serial.println("CMD: " + cmd);

  // VERDE:AVENIDA:30
  if (cmd.startsWith("VERDE:"))
  {
    hayInvasion  = false;
    enAmarillo   = false;
    enRojo       = false;

    String resto = cmd.substring(6);
    int    sep   = resto.indexOf(':');
    faseVerde    = resto.substring(0, sep);
    int tiempo   = resto.substring(sep + 1).toInt();
    tiempoRestante = tiempo;

    if (faseVerde == "AVENIDA")
    {
      setAvenidaVerde();
      Serial.println("AVENIDA VERDE " + String(tiempo) + "s");
    }
    else
    {
      setCalleVerde();
      Serial.println("CALLE VERDE " + String(tiempo) + "s");
    }

    limpiarMensaje();
    mostrarContador();
  }

  // INVASION:cualquier_paso
  else if (cmd.startsWith("INVASION:"))
  {
    if (!hayInvasion && !enAmarillo)
    {
      hayInvasion = true;
      Serial.println("INVASION DETECTADA");
      activarInvasion();
    }
  }
}

// =====================================================
// SETUP
// =====================================================

void setup()
{
  pinMode(PC13, OUTPUT);
  Serial.begin(9600);
  delay(1000);
  Serial.println("=== STM32 SEMAFORO LOAYZA v2 ===");

  pinMode(S1_ROJO,OUTPUT); pinMode(S1_AMARILLO,OUTPUT); pinMode(S1_VERDE,OUTPUT);
  pinMode(S2_ROJO,OUTPUT); pinMode(S2_AMARILLO,OUTPUT); pinMode(S2_VERDE,OUTPUT);
  pinMode(S3_ROJO,OUTPUT); pinMode(S3_AMARILLO,OUTPUT); pinMode(S3_VERDE,OUTPUT);

  // 2 zonas
  // ZONA_MENSAJE  (0) = modulos 0 y 1 (izquierda)
  // ZONA_CONTADOR (1) = modulos 2 y 3 (derecha)
  display.begin(2);
  display.setIntensity(2);
  display.displayClear();
  display.setZone(ZONA_MENSAJE,  0, 1);
  display.setZone(ZONA_CONTADOR, 2, 3);

  setTodoRojo();
  limpiarMensaje();

  display.displayZoneText(ZONA_CONTADOR,
    "OK", PA_CENTER, 0, 0,
    PA_PRINT, PA_NO_EFFECT);
  display.displayReset(ZONA_CONTADOR);

  Serial.println("Esperando comandos...");
  ultimoSegundo = millis();
}

// =====================================================
// LOOP
// =====================================================

void loop()
{
  // Animacion — debe correr siempre sin bloquear
  if (display.displayAnimate())
  {
    if (hayInvasion)
    {
      // Reiniciar scroll continuo
      display.displayReset(ZONA_MENSAJE);
    }
  }

  // Serial
  if (Serial.available())
  {
    String cmd = Serial.readStringUntil('\n');
    procesarComando(cmd);
  }

  // Temporizador 1 segundo
  if (millis() - ultimoSegundo >= 1000)
  {
    ultimoSegundo = millis();
    digitalWrite(PC13, !digitalRead(PC13));

    if (tiempoRestante > 0)
    {
      tiempoRestante--;

      // Llego a 0 → activar amarillo EXTRA
      if (tiempoRestante == 0 && !enAmarillo)
      {
        enAmarillo     = true;
        tiempoRestante = 2;

        // Limpiar invasion al cambiar a amarillo
        hayInvasion = false;
        limpiarMensaje();

        if (faseVerde == "AVENIDA")
        {
          setAvenidaAmarillo();
          Serial.println("AMARILLO AVENIDA 2s extra");
        }
        else
        {
          setCalleAmarillo();
          Serial.println("AMARILLO CALLE 2s extra");
        }
        mostrarContador();
      }
      // Amarillo termino → todo rojo
      else if (tiempoRestante == 0 && enAmarillo)
      {
        enAmarillo = false;
        enRojo     = true;
        hayInvasion = false;
        setTodoRojo();
        limpiarMensaje();
        Serial.println("TODO ROJO");
        sprintf(bufContador, "--");
        display.displayZoneText(ZONA_CONTADOR,
          bufContador, PA_CENTER, 0, 0,
          PA_PRINT, PA_NO_EFFECT);
        display.displayReset(ZONA_CONTADOR);
      }
      else
      {
        mostrarContador();
      }

      Serial.print("T:"); Serial.print(tiempoRestante);
      Serial.print("s "); Serial.print(faseVerde);
      if (enAmarillo)  Serial.print(" [AMA]");
      if (hayInvasion) Serial.print(" [INV]");
      Serial.println();
    }
  }
}
