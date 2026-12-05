// MaKi · Firmware para la app (v3): el ESP32 no hace nada solo, obedece las órdenes que llegan.
// v3: la red Wi-Fi ya no va en el código. Se guarda en la placa y la app la configura por Bluetooth
// (ver CAMBIOS_v3.md). Las órdenes llegan desde la app por Wi-Fi (puerto 8766) o por USB.
// Mismos filtros y mismo electrodo suelto que emg_1canal y emg_3canales, pero aquí la app
// lleva los tiempos y las animaciones. Las órdenes y respuestas están en protocolo-app.md;
// lo nuevo de v2 (VIDEO ON/OFF, aviso,emg, X-Timestamp, cámara apagada fuera de MEDIR) en CAMBIOS.md
//
// Conexión: rojo -> 3V3 · negro -> GND · amarillo -> GPIO de cada canal en canales[]
// Uso: por USB a 115200 baudios (en el S3-CAM, el USB marcado TTL) y, si existe secretos.h con la red, también
// por Wi-Fi (red.h): así la placa puede estar alimentada por una batería USB y la app en otra PC.
// Se puede probar a mano en el Serial Monitor: escribir HOLA y Enter (fin de línea: "Nueva línea").
// SEGURIDAD: con los electrodos puestos en alguien, la PC a la que va conectada la placa debe estar
// DESENCHUFADA. Lo más seguro es alimentarla con una batería USB.

// PLACA se elige sola según el chip. Solo hay que tocarla en la segunda S3-CAM (la de la muñeca):
//   1 = S3-CAM con flexores y extensores · 2 = S3-CAM con muñeca
//   3 = ESP32 sin cámara con los 3 módulos · 0 = ESP32 con 1 módulo que se mueve de músculo
#ifndef PLACA
#if CONFIG_IDF_TARGET_ESP32S3
#define PLACA 1                             // en la S3-CAM de la muñeca, cambiar a 2
#else
#define PLACA 3
#endif
#endif
#define CON_CAMARA (PLACA == 1 || PLACA == 2)

// secretos.h es opcional: una red por defecto (ssid, password) y CODIGO_MAKI. La red normal se configura desde la app.
#if __has_include("secretos.h")
#include "secretos.h"
#define TIENE_SECRETOS 1
#endif
#define CON_WIFI 1
#include "red.h"

#if CON_CAMARA
#include "camara.h"
#endif

String nombrePlaca;          // lo que ve la app al buscar placas en la red

const uint32_t PERIODO_US = 1000;            // 1 kHz por canal
const float ALFA_OFFSET = 0.001;             // media lenta (~1 s) para quitar el offset de ~1.5 V
const float ALFA_RMS = 0.01;                 // RMS con memoria de ~100 ms
const float ALFA_LENTO = 0.004;              // ~250 ms: para la MVC y para la fuerza en %
const int CADA_N = 20;                       // se atienden órdenes y se envían datos cada 20 ms

const float SAT_BAJO_MV = 100;               // por confirmar con DIAGNOSTICO (ver emg_1canal)
const float SAT_ALTO_MV = 2900;
const int SAT_BLOQUE = 50;
const int BLOQUES_PARA_SUELTO = 3;
const int BLOQUES_PARA_LIMPIO = 10;

const float RELACION_MIN = 10;               // MVC / reposo mínima para confiar en la señal (pacientes con ACV)
const float RELACION_MIN_MUNECA = 5;
const uint32_t T_ESTABILIZA = 5000;          // ms: el reposo tarda ~4 s en asentarse
const uint32_t T_REPOSO = 3000;
const uint32_t T_MVC = 5000;                 // desde "inicio,MVC": incluye el tiempo de reacción

struct Biquad {
  float b0, b1, b2, a1, a2;
  float z1, z2;
  float paso(float x) {
    float y = b0 * x + z1;
    z1 = b1 * x - a1 * y + z2;
    z2 = b2 * x - a2 * y;
    return y;
  }
};
// Coeficientes para fs = 1000 Hz (fórmulas de R. Bristow-Johnson)
const Biquad PASA_ALTOS_20 = {0.91496843, -1.82993686, 0.91496843, -1.82269350, 0.83718022, 0, 0};
const Biquad NOTCH_60 = {0.96449459, -1.79352877, 0.96449459, -1.79352877, 0.92898917, 0, 0};

