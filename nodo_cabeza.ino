// =====================================================================
//  nodo_cabeza.ino  —  Nodo de cabeza: muñeco peatonal + contador
//  Pantalla: 2 matrices MAX7219 8x32 en vertical = 16 col x 32 filas
//            número de 2 dígitos arriba (16x16), muñeco abajo (16x16)
//  Blue Pill STM32F103 (core Roger Clark/libmaple o STM32duino)
//
//  Conexiones:
//    PA7 -> 74AHCT125 -> DIN    PA5 -> 74AHCT125 -> CLK    PA4 -> 74AHCT125 -> CS
//    PA3 (RX2) <- RO MAX485     PA2 (TX2) -> DI MAX485     DE+RE del MAX485 a GND
//    PA9/PA10  -> USB-TTL (monitor 115200)
//
//  Bus de cabezas: 38400 8N1. Trama:
//    0x7E | dir | 0x10 | 4 | color | segVeh | peaton | segPeaton | CRC16 (low, high)
//      color : 'R' rojo, 'A' amarillo, 'V' verde (luz vehicular de este acceso)
//      peaton: 'C' camina, 'P' parado, 'X' apagado    (segundos = 255: sin número)
//    Direcciones: 0x21 Norte, 0x22 Sur, 0x23 Este, 0x24 Oeste, 0xFF todos
//
//  Comandos por el monitor serie (letra + Enter):
//    d  modo DEMO on/off (simula el ciclo sin esclava)
//    t  repite la prueba de pantalla
// =====================================================================
#include <Arduino.h>

// ------------------------- CONFIGURACIÓN -----------------------------
const uint8_t MI_DIR = 0x21;            // 0x21 Norte, 0x22 Sur, 0x23 Este, 0x24 Oeste
const bool CONTADOR_VEHICULAR = false;  // false: número = segundos del peatón
                                        // true : número = segundos de la luz vehicular
const uint8_t BRILLO = 1;               // 0..15  ¡no subir! (fusible F5 de 1 A)
const unsigned long TIEMPO_SIN_DATOS = 3000;  // ms sin tramas -> pantalla apagada
const uint8_t SEG_PARPADEO = 5;         // últimos s de "camina" con muñeco parpadeando

// Posición vertical de cada mitad (0 = mitad de arriba, 16 = mitad de abajo)
const int Y_NUMERO = 0;
const int Y_MUNECO = 16;

// Orientación (obtenida con prueba_matriz v2)
const int  ORIENT   = 3;
const bool INVERTIR = false;
const bool A_DERECHA = false;
const bool B_GIRADA = true;
const bool GIRAR_180 = true;            // pantalla montada al revés en la carcasa

// ------------------------- PINES ------------------------------------
const int PIN_DIN = PA7;
const int PIN_CLK = PA5;
const int PIN_CS  = PA4;

#if defined(ARDUINO_ARCH_STM32F1)
  #include <libmaple/iwdg.h>
  #define Bus Serial2
  #define WDT_INICIAR()  iwdg_init(IWDG_PRE_256, 625)   // ~4 s
  #define WDT_RECARGAR() iwdg_feed()
#else
  #include <IWatchdog.h>
  HardwareSerial Bus(PA3, PA2);
  #define WDT_INICIAR()  IWatchdog.begin(4000000)
  #define WDT_RECARGAR() IWatchdog.reload()
#endif

const uint8_t BYTE_INICIO = 0x7E;
const uint8_t CMD_CABEZA  = 0x10;

// ------------------------- PANTALLA ---------------------------------
const int N_DISP = 8;
uint8_t raw[N_DISP][8];
uint8_t rawEnviado[N_DISP][8];

// Muñecos 16x16 (bit 15 = columna izquierda). Dibujados dentro de un círculo
// de 15 px de diámetro: no usan las esquinas que tapa la carcasa.
const uint16_t MUNECO_PARADO[16] = {
  0b0000000000000000,
  0b0000000110000000,
  0b0000001111000000,
  0b0000001111000000,
  0b0000000110000000,
  0b0000011111100000,
  0b0000111111110000,
  0b0000101111010000,
  0b0000101111010000,
  0b0000101111010000,
  0b0000001111000000,
  0b0000011001100000,
  0b0000011001100000,
  0b0000011001100000,
  0b0000011001100000,
  0b0000000000000000,
};

const uint16_t MUNECO_CAMINA_1[16] = {
  0b0000000000000000,
  0b0000000011000000,
  0b0000000111100000,
  0b0000000111100000,
  0b0000000011000000,
  0b0000000111100000,
  0b0000001111110000,
  0b0000010111101000,
  0b0000100111100100,
  0b0000000111100000,
  0b0000001100110000,
  0b0000011000011000,
  0b0000110000001100,
  0b0001100000001000,
  0b0000000000000000,
  0b0000000000000000,
};

