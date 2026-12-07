/*
 * esclava_int2.ino — Esclava de intersección: RELÉS + lámparas de 12 V + BUS DE CABEZAS
 * Recibe el plan de la Raspberry por RS-485 (MAX485 #1) y ejecuta las fases.
 * Envía a los nodos de cabeza (contador + muñeco) el color y los segundos de cada
 * acceso por el segundo RS-485 (MAX485 #2, bus de cabezas, 38400 bps).
 *
 * Fases: AVENIDA (Norte + Sur) -> CALLE (Este + Oeste). Cada acceso: verde -> amarillo 2 s -> rojo.
 * Si no llega ningún plan, a los 8 s arranca solo con un plan fijo de 30 s (modo autónomo).
 * Si deja de llegar el plan, repite el último (los semáforos nunca se quedan sin control).
 *
 * RELÉS (módulos activos en BAJO):
 *   ROJO  -> contacto NC  (relé suelto = rojo encendido: a prueba de fallas)
 *   AMARILLO / VERDE -> contacto NO
 *                  ROJO   AMARILLO  VERDE
 *   Norte           PB0    PB1       PA4     <- las 3 lámparas reales de 12 V
 *   Sur             PA5    PB12      PB13
 *   Este            PB14   PB15      PA8
 *   Oeste           PB5    PB6       PB7
 *
 * RS-485 bus de gabinete (MAX485 #1): DI -> PA2, RO -> PA3, DE+RE -> PA1, VCC 3.3V
 * RS-485 bus de cabezas  (MAX485 #2): DI -> PB10, RO -> PB11, DE+RE -> PA6, VCC 3.3V
 * Dirección: jumpers PA0 / PB9 / PB8 a GND (ninguno = 1, hasta 8)
 *
 * Trama a los nodos (cada 250 ms, una por acceso):
 *   0x7E | 0x21+acceso | 0x10 | 4 | color | segVeh | peaton | segPeaton | CRC16
 *   color 'R','A','V'; peaton 'C' camina, 'P' parado, 'X' apagado; 255 = sin número
 *   Peatón de la cabeza de un acceso: es el OPUESTO del foco de ese acceso.
 *   Foco verde/amarillo -> PARADO; foco rojo -> CAMINA (el nodo parpadea los
 *   últimos 5 s antes de que el foco vuelva a verde).
 * Monitor serie: PA9/PA10 a 115200
 *
 * Compila con el núcleo "STM32F1" (Roger Clark / libmaple) y con el oficial.
 * Copiar logica_fases.h en la misma carpeta que este archivo.
 */
#include <Arduino.h>
#include <stdio.h>
#include "logica_fases.h"
using namespace fases;

#if defined(ARDUINO_ARCH_STM32F1)            // núcleo libmaple
  #include <libmaple/iwdg.h>
  #define Bus Serial2                        // USART2: PA2 TX, PA3 RX
  #define Cabezas Serial3                    // USART3: PB10 TX, PB11 RX
  #define WDT_INICIAR()  iwdg_init(IWDG_PRE_256, 1250)   // ~8 s
  #define WDT_RECARGAR() iwdg_feed()
#else                                        // núcleo oficial
  #include <IWatchdog.h>
  HardwareSerial Bus(PA3, PA2);
  HardwareSerial Cabezas(PB11, PB10);
  #define WDT_INICIAR()  IWatchdog.begin(8000000)
  #define WDT_RECARGAR() IWatchdog.reload()
#endif
#define LOG(...) do { char _b[160]; snprintf(_b, sizeof(_b), __VA_ARGS__); Serial.print(_b); } while (0)

// ---------------- Pines ----------------
const uint32_t PIN_R[4] = { PB0,  PA5,  PB14, PB5 };
const uint32_t PIN_A[4] = { PB1,  PB12, PB15, PB6 };
const uint32_t PIN_V[4] = { PA4,  PB13, PA8,  PB7 };
#define PIN_DE    PA1
#define PIN_DIR1  PA0
#define PIN_DIR2  PB9
#define PIN_DIR3  PB8
#define PIN_DE_CAB PA6
#define LED_PLACA PC13