struct Canal {
  int pin;
  const char* nombre;
  Biquad pasaAltos, notch;
  float offset_mV;
  float media2, media2Lenta, rms, rmsLento;
  float sumaR, sumaR2;      // calibración de reposo
  float reposo, umbral, mvc;
  int saturadas, bloquesSucios, bloquesLimpios;
  bool suelto;
};

// En el S3-CAM solo sirven pines ADC1 (GPIO 1–10) y la cámara deja libres solo GPIO 1, 2 y 3.
// GPIO 3 es de arranque: es la opción de reserva si GPIO 1 o 2 tienen otro uso en la placa.
// Flexores y extensores van en la misma placa porque la co-contracción necesita el mismo reloj.
Canal canales[] = {
#if PLACA == 1
  {1, "flexores"},
  {2, "extensores"},
#elif PLACA == 2
  {1, "muneca"},
#elif PLACA == 3
  {34, "flexores"},
  {35, "extensores"},
  {33, "muneca"},          // antes GPIO 32: ahí la muñeca leía siempre lo mismo (¿pin o fila del protoboard?)
#else
  {34, "emg"},             // 1 módulo: se mueve de músculo y la app sabe dónde está
#endif
};  // el resto de campos arranca en 0
const int N_CANALES = sizeof(canales) / sizeof(canales[0]);

enum Estado { ESPERA, ESTABILIZA, REPOSO, MVC, MIDIENDO };
Estado estado = ESPERA;
uint32_t tEstado;
uint32_t proximo;
Canal* canalMVC = nullptr;
int nR = 0;
int muestrasBloque = 0;
int contador = 0;
String orden = "";         // lo que va llegando por el puerto

// Diagnóstico del muestreo: cada 5 s se envía "aviso,emg,<muestras/s>,<retraso máx µs>,<perdidas>"
const uint32_t T_DIAG = 5000;
uint32_t nMuestras = 0, retrasoMax = 0, muestrasPerdidas = 0, tDiag = 0;

#if CON_CAMARA
bool vistaPrevia = false;  // VIDEO ON: cámara encendida en ESPERA, para acomodar la mano antes de medir
// La cámara solo se enciende al medir o con vista previa. Solo cambia una bandera: no espera a la cámara.
void actualizarCamara() {
    camaraPedida = (estado == MIDIENDO) || vistaPrevia;
}
#endif

void cambiarEstado(Estado nuevo) {
  estado = nuevo;
  tEstado = millis();
#if CON_CAMARA
  if (nuevo != ESPERA) vistaPrevia = false;   // durante REPOSO y MVC la cámara va apagada
  actualizarCamara();
#endif
}

// Lee un canal y actualiza su saturación, filtros y RMS
void procesar(Canal& k, bool finBloque) {
  float x = analogReadMilliVolts(k.pin);
  if (x < SAT_BAJO_MV || x > SAT_ALTO_MV) k.saturadas++;
  if (finBloque) {  // cada 100 ms se decide si está suelto
    if (k.saturadas > SAT_BLOQUE) {
      k.bloquesSucios++;
      k.bloquesLimpios = 0;
    } else {
      k.bloquesLimpios++;
      k.bloquesSucios = 0;
    }
    if (k.bloquesSucios >= BLOQUES_PARA_SUELTO) k.suelto = true;
    if (k.bloquesLimpios >= BLOQUES_PARA_LIMPIO) k.suelto = false;
    k.saturadas = 0;
  }

  k.offset_mV += ALFA_OFFSET * (x - k.offset_mV);
  float emg = k.notch.paso(k.pasaAltos.paso(x - k.offset_mV));
  k.media2 += ALFA_RMS * (emg * emg - k.media2);
  k.media2Lenta += ALFA_LENTO * (emg * emg - k.media2Lenta);
  k.rms = sqrtf(k.media2);
  k.rmsLento = sqrtf(k.media2Lenta);
}

void saludar() {
  salida.print("hola,maki");
  for (int c = 0; c < N_CANALES; c++) salida.printf(",%s", canales[c].nombre);
  salida.println();
}

Canal* buscarCanal(const String& nombre) {
  for (int c = 0; c < N_CANALES; c++) {
    if (nombre == canales[c].nombre) return &canales[c];
  }
  return nullptr;
}