const uint16_t MUNECO_CAMINA_2[16] = {
  0b0000000000000000,
  0b0000000011000000,
  0b0000000111100000,
  0b0000000111100000,
  0b0000000011000000,
  0b0000000111100000,
  0b0000001111110000,
  0b0000001111101000,
  0b0000001111101000,
  0b0000000111100000,
  0b0000000110110000,
  0b0000001100011000,
  0b0000001100001000,
  0b0000011000011000,
  0b0000000000000000,
  0b0000000000000000,
};

// Dígitos tipo 7 segmentos (bits: a b c d e f g)
const uint8_t SEGMENTOS[10] = {
  0b1111110, 0b0110000, 0b1101101, 0b1111001, 0b0110011,
  0b1011011, 0b1011111, 0b1110000, 0b1111111, 0b1111011
};

// ------------------------- ESTADO -----------------------------------
char    color = 'R';
uint8_t segVeh = 0;
char    peaton = 'X';
uint8_t segPea = 0;
unsigned long tUltimaTrama = 0;
bool    hayDatos = false;
unsigned long tramasOk = 0, tramasCrc = 0;

bool modoDemo = false;
unsigned long tDemo = 0;

// =====================================================================
//  MAX7219
// =====================================================================
void enviarByte(uint8_t v) {
  for (int i = 7; i >= 0; i--) {
    digitalWrite(PIN_DIN, (v >> i) & 1);
    digitalWrite(PIN_CLK, HIGH);
    digitalWrite(PIN_CLK, LOW);
  }
}

void enviarTodos(uint8_t reg, uint8_t val) {
  digitalWrite(PIN_CS, LOW);
  for (int i = 0; i < N_DISP; i++) { enviarByte(reg); enviarByte(val); }
  digitalWrite(PIN_CS, HIGH);
}

void refrescar(bool forzar) {
  if (!forzar && memcmp(raw, rawEnviado, sizeof(raw)) == 0) return;
  for (int f = 0; f < 8; f++) {
    digitalWrite(PIN_CS, LOW);
    for (int d = N_DISP - 1; d >= 0; d--) { enviarByte(f + 1); enviarByte(raw[d][f]); }
    digitalWrite(PIN_CS, HIGH);
  }
  memcpy(rawEnviado, raw, sizeof(raw));
}

// Se llama al inicio y cada 10 s: recupera la pantalla si un pico la desconfiguró
void configurarMax() {
  enviarTodos(0x0F, 0);       // sin display test
  enviarTodos(0x09, 0);       // sin decodificación
  enviarTodos(0x0B, 7);       // 8 filas
  enviarTodos(0x0A, BRILLO);
  enviarTodos(0x0C, 1);       // encendido
  refrescar(true);
}

void limpiar() { memset(raw, 0, sizeof(raw)); }

int bloqueDe(int bx, int by) {
  int lado = A_DERECHA ? (1 - bx) : bx;
  int pos  = INVERTIR ? by : (3 - by);
  if (lado == 1 && B_GIRADA) pos = 3 - pos;
  return lado * 4 + pos;
}

void pixel(int x, int y) {
  if (x < 0 || x > 15 || y < 0 || y > 31) return;
  if (GIRAR_180) { x = 15 - x; y = 31 - y; }
  int bx = x / 8, by = y / 8, lx = x % 8, ly = y % 8;
  int d = bloqueDe(bx, by);
  if (d >= 4 && B_GIRADA) { lx = 7 - lx; ly = 7 - ly; }
  if (ORIENT & 4) lx = 7 - lx;
  int f, c;
  switch (ORIENT & 3) {
    case 0:  f = ly;     c = lx;     break;
    case 1:  f = lx;     c = 7 - ly; break;
    case 2:  f = 7 - ly; c = 7 - lx; break;
    default: f = 7 - lx; c = ly;     break;
  }
  raw[d][f] |= (0x80 >> c);
}

void rect(int x, int y, int w, int h) {
  for (int j = 0; j < h; j++) for (int i = 0; i < w; i++) pixel(x + i, y + j);
}

void dibujarMuneco(const uint16_t* m) {
  for (int y = 0; y < 16; y++)
    for (int x = 0; x < 16; x++)
      if (m[y] & (0x8000 >> x)) pixel(x, Y_MUNECO + y);
}

