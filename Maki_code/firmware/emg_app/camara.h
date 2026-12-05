// MaKi · Cámara y video por Wi-Fi del ESP32-S3-CAM. Lo incluye emg_app_v2 con PLACA 1 o 2.
// El video se ve en http://<IP>/stream. La clave del Wi-Fi va en secretos.h.
// En Arduino IDE: Herramientas -> PSRAM -> OPI PSRAM.
//
// Cambios respecto a emg_app (ver CAMBIOS.md):
// - La cámara solo está encendida durante MEDIR o con VIDEO ON. Fuera de eso se apaga del todo
//   (esp_camera_deinit): no captura, no gasta batería y no mete ruido durante REPOSO y MVC.
// - Todo lo que toca la cámara (encender, apagar, cambiar calidad) lo hace una tarea propia en el
//   núcleo 0. loop() (núcleo 1, el EMG) solo cambia banderas: nunca espera a la cámara.
// - Cada cuadro lleva la cabecera X-Timestamp con los ms de la placa, el mismo reloj de "mv,<ms>".
#pragma once

#include "esp_camera.h"
#include <WiFi.h>
#include "esp_http_server.h"
#include "lwip/sockets.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
// secretos.h y el Wi-Fi (red.h) los incluye e inicia emg_app_v2.ino antes que este archivo

// Resolución del video. Original: FRAMESIZE_QVGA (320x240). Para probar VGA: FRAMESIZE_VGA (640x480)
#define TAMANO_VIDEO FRAMESIZE_QVGA

// Pines de la cámara. Del ADC1 (GPIO 1-10) solo quedan libres GPIO 1, 2 y 3 para el EMG.
#define PWDN_GPIO_NUM -1
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM 15
#define SIOD_GPIO_NUM 4
#define SIOC_GPIO_NUM 5
#define Y9_GPIO_NUM 16
#define Y8_GPIO_NUM 17
#define Y7_GPIO_NUM 18
#define Y6_GPIO_NUM 12
#define Y5_GPIO_NUM 10
#define Y4_GPIO_NUM 8
#define Y3_GPIO_NUM 9
#define Y2_GPIO_NUM 11
#define VSYNC_GPIO_NUM 6
#define HREF_GPIO_NUM 7
#define PCLK_GPIO_NUM 13

static httpd_handle_t servidorStream = NULL;
static const char* TIPO_STREAM = "multipart/x-mixed-replace;boundary=frame";
static const char* SEPARADOR_FRAME = "\r\n--frame\r\n";
const uint32_t T_CUENTA_VIDEO = 5000;        // ms: cada cuánto se avisa el rendimiento del video

// Los calcula el servidor y los avisa loop(), para no mezclar líneas en el puerto
volatile float fpsVideo = 0, kbVideo = 0, msCamara = 0, msEnvio = 0;

// Estado de la cámara, compartido entre loop() (núcleo 1) y la tarea de la cámara (núcleo 0)
static SemaphoreHandle_t mutexCamara = NULL;  // lo toman la tarea de la cámara y el servidor de video
volatile bool camaraPedida = false;           // lo escribe loop(): ¿debería estar encendida?
volatile bool camaraEncendida = false;        // lo escribe la tarea: ¿está encendida de verdad?
volatile bool camaraFallo = false;            // la tarea no pudo encenderla: loop() avisa "aviso,camara"
volatile int calidadPedida = 12;              // 10 = mejor imagen y más pesada · 40 = más liviana
volatile int calidadAplicada = 12;
// Resolución pedida con la orden TAMANO (QVGA, VGA o SVGA). Cambiarla exige reservar otros buffers en la
// PSRAM, así que la tarea de la cámara la apaga y la vuelve a encender con el tamaño nuevo.
volatile framesize_t tamanoPedido = TAMANO_VIDEO;
volatile framesize_t tamanoAplicado = TAMANO_VIDEO;
volatile uint16_t sensorPID = 0;              // 0x26 = OV2640 · 0x3660 = OV3660

bool iniciarCamara() {
  camera_config_t config = {};
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size = tamanoPedido;
  config.jpeg_quality = calidadPedida;
  config.fb_count = 2;
  config.fb_location = CAMERA_FB_IN_PSRAM;
  config.grab_mode = CAMERA_GRAB_LATEST;
  if (esp_camera_init(&config) != ESP_OK) return false;
  calidadAplicada = calidadPedida;
  tamanoAplicado = config.frame_size;
  sensor_t* s = esp_camera_sensor_get();
  if (s != NULL) sensorPID = s->id.PID;
  return true;
}