void ejecutar(String texto) {
  texto.trim();
  if (texto == "HOLA") {
    saludar();
#if CON_CAMARA
    avisarVideo();
#endif
  } else if (texto == "PARAR") {
#if CON_CAMARA
    vistaPrevia = false;          // PARAR (o la app desconectada) también apaga la vista previa
#endif
    cambiarEstado(ESPERA);
    salida.println("ok,PARAR");
  } else if (texto == "CRUDO") {
    // Nivel de salida de cada módulo (su media lenta): ~1500 mV = bien · ~0 = sin alimentación ·
    // ~3100 = clavado arriba. Funciona también midiendo, para revisar cables sin cortar nada.
    for (int c = 0; c < N_CANALES; c++) {
      salida.printf("crudo,%s,%.0f,%d\n", canales[c].nombre, canales[c].offset_mV, canales[c].suelto ? 1 : 0);
    }
#if CON_CAMARA
  } else if (texto.startsWith("CALIDAD ")) {
    // ahora vale también midiendo: solo guarda el pedido y la tarea de la cámara lo aplica
    cambiarCalidad(texto.substring(8).toInt());
  } else if (texto.startsWith("TAMANO ")) {
    // QVGA (320x240) · VGA (640x480) · SVGA (800x600); también vale midiendo
    cambiarTamano(texto.substring(7));
#endif
  } else if (estado != ESPERA) {
    salida.println("error,ocupado");
  } else if (texto == "REPOSO") {
    for (int c = 0; c < N_CANALES; c++) canales[c].sumaR = canales[c].sumaR2 = 0;
    nR = 0;
    salida.println("ok,REPOSO");
    cambiarEstado(ESTABILIZA);
#if CON_CAMARA
  } else if (texto == "VIDEO ON") {
    vistaPrevia = true;
    actualizarCamara();
    salida.println("ok,VIDEO,1");    // el enlace llega aparte, cuando la cámara ya esté encendida
  } else if (texto == "VIDEO OFF") {
    vistaPrevia = false;
    actualizarCamara();
    salida.println("ok,VIDEO,0");
#endif
  } else if (texto.startsWith("MVC ")) {
    Canal* k = buscarCanal(texto.substring(4));
    if (k == nullptr) {
      salida.println("error,canal");
    } else if (k->umbral == 0) {
      salida.println("error,falta_reposo");
    } else {
      canalMVC = k;
      k->mvc = 0;
      salida.printf("inicio,MVC,%s\n", k->nombre);
      cambiarEstado(MVC);
    }
  } else if (texto == "WIFI OLVIDAR") {
    // borra la red guardada y reinicia: al arrancar se enciende el Bluetooth para configurarla de nuevo
    olvidarRed();
    salida.println("ok,WIFI,olvidada");
    delay(100);
    ESP.restart();
  } else if (texto.startsWith("WIFI ")) {
    // solo para pruebas por USB: WIFI <red>,<clave>
    int coma = texto.indexOf(',');
    if (coma < 0) {
      salida.println("error,orden");
    } else {
      guardarRed(texto.substring(5, coma), texto.substring(coma + 1));
      salida.printf("ok,WIFI,%s\n", redSsid.c_str());
    }
  } else if (texto == "MEDIR") {
    salida.println("ok,MEDIR");
    cambiarEstado(MIDIENDO);
  } else {
    salida.println("error,orden");
  }
}

void setup() {
  Serial.begin(115200);
  analogReadResolution(12);

  for (int c = 0; c < N_CANALES; c++) {
    Canal& k = canales[c];
    k.pasaAltos = PASA_ALTOS_20;
    k.notch = NOTCH_60;
    float s = 0;
    for (int i = 0; i < 200; i++) {
      s += analogReadMilliVolts(k.pin);
      delay(1);
    }
    k.offset_mV = s / 200;
  }

  nombrePlaca = CONFIG_IDF_TARGET;               // "esp32" o "esp32s3"
  for (int c = 0; c < N_CANALES; c++) nombrePlaca += String(c == 0 ? " " : "+") + canales[c].nombre;
#if CON_WIFI
  iniciarRed(String("maki-") + canales[0].nombre, String("MaKi-") + canales[0].nombre);
#endif
#if CON_CAMARA
  iniciarVideo();
#endif
  saludar();
  cambiarEstado(ESPERA);
  tDiag = millis();
  proximo = micros();
}