// Dígito tipo 7 segmentos de 5 x 12 px (trazo de 2 px) en la caja x0..x0+4, y0..y0+11.
// Las 4 esquinas de la caja van apagadas (esquinas redondeadas): así ningún LED
// queda pegado al borde de la ventana circular de la carcasa.
void dibujarDigito(int n, int x0, int y0) {
  uint8_t s = SEGMENTOS[n];
  uint8_t m[12];                       // 12 filas, 5 bits (bit 4 = columna izquierda)
  memset(m, 0, sizeof(m));
  for (int f = 0; f < 12; f++) {
    if ((s & 0x40) && f <= 1)            m[f] |= 0x1F;   // a
    if ((s & 0x20) && f <= 6)            m[f] |= 0x03;   // b
    if ((s & 0x10) && f >= 5)            m[f] |= 0x03;   // c
    if ((s & 0x08) && f >= 10)           m[f] |= 0x1F;   // d
    if ((s & 0x04) && f >= 5)            m[f] |= 0x18;   // e
    if ((s & 0x02) && f <= 6)            m[f] |= 0x18;   // f
    if ((s & 0x01) && (f == 5 || f == 6)) m[f] |= 0x1F;  // g
  }
  m[0] &= 0x0E;  m[11] &= 0x0E;        // esquinas redondeadas
  for (int f = 0; f < 12; f++)
    for (int c = 0; c < 5; c++)
      if (m[f] & (0x10 >> c)) pixel(x0 + c, y0 + f);
}

// Todo queda dentro del círculo central (los bordes los tapa la carcasa):
//   dos dígitos -> columnas 2..6 y 9..13, filas 2..13
//   un dígito   -> columnas 5..9 (centrado), filas 2..13
void dibujarNumero(int n) {
  if (n > 99) n = 99;
  if (n < 0) n = 0;
  if (n >= 10) {
    dibujarDigito(n / 10, 2, Y_NUMERO + 2);
    dibujarDigito(n % 10, 9, Y_NUMERO + 2);
  } else {
    dibujarDigito(n, 5, Y_NUMERO + 2);
  }
}

// =====================================================================
//  CRC y recepción RS-485
// =====================================================================
uint16_t crc16(const uint8_t* d, int n) {
  uint16_t crc = 0xFFFF;
  for (int i = 0; i < n; i++) {
    crc ^= d[i];
    for (int b = 0; b < 8; b++) crc = (crc & 1) ? (crc >> 1) ^ 0xA001 : crc >> 1;
  }
  return crc;
}

uint8_t rx[40];
int nRx = 0;
unsigned long tUltimoByte = 0;

void procesarTrama() {
  // rx: [0]7E [1]dir [2]cmd [3]len [4..]datos [..]crc lo, crc hi
  uint8_t dir = rx[1], cmd = rx[2], len = rx[3];
  uint16_t crc = crc16(rx, 4 + len);
  if ((crc & 0xFF) != rx[4 + len] || (crc >> 8) != rx[5 + len]) { tramasCrc++; return; }
  if (dir != MI_DIR && dir != 0xFF) return;
  if (cmd != CMD_CABEZA || len < 4) return;

  char c = rx[4], p = rx[6];
  if (c != 'R' && c != 'A' && c != 'V') return;
  if (p != 'C' && p != 'P' && p != 'X') return;

  color = c; segVeh = rx[5]; peaton = p; segPea = rx[7];
  tUltimaTrama = millis();
  hayDatos = true;
  tramasOk++;
  if (modoDemo) { modoDemo = false; Serial.println(F("Llegan tramas: DEMO desactivado")); }
}

void leerBus() {
  while (Bus.available()) {
    uint8_t b = Bus.read();
    unsigned long ahora = millis();
    if (nRx > 0 && ahora - tUltimoByte > 20) nRx = 0;   // trama cortada
    tUltimoByte = ahora;

    if (nRx == 0 && b != BYTE_INICIO) continue;
    rx[nRx++] = b;
    if (nRx >= 4) {
      uint8_t len = rx[3];
      if (len > 32) { nRx = 0; continue; }
      if (nRx == 6 + len) { procesarTrama(); nRx = 0; }
    }
  }
}

// =====================================================================
//  Modo DEMO (sin esclava): camina 15 s, parado 20 s
// =====================================================================
void actualizarDemo() {
  const int T_CAMINA = 15, T_PARADO = 20;
  unsigned long s = ((millis() - tDemo) / 1000) % (T_CAMINA + T_PARADO);
  if (s < (unsigned long)T_CAMINA) { peaton = 'C'; segPea = T_CAMINA - s; color = 'R'; }
  else                             { peaton = 'P'; segPea = T_CAMINA + T_PARADO - s; color = 'V'; }
  segVeh = segPea;
  tUltimaTrama = millis();
  hayDatos = true;
}

