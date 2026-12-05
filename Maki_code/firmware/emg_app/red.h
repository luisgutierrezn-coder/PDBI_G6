// MaKi · Órdenes y datos también por Wi-Fi: así la placa funciona sin cable de datos, alimentada por una
// batería USB o por cualquier PC. Mismo protocolo que por el USB (../../protocolo-app.md) más el saludo:
// la app manda "MAKI <código>" y la placa contesta "puente,ok,<nombre>" (o "puente,clave" / "puente,ocupado").
// La app la encuentra sola: manda "MAKI_BUSCAR" por UDP al puerto 8767 y la placa contesta "MAKI,placa,<nombre>".
// v3: la red se guarda en la memoria de la placa (Preferences). Si no hay red guardada o no conecta en
// T_SIN_RED_BLE, se enciende el Bluetooth para que la app la configure (ble_wifi.h). secretos.h es opcional:
// solo da una red por defecto y el código.
// Con el Wi-Fi prendido, el ADC2 del ESP32 no lee: los canales tienen que estar en pines ADC1 (32–39).
#pragma once
#include <WiFi.h>
#include <WiFiUdp.h>
#include <Preferences.h>
#include "lwip/sockets.h"

#ifndef CODIGO_MAKI
#define CODIGO_MAKI "246810"     // para cambiarlo, en secretos.h:  #define CODIGO_MAKI "otro"
#endif

const uint16_t PUERTO_RED = 8766;
const uint16_t PUERTO_BUSCAR = 8767;
const uint32_t T_SALUDO_MS = 5000;   // la app tiene 5 s para mandar el código
const uint32_t T_SIN_RED_BLE = 15000;     // sin Wi-Fi durante esto: se enciende el Bluetooth
const uint32_t T_REINICIO_SIN_RED = 60000; // Bluetooth ya apagado y sin Wi-Fi tanto tiempo: reinicia (solo en ESPERA)
const uint32_t T_APAGAR_BLE = 3000;        // tras conectar, espera a que la app lea la IP

WiFiServer servidorRed(PUERTO_RED);
WiFiUDP udpBuscar;
WiFiClient clienteRed;
bool redLista = false;
bool clienteAutorizado = false;
uint32_t tCliente = 0;
String ordenRed = "";
IPAddress ipAnunciada;
uint32_t lineasPerdidas = 0;          // datos que no salieron por Wi-Fi porque la red iba lenta

String redSsid = "", redClave = "", nombreBLE = "";
uint32_t tIntentoRed = 0, tSinRed = 0, tApagarBLE = 0;
bool redConectada = false;

// Todo lo que la placa escribe va al USB y, si hay una app conectada por Wi-Fi, también a ella.
class Salida : public Print {
 public:
  size_t write(uint8_t c) override { return write(&c, 1); }
  size_t write(const uint8_t* datos, size_t n) override {
    Serial.write(datos, n);
    if (!clienteAutorizado) return n;
    for (size_t i = 0; i < n; i++) {
      linea_ += (char)datos[i];
      if (datos[i] == '\n' || linea_.length() > 200) enviarLinea();
    }
    return n;
  }

  // Manda lo que esté en espera sin frenar el muestreo a 1 kHz. Si la red retiene datos (las ráfagas del Wi-Fi),
  // se guardan hasta ~4 KB (unos 2 s) en vez de perderse; si se pasa, la red está caída y se tira lo viejo.
  void vaciar() {
    if (pendiente_.isEmpty() || !clienteRed.connected()) return;
    int r = send(clienteRed.fd(), pendiente_.c_str(), pendiente_.length(), MSG_DONTWAIT);
    if (r > 0) pendiente_.remove(0, r);
  }
  void olvidar() {
    pendiente_ = "";
    linea_ = "";
  }

 private:
  String linea_, pendiente_;
  void enviarLinea() {
    if (clienteRed.connected()) {
      if (pendiente_.length() + linea_.length() > 4096) {
        lineasPerdidas++;
        pendiente_ = "";
      }
      pendiente_ += linea_;
      vaciar();
    }
    linea_ = "";
  }
};
Salida salida;

#include "ble_wifi.h"

void conectarRed() {
  // Antes de cambiar de red hay que cortar del todo el intento anterior: si el Wi-Fi sigue "conectando",
  // no acepta la red nueva ("sta is connecting, cannot set config") y se queda probando la vieja.
  WiFi.disconnect(true);
  delay(100);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  if (redSsid.length() > 0) WiFi.begin(redSsid.c_str(), redClave.c_str());
  tIntentoRed = millis();
}

void guardarRed(const String& ssidNuevo, const String& claveNueva) {
  Preferences p;
  p.begin("maki_red", false);
  p.putString("ssid", ssidNuevo);
  p.putString("clave", claveNueva);
  p.end();
  redSsid = ssidNuevo;
  redClave = claveNueva;
  conectarRed();
}

void olvidarRed() {
  Preferences p;
  p.begin("maki_red", false);
  p.clear();
  p.end();
}

// No espera al Wi-Fi: los filtros del EMG siguen corriendo y revisarRed avisa cuando conecta
void iniciarRed(const String& hostname, const String& nombreBluetooth) {
  Preferences p;
  p.begin("maki_red", true);
  redSsid = p.getString("ssid", "");
  redClave = p.getString("clave", "");
  p.end();
#ifdef TIENE_SECRETOS
  if (redSsid.length() == 0) {
    redSsid = ssid;
    redClave = password;
  }
#endif
  nombreBLE = nombreBluetooth;
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);          // sin ahorro de energía: responde sin demoras
  WiFi.setHostname(hostname.c_str());
  conectarRed();
  tSinRed = millis();
  if (redSsid.length() == 0) iniciarBLE(nombreBLE);
}