// Núcleo 0. Encender la cámara tarda cientos de ms: si lo hiciera loop(), el EMG se quedaría sin muestras.
// Como esp_camera_init corre aquí, las interrupciones de la cámara también quedan en el núcleo 0.
static void tareaCamara(void*) {
  for (;;) {
    bool pedida = camaraPedida;
    if (pedida && !camaraEncendida) {
      xSemaphoreTake(mutexCamara, portMAX_DELAY);
      bool ok = iniciarCamara();
      camaraEncendida = ok;
      xSemaphoreGive(mutexCamara);
      if (!ok) {
        camaraPedida = false;   // no reintenta sola: la próxima orden que la necesite lo intenta otra vez
        camaraFallo = true;
      }
    } else if (!pedida && camaraEncendida) {
      // espera a que el servidor termine el cuadro que está enviando
      xSemaphoreTake(mutexCamara, portMAX_DELAY);
      esp_camera_deinit();
      camaraEncendida = false;
      xSemaphoreGive(mutexCamara);
    }
    if (camaraEncendida && calidadPedida != calidadAplicada) {
      xSemaphoreTake(mutexCamara, portMAX_DELAY);
      sensor_t* s = esp_camera_sensor_get();
      if (s != NULL) s->set_quality(s, calidadPedida);
      calidadAplicada = calidadPedida;
      xSemaphoreGive(mutexCamara);
    }
    if (camaraEncendida && tamanoPedido != tamanoAplicado) {
      // otro tamaño necesita otros buffers: se apaga y se enciende con el nuevo (lo usa iniciarCamara)
      xSemaphoreTake(mutexCamara, portMAX_DELAY);
      esp_camera_deinit();
      bool ok = iniciarCamara();
      camaraEncendida = ok;
      xSemaphoreGive(mutexCamara);
      if (!ok) {
        camaraPedida = false;
        camaraFallo = true;
      }
    }
    vTaskDelay(pdMS_TO_TICKS(20));
  }
}

// Si la cámara está apagada (o se apaga mientras alguien mira), el stream termina.
// Cuando vuelve a encenderse, la placa manda otra vez "video,http://<IP>/stream" y la app lo reabre.
static esp_err_t handlerStream(httpd_req_t* req) {
  esp_err_t resultado = httpd_resp_set_type(req, TIPO_STREAM);
  if (resultado != ESP_OK) return resultado;
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  httpd_resp_set_hdr(req, "Cache-Control", "no-cache");

  int sinEspera = 1;  // cada trozo sale al tiro, sin esperar a juntarse con el siguiente
  setsockopt(httpd_req_to_sockfd(req), IPPROTO_TCP, TCP_NODELAY, &sinEspera, sizeof(sinEspera));
  uint32_t tCuenta = millis(), esperaCamara = 0, enviando = 0, bytes = 0;
  int cuadros = 0;

  while (true) {
    xSemaphoreTake(mutexCamara, portMAX_DELAY);
    if (!camaraEncendida) {
      xSemaphoreGive(mutexCamara);
      break;
    }
    uint32_t t0 = millis();
    camera_fb_t* fb = esp_camera_fb_get();
    if (fb == NULL) {
      xSemaphoreGive(mutexCamara);
      resultado = ESP_FAIL;
      break;
    }
    uint32_t t1 = millis();

    // Momento de la captura, en ms desde el arranque: el mismo reloj que millis() y que "mv,<ms>"
    unsigned long msCuadro = (unsigned long)fb->timestamp.tv_sec * 1000UL + fb->timestamp.tv_usec / 1000UL;
    char cabecera[128];
    size_t longitud = snprintf(cabecera, sizeof(cabecera),
                               "Content-Type: image/jpeg\r\nContent-Length: %u\r\nX-Timestamp: %lu\r\n\r\n",
                               (unsigned int)fb->len, msCuadro);
    resultado = httpd_resp_send_chunk(req, SEPARADOR_FRAME, strlen(SEPARADOR_FRAME));
    if (resultado == ESP_OK) resultado = httpd_resp_send_chunk(req, cabecera, longitud);
    if (resultado == ESP_OK) resultado = httpd_resp_send_chunk(req, (const char*)fb->buf, fb->len);
    bytes += fb->len;
    esp_camera_fb_return(fb);
    xSemaphoreGive(mutexCamara);
    if (resultado != ESP_OK) return resultado;   // la app cerró el video

    esperaCamara += t1 - t0;
    enviando += millis() - t1;
    cuadros++;
    if (millis() - tCuenta >= T_CUENTA_VIDEO) {
      kbVideo = bytes / 1024.0 / cuadros;
      msCamara = (float)esperaCamara / cuadros;
      msEnvio = (float)enviando / cuadros;
      fpsVideo = cuadros * 1000.0 / (millis() - tCuenta);  // al final: es la señal de que hay datos nuevos
      tCuenta = millis();
      esperaCamara = enviando = bytes = 0;
      cuadros = 0;
    }
  }
  httpd_resp_send_chunk(req, NULL, 0);   // cierra el stream de forma ordenada
  return resultado;
}