// =====================================================================
//  Dibujo
// =====================================================================
void dibujar() {
  unsigned long ahora = millis();
  limpiar();

  bool sinDatos = !hayDatos || (ahora - tUltimaTrama > TIEMPO_SIN_DATOS);
  if (sinDatos || peaton == 'X') {
    // Pantalla apagada (nunca mostrar "camina" sin datos). Solo un punto
    // parpadeando en el centro del muñeco para saber que el nodo está vivo.
    if ((ahora / 1000) % 2) pixel(8, 24);   // centro de la mitad de abajo
    return;
  }

  if (peaton == 'C') {
    bool parpadeo = segPea <= SEG_PARPADEO && (ahora / 250) % 2;
    if (!parpadeo) dibujarMuneco(((ahora / 400) % 2) ? MUNECO_CAMINA_1 : MUNECO_CAMINA_2);
  } else {
    dibujarMuneco(MUNECO_PARADO);
  }

  uint8_t v = CONTADOR_VEHICULAR ? segVeh : segPea;
  if (v != 255) dibujarNumero(v);      // 255 = sin cuenta regresiva (esperando plan, modo V)
}

void pruebaPantalla() {
  limpiar(); for (int y = 0; y < 32; y++) for (int x = 0; x < 16; x++) pixel(x, y);
  refrescar(false); delay(700); WDT_RECARGAR();
  limpiar(); dibujarMuneco(MUNECO_PARADO); dibujarNumero(88);
  refrescar(false); delay(1000); WDT_RECARGAR();
  for (int i = 0; i < 6; i++) {
    limpiar(); dibujarMuneco(i % 2 ? MUNECO_CAMINA_1 : MUNECO_CAMINA_2); dibujarNumero(i);
    refrescar(false); delay(400); WDT_RECARGAR();
  }
}

// =====================================================================
//  Monitor serie
// =====================================================================
char linea[8];
int  nLinea = 0;

void leerComandos() {
  while (Serial.available()) {
    char r = Serial.read();
    if (r != '\n' && r != '\r') { if (nLinea < 7) linea[nLinea] = r; nLinea++; continue; }
    if (nLinea == 1) {
      if (linea[0] == 'd') {
        modoDemo = !modoDemo; tDemo = millis();
        Serial.println(modoDemo ? F("DEMO activado") : F("DEMO desactivado"));
        if (!modoDemo) hayDatos = false;
      } else if (linea[0] == 't') {
        pruebaPantalla();
      }
    }
    nLinea = 0;
  }
}

void log1s() {
  static unsigned long t = 0;
  if (millis() - t < 1000) return;
  t = millis();
  Serial.print(modoDemo ? F("[DEMO] ") : F("[BUS] "));
  if (!hayDatos || millis() - tUltimaTrama > TIEMPO_SIN_DATOS) Serial.print(F("SIN DATOS "));
  Serial.print(F("veh=")); Serial.print(color); Serial.print(' '); Serial.print(segVeh);
  Serial.print(F("s  peaton=")); Serial.print(peaton); Serial.print(' '); Serial.print(segPea);
  Serial.print(F("s  ok=")); Serial.print(tramasOk);
  Serial.print(F(" crc_mal=")); Serial.println(tramasCrc);
}

// =====================================================================
void setup() {
  pinMode(PIN_DIN, OUTPUT);
  pinMode(PIN_CLK, OUTPUT);
  pinMode(PIN_CS,  OUTPUT);
  digitalWrite(PIN_CS, HIGH);
  digitalWrite(PIN_CLK, LOW);

  Serial.begin(115200);
  pinMode(PA10, INPUT_PULLUP);
  Bus.begin(38400);

  Serial.println(F("\n=== Nodo de cabeza ==="));
  Serial.print(F("Direccion: 0x")); Serial.println(MI_DIR, HEX);

  limpiar();
  configurarMax();
  WDT_INICIAR();
  pruebaPantalla();
  Serial.println(F("Esperando tramas CABEZA a 38400... (d = demo, t = prueba)"));
}

void loop() {
  WDT_RECARGAR();
  leerBus();
  leerComandos();
  if (modoDemo) actualizarDemo();

  static unsigned long tDibujo = 0, tConfig = 0;
  unsigned long ahora = millis();
  if (ahora - tDibujo >= 50)    { tDibujo = ahora; dibujar(); refrescar(false); }
  if (ahora - tConfig >= 10000) { tConfig = ahora; configurarMax(); }
  log1s();
}
