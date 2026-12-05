// MaKi · Configuración del Wi-Fi por Bluetooth (BLE). Lo incluye red.h.
// Si la placa no tiene red guardada o no logra conectarse, aparece por Bluetooth como "MaKi-<canal>".
// La app escribe en la característica RED (en trozos):  "MAKI\n<código>\n<red>\n<clave>\nFIN\n"
// y lee ESTADO hasta ver "ok,<IP>" o "error,...". Al conectarse al Wi-Fi, el Bluetooth se apaga
// del todo (libera memoria y la antena queda solo para el Wi-Fi y el video).
#pragma once
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>

#define UUID_SERVICIO_MAKI "6d616b69-0001-4b1e-9a10-6d616b690001"
#define UUID_RED_MAKI "6d616b69-0002-4b1e-9a10-6d616b690001"
#define UUID_ESTADO_MAKI "6d616b69-0003-4b1e-9a10-6d616b690001"

bool bleActivo = false;
bool bleLiberado = false;            // deinit(true): no se puede volver a encender sin reiniciar
BLECharacteristic* caracEstado = nullptr;
String bufferBLE = "";
String pedidoBLE = "";
volatile bool hayPedidoBLE = false;

void estadoBLE(const String& texto) {
  if (caracEstado == nullptr) return;
  caracEstado->setValue((uint8_t*)texto.c_str(), texto.length());
}

class CallbacksServidorMaki : public BLEServerCallbacks {
  void onDisconnect(BLEServer*) override { BLEDevice::startAdvertising(); }
};

class CallbacksRedMaki : public BLECharacteristicCallbacks {
  void onWrite(BLECharacteristic* c) override {
    String trozo = c->getValue();
    bufferBLE += trozo;
    if (!bufferBLE.startsWith("MAKI\n") || bufferBLE.length() > 300) {
      bufferBLE = trozo.startsWith("MAKI\n") ? trozo : "";
    }
    if (bufferBLE.endsWith("\nFIN\n") && !hayPedidoBLE) {
      pedidoBLE = bufferBLE;
      bufferBLE = "";
      hayPedidoBLE = true;
    }
  }
};

void iniciarBLE(const String& nombre) {
  if (bleActivo || bleLiberado) return;
  BLEDevice::init(nombre);
  BLEDevice::setMTU(185);
  BLEServer* servidor = BLEDevice::createServer();
  servidor->setCallbacks(new CallbacksServidorMaki());
  BLEService* servicio = servidor->createService(UUID_SERVICIO_MAKI);
  BLECharacteristic* red = servicio->createCharacteristic(UUID_RED_MAKI, BLECharacteristic::PROPERTY_WRITE);
  red->setCallbacks(new CallbacksRedMaki());
  caracEstado = servicio->createCharacteristic(UUID_ESTADO_MAKI, BLECharacteristic::PROPERTY_READ);
  estadoBLE("esperando");
  servicio->start();
  BLEAdvertising* anuncio = BLEDevice::getAdvertising();
  anuncio->addServiceUUID(UUID_SERVICIO_MAKI);
  anuncio->setScanResponse(true);
  BLEDevice::startAdvertising();
  bleActivo = true;
}

void apagarBLE() {
  if (!bleActivo) return;
  BLEDevice::deinit(true);
  caracEstado = nullptr;
  bleActivo = false;
  bleLiberado = true;
}

// Separa "MAKI\n<código>\n<red>\n<clave>\nFIN\n". Devuelve false si el formato no es válido.
bool leerPedidoBLE(String& codigo, String& red, String& clave) {
  String p = pedidoBLE;
  hayPedidoBLE = false;
  String partes[5];
  int n = 0, desde = 0;
  while (n < 5) {
    int fin = p.indexOf('\n', desde);
    if (fin < 0) break;
    partes[n++] = p.substring(desde, fin);
    desde = fin + 1;
  }
  if (n != 5 || partes[0] != "MAKI" || partes[4] != "FIN") return false;
  codigo = partes[1];
  red = partes[2];
  clave = partes[3];
  return red.length() > 0;
}