void iniciarServidorStream() {
  httpd_config_t config = HTTPD_DEFAULT_CONFIG();
  config.server_port = 80;
  config.ctrl_port = 32769;
  config.core_id = 0;  // loop() corre en el núcleo 1: sin esto, el video interrumpe el muestreo del EMG

  httpd_uri_t uriStream = {};
  uriStream.uri = "/stream";
  uriStream.method = HTTP_GET;
  uriStream.handler = handlerStream;
  uriStream.user_ctx = NULL;

  if (httpd_start(&servidorStream, &config) == ESP_OK) {
    httpd_register_uri_handler(servidorStream, &uriStream);
  } else {
    salida.println("aviso,servidor_video");
  }
}

// Respuesta a HOLA y aviso cuando la cámara se enciende o se apaga
void avisarVideo() {
  if (servidorStream == NULL) return;
  if (!camaraEncendida) {
    salida.println("aviso,video,apagado");
    return;
  }
  salida.printf("video,http://%s/stream\n", WiFi.localIP().toString().c_str());
  salida.printf("aviso,sensor,0x%04x\n", sensorPID);
}

// Solo guarda el pedido: la aplica la tarea de la cámara (o se usa al encenderla)
void cambiarCalidad(int calidad) {
  if (calidad >= 10 && calidad <= 40) {
    calidadPedida = calidad;
    salida.printf("ok,CALIDAD,%d\n", calidad);
  } else {
    salida.println("error,calidad");
  }
}

// Orden TAMANO <QVGA|VGA|SVGA>: solo guarda el pedido; la tarea de la cámara la reinicia con ese tamaño
void cambiarTamano(String nombre) {
  nombre.trim();
  nombre.toUpperCase();
  framesize_t tamano;
  if (nombre == "QVGA") tamano = FRAMESIZE_QVGA;        // 320x240
  else if (nombre == "VGA") tamano = FRAMESIZE_VGA;     // 640x480
  else if (nombre == "SVGA") tamano = FRAMESIZE_SVGA;   // 800x600
  else {
    salida.println("error,tamano");
    return;
  }
  tamanoPedido = tamano;
  salida.printf("ok,TAMANO,%s\n", nombre.c_str());
}

// En setup(): prueba la cámara una vez (aquí sí se puede esperar), la deja apagada y arranca su tarea
void iniciarVideo() {
  mutexCamara = xSemaphoreCreateMutex();
  if (iniciarCamara()) {
    salida.printf("aviso,sensor,0x%04x\n", sensorPID);
    esp_camera_deinit();
  } else {
    salida.println("aviso,camara");
  }
  xTaskCreatePinnedToCore(tareaCamara, "maki_camara", 4096, NULL, 2, NULL, 0);
  // el Wi-Fi ya lo prendió iniciarRed() (red.h)
}

// Cada 20 ms desde loop(): solo lee banderas, nunca espera a la cámara
void revisarVideo() {
  static bool avisadaEncendida = false;
  if (servidorStream == NULL && WiFi.status() == WL_CONNECTED) iniciarServidorStream();
  if (camaraFallo) {
    camaraFallo = false;
    salida.println("aviso,camara");
  }
  bool encendida = camaraEncendida;
  if (servidorStream != NULL && encendida != avisadaEncendida) {
    avisadaEncendida = encendida;
    avisarVideo();
  }
  if (fpsVideo > 0) {
    salida.printf("aviso,video_fps,%.1f,%.1f,%.0f,%.0f,%d\n", fpsVideo, kbVideo, msCamara, msEnvio, WiFi.RSSI());
    fpsVideo = 0;
  }
}