void loop() {
  uint32_t ahora = micros();
  if ((int32_t)(ahora - proximo) < 0) return;
  uint32_t retraso = ahora - proximo;          // cuánto tarde se toma esta muestra
  if (retraso > retrasoMax) retrasoMax = retraso;
  proximo += PERIODO_US;
  if ((int32_t)(ahora - proximo) > (int32_t)(10 * PERIODO_US)) {
    muestrasPerdidas += (ahora - proximo) / PERIODO_US;   // más de 10 ms atrasado: esas no se recuperan
    proximo = ahora;
  }
  nMuestras++;

  // Los filtros corren siempre, así la señal ya está asentada cuando llega una orden
  bool finBloque = ++muestrasBloque >= 100;
  if (finBloque) muestrasBloque = 0;
  int sueltos = 0;
  for (int c = 0; c < N_CANALES; c++) {
    procesar(canales[c], finBloque);
    if (canales[c].suelto) sueltos++;
  }

  if (++contador < CADA_N) return;
  contador = 0;

#if CON_CAMARA
  revisarVideo();
#endif
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      ejecutar(orden);
      orden = "";
    } else if (orden.length() < 120) {
      orden += c;
    }
  }
#if CON_WIFI
  revisarRed(nombrePlaca, ejecutar, estado == ESPERA);   // las órdenes que llegan por Wi-Fi van al mismo ejecutar()
#endif

  // Lo esperado: ~1000 muestras/s, retraso de decenas a pocos cientos de µs y 0 perdidas.
  // Retrasos de varios ms o perdidas > 0 con el video prendido = la cámara o el Wi-Fi le quitan tiempo al EMG.
  uint32_t dt = millis() - tDiag;
  if (dt >= T_DIAG) {
    salida.printf("aviso,emg,%.0f,%lu,%lu\n", nMuestras * 1000.0 / dt, (unsigned long)retrasoMax,
                  (unsigned long)muestrasPerdidas);
    nMuestras = retrasoMax = muestrasPerdidas = 0;
    tDiag = millis();
  }

  uint32_t t = millis() - tEstado;
  if (sueltos > 0 && (estado == ESTABILIZA || estado == REPOSO || estado == MVC)) {
    for (int c = 0; c < N_CANALES; c++) {
      if (canales[c].suelto) salida.printf("error,suelto,%s\n", canales[c].nombre);
    }
    cambiarEstado(ESPERA);
    return;
  }

  switch (estado) {
    case ESPERA:
      break;

    case ESTABILIZA:
      if (t >= T_ESTABILIZA) {
        salida.println("inicio,REPOSO");
        cambiarEstado(REPOSO);
      }
      break;

    case REPOSO:
      for (int c = 0; c < N_CANALES; c++) {
        canales[c].sumaR += canales[c].rms;
        canales[c].sumaR2 += canales[c].rms * canales[c].rms;
      }
      nR++;
      if (t >= T_REPOSO) {
        for (int c = 0; c < N_CANALES; c++) {
          Canal& k = canales[c];
          float media = k.sumaR / nR;
          float desv = sqrtf(fmaxf(k.sumaR2 / nR - media * media, 0));
          k.reposo = media;
          k.umbral = fmaxf(media + 3 * desv, 2 * media);  // al menos 2× el reposo
          salida.printf("reposo,%s,%.1f,%.1f\n", k.nombre, k.reposo, k.umbral);
        }
        salida.println("fin,REPOSO");
        cambiarEstado(ESPERA);
      }
      break;

    case MVC:
      if (canalMVC->rmsLento > canalMVC->mvc) canalMVC->mvc = canalMVC->rmsLento;
      if (t >= T_MVC) {
        Canal& k = *canalMVC;
        float minimo = strcmp(k.nombre, "muneca") == 0 ? RELACION_MIN_MUNECA : RELACION_MIN;
        const char* calidad = k.mvc <= k.umbral ? "repetir" : k.mvc < minimo * k.reposo ? "debil" : "ok";
        salida.printf("mvc,%s,%.1f,%.1f,%s\n", k.nombre, k.mvc, k.mvc / k.reposo, calidad);
        salida.println("fin,MVC");
        cambiarEstado(ESPERA);
      }
      break;

    case MIDIENDO:
      // mv,tiempo en ms,RMS lento de cada canal en mV,electrodos sueltos (igual que emg_1canal)
      salida.printf("mv,%lu", millis());
      for (int c = 0; c < N_CANALES; c++) salida.printf(",%.2f", canales[c].rmsLento);
      salida.printf(",%d\n", sueltos);
      break;
  }
}