const uint32_t BAUDIOS = 115200;
const uint32_t BAUDIOS_CAB = 38400;
const uint8_t  CMD_CABEZA = 0x10;
const uint8_t  DIR_CABEZA0 = 0x21;          // 0x21 Norte, 0x22 Sur, 0x23 Este, 0x24 Oeste
const unsigned long PERIODO_CAB = 250;      // ms entre envíos a los nodos
const uint8_t  SIN_NUMERO = 255;

// Va arriba, antes de cualquier función: el IDE de Arduino inserta los prototipos
// de las funciones antes de la primera función y el tipo ya tiene que existir.
struct InfoCabeza { char color; uint8_t segVeh; char peaton; uint8_t segPea; };
const uint8_t  BYTE_INICIO = 0x7E;
const char*    NOMBRE[4] = { "NORTE", "SUR", "ESTE", "OESTE" };
const char     LETRA[3]  = { 'R', 'A', 'V' };

// Plan por defecto (modo autónomo sin Raspberry): 30 s Norte, Sur y Este; Oeste sin tránsito
const Plan PLAN_DEFECTO = { 0, 'F', { 30, 30, 30, 0 } };
// 2 s de amarillo, sin todo-rojo, 3 s de rojo al encender, 5 s esperando plan antes de seguir solo
const int T_AMARILLO_S = 2;
Controlador ctrl(T_AMARILLO_S, 0, 3000, 5000, PLAN_DEFECTO);

uint8_t miDireccion = 1;
Luz aplicadas[4] = { AMARILLO, AMARILLO, AMARILLO, AMARILLO };
unsigned long planesRecibidos = 0;

// ---------------- Relés ----------------
void rele(uint32_t pin, bool activar) { digitalWrite(pin, activar ? LOW : HIGH); }

void aplicarLuces() {
  for (int a = 0; a < 4; a++) {
    Luz l = ctrl.luz(a);
    if (l == aplicadas[a]) continue;
    // Primero apagar lo que corresponde, luego encender
    rele(PIN_V[a], l == VERDE);
    rele(PIN_A[a], l == AMARILLO);
    rele(PIN_R[a], l != ROJO);          // NC: relé activado = rojo APAGADO
    aplicadas[a] = l;
    LOG("%-5s -> %c\n", NOMBRE[a], LETRA[l]);
  }
}

// ---------------- RS-485 ----------------
uint16_t crc16Modbus(const uint8_t* d, size_t n) {
  uint16_t crc = 0xFFFF;
  for (size_t i = 0; i < n; i++) {
    crc ^= d[i];
    for (int b = 0; b < 8; b++) crc = (crc & 1) ? (crc >> 1) ^ 0xA001 : crc >> 1;
  }
  return crc;
}

void responder(uint8_t cmd, const uint8_t* datos, uint8_t n) {
  uint8_t t[4 + 32 + 2];
  t[0] = BYTE_INICIO; t[1] = miDireccion; t[2] = cmd; t[3] = n;
  if (n) memcpy(t + 4, datos, n);
  uint16_t crc = crc16Modbus(t, 4 + n);
  t[4 + n] = crc & 0xFF;
  t[5 + n] = crc >> 8;
  delay(25);                            // la Pi Zero tarda en volver a escuchar
  digitalWrite(PIN_DE, HIGH);
  Bus.write(t, 6 + n);
  Bus.flush();
  delayMicroseconds(100);
  digitalWrite(PIN_DE, LOW);
}

int acotar(int t) { if (t == 0) return 0; if (t < 10) return 10; if (t > 90) return 90; return t; }

