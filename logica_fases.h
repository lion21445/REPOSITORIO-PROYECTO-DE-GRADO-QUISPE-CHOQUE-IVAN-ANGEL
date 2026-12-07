/*
 * logica_fases.h — Máquina de fases del semáforo (esclavo STM32, Intersección 2)
 *
 * Lógica pura en C++ (sin dependencias de Arduino) para poder probarla en la PC.
 * El .ino solo le pasa millis() y copia las luces resultantes a los GPIO.
 *
 * Accesos:  0 = NORTE (Av. Camacho bajada)   1 = SUR (Av. Camacho subida)
 *           2 = ESTE  (Calle Loayza)         3 = OESTE (Calle Loayza, otro lado)
 * Fases:    0 = AVENIDA (norte + sur)        1 = CALLE (este + oeste)
 *
 * Ciclo:  FASE AVENIDA → FASE CALLE → (siguiente plan)
 * Dentro de una fase cada acceso respeta SU propio T_verde:
 *     VERDE (T_verde_i) → AMARILLO (T_amarillo) → ROJO
 * La fase dura max(T_verde_i) + T_amarillo (+ todo-rojo opcional), así que un
 * acceso con menos demanda pasa a rojo antes que el otro de la misma fase,
 * sin conflicto porque ambos circulan en la misma fase.
 * T_verde_i = 0 significa "acceso sin tránsito entrante": permanece en ROJO.
 */
#pragma once
#include <stdint.h>
#include <string.h>
#include <stdlib.h>

namespace fases {

const int N_ACC = 4;
enum Luz    : uint8_t { ROJO = 0, AMARILLO = 1, VERDE = 2 };
enum Estado : uint8_t { INICIO = 0, EN_FASE, ESPERA_PLAN, AVENIDA_FIJA };

static const int  FASE_DE_ACCESO[N_ACC] = { 0, 0, 1, 1 };
static const char LETRA_ACCESO[N_ACC]   = { 'N', 'S', 'E', 'O' };

struct Plan {
  long ciclo;
  char modo;          // 'A' adaptativo, 'F' fijo, 'V' avenida verde permanente
  int  t[N_ACC];      // segundos de verde por acceso (0 = deshabilitado)
};

// "C=12;M=A;N=46;S=41;E=21;O=0"  → Plan.  Devuelve false si falta algo.
inline bool parsearPlan(const char* txt, Plan& p, int tMin, int tMax) {
  char buf[96];
  strncpy(buf, txt, sizeof(buf) - 1);
  buf[sizeof(buf) - 1] = '\0';

  bool tieneModo = false, tieneT[N_ACC] = { false, false, false, false };
  p.ciclo = 0;
  char* tok = buf;
  while (tok && *tok) {
    char* sig = strchr(tok, ';');
    if (sig) *sig++ = '\0';
    char* eq = strchr(tok, '=');
    if (eq && eq == tok + 1) {
      char clave = tok[0];
      const char* val = eq + 1;
      if (clave == 'C') {
        p.ciclo = strtol(val, nullptr, 10);
      } else if (clave == 'M') {
        if (val[0] != 'A' && val[0] != 'F' && val[0] != 'V') return false;
        p.modo = val[0];
        tieneModo = true;
      } else {
        for (int a = 0; a < N_ACC; a++) {
          if (clave == LETRA_ACCESO[a]) {
            int t = atoi(val);
            if (t < 0) return false;
            if (t != 0 && t < tMin) t = tMin;     // defensa en profundidad
            if (t > tMax) t = tMax;
            p.t[a] = t;
            tieneT[a] = true;
          }
        }
      }
    }
    tok = sig;
  }
  if (!tieneModo) return false;
  for (int a = 0; a < N_ACC; a++) if (!tieneT[a]) return false;
  return true;
}

class Controlador {
 public:
  Controlador(int tAmarilloS, unsigned long todoRojoMs,
              unsigned long esperaInicioMs, unsigned long esperaMaxMs,
              const Plan& planDefecto)
    : tAmarilloMs_(tAmarilloS * 1000UL), todoRojoMs_(todoRojoMs),
      esperaInicioMs_(esperaInicioMs), esperaMaxMs_(esperaMaxMs),
      planDefecto_(planDefecto) {}

  void begin(unsigned long ahora) {
    estado_ = INICIO;
    tEspera_ = ahora;
    hayPendiente_ = false;
    hayPlan_ = false;
    autonomo_ = false;
    ciclos_ = 0;
    todoRojo();
  }

  // Llega un plan por la red
  void recibirPlan(const Plan& p, unsigned long ahora) {
    if (estado_ == ESPERA_PLAN || estado_ == AVENIDA_FIJA) {
      // En espera: arranca ya.  En avenida fija: la avenida ya está en verde,
      // y todo plan nuevo empieza por la fase AVENIDA → transición sin conflicto.
      iniciarCiclo(p, ahora, false);
    } else {
      // INICIO (rojo de seguridad) o ciclo en curso: se aplica al terminar.
      pendiente_ = p;
      hayPendiente_ = true;
    }
  }