// Lo que llega por Bluetooth: guarda la red y prueba conectarse
void atenderBLE() {
  if (!hayPedidoBLE) return;
  String codigo, ssidNuevo, claveNueva;
  if (!leerPedidoBLE(codigo, ssidNuevo, claveNueva)) {
    estadoBLE("error,formato");
  } else if (codigo != CODIGO_MAKI) {
    estadoBLE("error,codigo");
  } else {
    guardarRed(ssidNuevo, claveNueva);
    estadoBLE("conectando," + ssidNuevo);
    salida.printf("aviso,wifi,configurada,%s\n", ssidNuevo.c_str());
  }
}

// Cada 20 ms: avisa la IP, contesta a "buscar", atiende a una app a la vez y le pasa sus órdenes a `alLlegar`.
// `libre`: la placa está en ESPERA (se puede reiniciar si se quedó sin red).
void revisarRed(const String& nombre, void (*alLlegar)(String), bool libre) {
  static uint32_t tAviso = 0;
  wl_status_t st = WiFi.status();
  atenderBLE();
  if (st != WL_CONNECTED) {
    if (redConectada) {
      redConectada = false;
      tSinRed = millis();
    }
    if (!bleActivo && !bleLiberado && millis() - tSinRed > T_SIN_RED_BLE) iniciarBLE(nombreBLE);
    if (bleLiberado && libre && millis() - tSinRed > T_REINICIO_SIN_RED) {
      salida.println("aviso,wifi,reinicio");
      delay(100);
      ESP.restart();
    }
    if (bleActivo && redSsid.length() > 0 && millis() - tIntentoRed > T_SIN_RED_BLE) {
      estadoBLE(st == WL_NO_SSID_AVAIL ? "error,red_no_encontrada" : "error,no_conecta");
      conectarRed();
    }
    // cada 10 s dice por qué no entra: sin_red = no ve ese nombre (¿5 GHz? ¿hotspot apagado?) · fallo = ¿clave?
    if (millis() - tAviso > 10000) {
      tAviso = millis();
      const char* por = redSsid.length() == 0 ? "sin_configurar"
                        : st == WL_NO_SSID_AVAIL ? "sin_red" : st == WL_CONNECT_FAILED ? "fallo" : "conectando";
      salida.printf("aviso,wifi,%s,%s,%s\n", por, redSsid.c_str(), bleActivo ? "bluetooth" : "");
    }
    return;
  }
  if (!redConectada) {
    redConectada = true;
    if (bleActivo) {
      estadoBLE("ok," + WiFi.localIP().toString());
      tApagarBLE = millis() + T_APAGAR_BLE;
    }
  }
  if (bleActivo && tApagarBLE != 0 && (int32_t)(millis() - tApagarBLE) >= 0) {
    tApagarBLE = 0;
    apagarBLE();
    salida.println("aviso,bluetooth,apagado");
  }
  if (!redLista) {
    servidorRed.begin();
    servidorRed.setNoDelay(true);
    udpBuscar.begin(PUERTO_BUSCAR);
    redLista = true;
  }
  if (WiFi.localIP() != ipAnunciada) {
    ipAnunciada = WiFi.localIP();
    salida.printf("red,%s,%u,%d\n", ipAnunciada.toString().c_str(), PUERTO_RED, WiFi.RSSI());
  }

  if (udpBuscar.parsePacket() > 0) {
    char buf[32];
    int k = udpBuscar.read(buf, sizeof(buf) - 1);
    buf[k > 0 ? k : 0] = 0;
    if (strncmp(buf, "MAKI_BUSCAR", 11) == 0) {
      udpBuscar.beginPacket(udpBuscar.remoteIP(), udpBuscar.remotePort());
      udpBuscar.printf("MAKI,placa,%s", nombre.c_str());
      udpBuscar.endPacket();
    }
  }

  WiFiClient nuevo = servidorRed.accept();
  if (nuevo) {
    if (clienteRed.connected()) {
      nuevo.print("puente,ocupado\n");
      nuevo.stop();
    } else {
      clienteRed = nuevo;
      clienteRed.setNoDelay(true);
      clienteAutorizado = false;
      tCliente = millis();
      ordenRed = "";
    }
  }
  salida.vaciar();                       // lo que quedó en espera por una ráfaga
  if (clienteRed && (!clienteRed.connected() || (!clienteAutorizado && millis() - tCliente > T_SALUDO_MS))) {
    bool estaba = clienteAutorizado;
    clienteAutorizado = false;
    salida.olvidar();
    clienteRed.stop();
    if (estaba) alLlegar("PARAR");      // que la placa no siga midiendo para nadie
    return;
  }
  while (clienteRed.connected() && clienteRed.available()) {
    char c = clienteRed.read();
    if (c == '\r') continue;
    if (c != '\n') {
      if (ordenRed.length() < 120) ordenRed += c;
      continue;
    }
    String l = ordenRed;
    ordenRed = "";
    l.trim();
    if (!clienteAutorizado) {
      if (l == String("MAKI ") + CODIGO_MAKI) {
        clienteAutorizado = true;
        clienteRed.printf("puente,ok,%s\n", nombre.c_str());
      } else {
        clienteRed.print("puente,clave\n");
        clienteRed.stop();
        return;
      }
    } else if (l.length() > 0) {
      alLlegar(l);
    }
  }
}