void procesar(uint8_t dir, uint8_t cmd, const uint8_t* d, uint8_t n) {
  if (dir != miDireccion && dir != 0xFF) return;
  digitalWrite(LED_PLACA, !digitalRead(LED_PLACA));

  if (cmd == 0x01 && n == 7) {                         // PLAN
    char modo = (char)d[2];
    if (modo != 'A' && modo != 'F' && modo != 'V') return;
    Plan p;
    p.ciclo = d[0] | (d[1] << 8);
    p.modo  = modo;
    for (int i = 0; i < 4; i++) p.t[i] = acotar(d[3 + i]);
    planesRecibidos++;
    LOG("PLAN ciclo %ld: N=%d S=%d E=%d O=%d (%s)\n", p.ciclo, p.t[0], p.t[1], p.t[2], p.t[3],
        ctrl.estado() == EN_FASE ? "se aplica al terminar el ciclo" : "se aplica ya");
    ctrl.recibirPlan(p, millis());
    if (dir != 0xFF) responder(0x81, nullptr, 0);

  } else if (cmd == 0x02) {                            // ESTADO
    unsigned long ahora = millis();
    uint8_t r[11];
    long c = ctrl.plan().ciclo;
    r[0] = c & 0xFF; r[1] = (c >> 8) & 0xFF;
    for (int a = 0; a < 4; a++) {
      r[2 + a] = LETRA[ctrl.luz(a)];
      int s = ctrl.restanteS(a, ahora);
      r[6 + a] = s > 255 ? 255 : s;
    }
    r[10] = (ctrl.autonomo() ? 0x01 : 0) | (ctrl.hayPendiente() ? 0x02 : 0);
    if (dir != 0xFF) responder(0x82, r, sizeof(r));
  }
}

void leerBus() {
  static uint8_t buf[4 + 255 + 2];
  static uint16_t pos = 0;
  static unsigned long ultimo = 0;
  if (pos > 0 && millis() - ultimo > 20) pos = 0;
  while (Bus.available()) {
    uint8_t b = Bus.read();
    ultimo = millis();
    if (pos == 0 && b != BYTE_INICIO) continue;
    buf[pos++] = b;
    if (pos >= 4) {
      uint16_t total = 4 + buf[3] + 2;
      if (pos == total) {
        uint16_t crc = buf[total - 2] | (buf[total - 1] << 8);
        if (crc16Modbus(buf, total - 2) == crc) procesar(buf[1], buf[2], buf + 4, buf[3]);
        pos = 0;
      }
    }
  }
}

// ---------------- Bus de cabezas ----------------
uint8_t sat(int v) { return v < 0 ? 0 : (v > 254 ? 254 : v); }

InfoCabeza calcularCabeza(int a, unsigned long ahora) {
  InfoCabeza c = { LETRA[ctrl.luz(a)], SIN_NUMERO, 'P', SIN_NUMERO };
  if (ctrl.plan().t[a] == 0) {                       // acceso deshabilitado
    c.color = 'R'; c.peaton = 'X';
    return c;
  }
  Estado e = ctrl.estado();
  if (e == AVENIDA_FIJA) {                           // modo V: sin cuenta regresiva
    c.peaton = (ctrl.luz(a) == ROJO) ? 'C' : 'P';
    return c;
  }
  if (e != EN_FASE) return c;                        // rojo de seguridad / esperando plan

  // El muñeco es el OPUESTO del foco de su acceso:
  //   foco verde/amarillo -> muñeco PARADO, cuenta hasta que el foco pase a rojo
  //   foco rojo           -> muñeco CAMINA, cuenta hasta que el foco vuelva a verde
  int rf = ctrl.restanteFaseS(ahora);
  Luz l = ctrl.luz(a);
  if (l != ROJO) {
    int r = ctrl.restanteS(a, ahora);                // lo que le queda al verde (o al amarillo)
    c.peaton = 'P';
    c.segVeh = sat(r);
    c.segPea = sat(l == VERDE ? r + T_AMARILLO_S : r);
  } else {
    int hastaVerde = (ctrl.fase() == FASE_DE_ACCESO[a])
                     ? rf + ctrl.duracionFaseS(1 - ctrl.fase())   // terminó antes que el otro acceso
                     : rf;                                         // corre la fase contraria
    c.peaton = 'C';
    c.segVeh = sat(hastaVerde);
    c.segPea = sat(hastaVerde);
  }
  return c;
}