  void actualizar(unsigned long ahora) {
    switch (estado_) {
      case INICIO:
        todoRojo();
        if (ahora - tEspera_ >= esperaInicioMs_) {
          estado_ = ESPERA_PLAN;
          tEspera_ = ahora;
        }
        break;

      case ESPERA_PLAN:
        todoRojo();
        if (hayPendiente_) {
          hayPendiente_ = false;
          iniciarCiclo(pendiente_, ahora, false);
        } else if (ahora - tEspera_ >= esperaMaxMs_) {
          // No llegó plan a tiempo: el esclavo sigue solo (modo autónomo)
          iniciarCiclo(hayPlan_ ? plan_ : planDefecto_, ahora, true);
        }
        break;

      case EN_FASE: {
        unsigned long el = ahora - tFase_;
        if (el >= durFaseMs_) {
          if (!(fase_ == 0 && iniciarFase(1, ahora))) finCiclo(ahora);
        }
        if (estado_ == EN_FASE) calcularLucesFase(ahora - tFase_);
        break;
      }

      case AVENIDA_FIJA:
        for (int a = 0; a < N_ACC; a++)
          luces_[a] = (FASE_DE_ACCESO[a] == 0 && plan_.t[a] > 0) ? VERDE : ROJO;
        break;
    }
  }

  // Segundos que le quedan a la luz actual del acceso (0 si no aplica)
  int restanteS(int a, unsigned long ahora) const {
    if (estado_ != EN_FASE) return 0;
    unsigned long el = ahora - tFase_;
    unsigned long fin;
    if (FASE_DE_ACCESO[a] == fase_ && plan_.t[a] > 0) {
      unsigned long tv = plan_.t[a] * 1000UL;
      fin = (el < tv) ? tv : tv + tAmarilloMs_;
      if (el >= fin) return 0;
    } else if (fase_ == 0 && FASE_DE_ACCESO[a] == 1 && plan_.t[a] > 0) {
      fin = durFaseMs_;                        // rojo hasta que empiece su fase
    } else {
      return 0;
    }
    return (int)((fin - el + 999) / 1000);
  }

  // Segundos que faltan para que termine la fase en curso (0 si no hay fase)
  int restanteFaseS(unsigned long ahora) const {
    if (estado_ != EN_FASE) return 0;
    unsigned long el = ahora - tFase_;
    if (el >= durFaseMs_) return 0;
    return (int)((durFaseMs_ - el + 999) / 1000);
  }

  // Duración total (s) de la fase f con el plan actual (0 si no tiene accesos)
  int duracionFaseS(int f) const {
    int tMax = 0;
    for (int a = 0; a < N_ACC; a++)
      if (FASE_DE_ACCESO[a] == f && plan_.t[a] > tMax) tMax = plan_.t[a];
    if (tMax == 0) return 0;
    return tMax + (int)((tAmarilloMs_ + todoRojoMs_) / 1000);
  }

  Luz         luz(int a) const      { return luces_[a]; }
  Estado      estado() const        { return estado_; }
  int         fase() const          { return fase_; }
  const Plan& plan() const          { return plan_; }
  bool        autonomo() const      { return autonomo_; }
  bool        hayPendiente() const  { return hayPendiente_; }
  unsigned long ciclos() const      { return ciclos_; }

 private:
  void todoRojo() { for (int a = 0; a < N_ACC; a++) luces_[a] = ROJO; }

  void iniciarCiclo(const Plan& p, unsigned long ahora, bool autonomo) {
    plan_ = p;
    hayPlan_ = true;
    autonomo_ = autonomo;
    if (p.modo == 'V') {
      estado_ = AVENIDA_FIJA;
      actualizar(ahora);
      return;
    }
    if (!iniciarFase(0, ahora) && !iniciarFase(1, ahora)) {
      estado_ = ESPERA_PLAN;            // plan sin ningún acceso habilitado
      tEspera_ = ahora;
      todoRojo();
      return;
    }
    calcularLucesFase(0);
  }

  bool iniciarFase(int f, unsigned long ahora) {
    int tMax = 0;
    for (int a = 0; a < N_ACC; a++)
      if (FASE_DE_ACCESO[a] == f && plan_.t[a] > tMax) tMax = plan_.t[a];
    if (tMax == 0) return false;
    fase_ = f;
    tFase_ = ahora;
    durFaseMs_ = tMax * 1000UL + tAmarilloMs_ + todoRojoMs_;
    estado_ = EN_FASE;
    return true;
  }

  void finCiclo(unsigned long ahora) {
    ciclos_++;
    if (hayPendiente_) {
      hayPendiente_ = false;
      iniciarCiclo(pendiente_, ahora, false);
    } else {
      estado_ = ESPERA_PLAN;
      tEspera_ = ahora;
      todoRojo();
    }
  }

  void calcularLucesFase(unsigned long el) {
    for (int a = 0; a < N_ACC; a++) {
      if (FASE_DE_ACCESO[a] != fase_ || plan_.t[a] == 0) { luces_[a] = ROJO; continue; }
      unsigned long tv = plan_.t[a] * 1000UL;
      if (el < tv)                     luces_[a] = VERDE;
      else if (el < tv + tAmarilloMs_) luces_[a] = AMARILLO;
      else                             luces_[a] = ROJO;
    }
  }

  unsigned long tAmarilloMs_, todoRojoMs_, esperaInicioMs_, esperaMaxMs_;
  Plan planDefecto_;
  Plan plan_ = { 0, 'A', { 0, 0, 0, 0 } };
  Plan pendiente_ = { 0, 'A', { 0, 0, 0, 0 } };
  bool hayPendiente_ = false, hayPlan_ = false, autonomo_ = false;
  Estado estado_ = INICIO;
  int fase_ = 0;
  unsigned long tFase_ = 0, durFaseMs_ = 0, tEspera_ = 0, ciclos_ = 0;
  Luz luces_[N_ACC] = { ROJO, ROJO, ROJO, ROJO };
};

}  // namespace fases