void enviarCabeza(uint8_t dir, const InfoCabeza& c) {
  uint8_t t[10];
  t[0] = BYTE_INICIO; t[1] = dir; t[2] = CMD_CABEZA; t[3] = 4;
  t[4] = c.color; t[5] = c.segVeh; t[6] = c.peaton; t[7] = c.segPea;
  uint16_t crc = crc16Modbus(t, 8);
  t[8] = crc & 0xFF;
  t[9] = crc >> 8;
  digitalWrite(PIN_DE_CAB, HIGH);
  Cabezas.write(t, sizeof(t));
  Cabezas.flush();
  delayMicroseconds(300);                            // último bit fuera (38400 bps)
  digitalWrite(PIN_DE_CAB, LOW);
}

InfoCabeza ultimaCab[4];

void actualizarCabezas(unsigned long ahora) {
  static unsigned long t = 0;
  if (ahora - t < PERIODO_CAB) return;
  t = ahora;
  for (int a = 0; a < 4; a++) {
    ultimaCab[a] = calcularCabeza(a, ahora);
    enviarCabeza(DIR_CABEZA0 + a, ultimaCab[a]);
  }
}

void textoSeg(char* b, uint8_t s) { if (s == SIN_NUMERO) strcpy(b, "--"); else snprintf(b, 4, "%u", s); }

// ---------------- Setup / loop ----------------
void setup() {
  // Relés SUELTOS desde el primer instante: solo rojos encendidos (NC)
  for (int a = 0; a < 4; a++) {
    uint32_t p[3] = { PIN_R[a], PIN_A[a], PIN_V[a] };
    for (int k = 0; k < 3; k++) { digitalWrite(p[k], HIGH); pinMode(p[k], OUTPUT); digitalWrite(p[k], HIGH); }
  }
  pinMode(PIN_DE, OUTPUT);  digitalWrite(PIN_DE, LOW);
  pinMode(PIN_DE_CAB, OUTPUT);  digitalWrite(PIN_DE_CAB, LOW);
  pinMode(LED_PLACA, OUTPUT);
  pinMode(PIN_DIR1, INPUT_PULLUP);
  pinMode(PIN_DIR2, INPUT_PULLUP);
  pinMode(PIN_DIR3, INPUT_PULLUP);
  delay(5);
  miDireccion = 1 + (digitalRead(PIN_DIR1) == LOW ? 1 : 0) + (digitalRead(PIN_DIR2) == LOW ? 2 : 0)
                  + (digitalRead(PIN_DIR3) == LOW ? 4 : 0);

  Serial.begin(115200);
  Bus.begin(BAUDIOS);
  Cabezas.begin(BAUDIOS_CAB);
  delay(300);
  LOG("\n=== ESCLAVA Int. 2 (relés + bus de cabezas) — dirección %u ===\n", miDireccion);
  LOG("Rojo de seguridad 3 s; sin plan, arranca sola a los 8 s con 30 s por acceso\n");

  ctrl.begin(millis());
  WDT_INICIAR();
}

void loop() {
  WDT_RECARGAR();
  unsigned long ahora = millis();
  ctrl.actualizar(ahora);
  aplicarLuces();
  leerBus();
  actualizarCabezas(ahora);

  static unsigned long tInfo = 0;
  if (ahora - tInfo >= 1000) {
    tInfo = ahora;
    LOG("ciclo %ld | luces %c%c%c%c | Norte %d s%s%s\n", ctrl.plan().ciclo,
        LETRA[ctrl.luz(0)], LETRA[ctrl.luz(1)], LETRA[ctrl.luz(2)], LETRA[ctrl.luz(3)],
        ctrl.restanteS(0, ahora),
        ctrl.autonomo() ? " | AUTONOMO" : "", ctrl.hayPendiente() ? " | plan nuevo en espera" : "");
    char v[4], p[4];
    LOG("  cabezas:");
    for (int a = 0; a < 3; a++) {                    // Oeste deshabilitado: no se imprime
      textoSeg(v, ultimaCab[a].segVeh); textoSeg(p, ultimaCab[a].segPea);
      LOG(" %c[%c %s | peaton %c %s]", NOMBRE[a][0], ultimaCab[a].color, v, ultimaCab[a].peaton, p);
    }
    LOG("\n");
  }
}
