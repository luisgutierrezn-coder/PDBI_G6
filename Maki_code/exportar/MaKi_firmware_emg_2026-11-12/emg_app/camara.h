// MaKi · Cámara y video por Wi-Fi del ESP32-S3-CAM. Lo incluye emg_app con PLACA 1 o 2.
// Viene del código de cámara del grupo. El video se ve en http://<IP>/stream
// La clave del Wi-Fi va en secretos.h. La cámara guarda las imágenes en PSRAM, así que en
// Arduino IDE hay que elegir Herramientas -> PSRAM -> OPI PSRAM.
#pragma once

#include "esp_camera.h"
#include <WiFi.h>
#include "esp_http_server.h"
#include "lwip/sockets.h"
// secretos.h y el Wi-Fi (red.h) los incluye e inicia emg_app.ino antes que este archivo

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
  config.frame_size = FRAMESIZE_QVGA;
  config.jpeg_quality = 12;
  config.fb_count = 2;
  config.fb_location = CAMERA_FB_IN_PSRAM;
  config.grab_mode = CAMERA_GRAB_LATEST;
  return esp_camera_init(&config) == ESP_OK;
}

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
    uint32_t t0 = millis();
    camera_fb_t* fb = esp_camera_fb_get();
    if (fb == NULL) return ESP_FAIL;
    uint32_t t1 = millis();

    char cabecera[80];
    size_t longitud = snprintf(cabecera, sizeof(cabecera), "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n",
                               (unsigned int)fb->len);
    resultado = httpd_resp_send_chunk(req, SEPARADOR_FRAME, strlen(SEPARADOR_FRAME));
    if (resultado == ESP_OK) resultado = httpd_resp_send_chunk(req, cabecera, longitud);
    if (resultado == ESP_OK) resultado = httpd_resp_send_chunk(req, (const char*)fb->buf, fb->len);
    bytes += fb->len;
    esp_camera_fb_return(fb);
    if (resultado != ESP_OK) break;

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

void avisarVideo() {
  if (servidorStream == NULL) return;
  salida.printf("video,http://%s/stream\n", WiFi.localIP().toString().c_str());
  sensor_t* s = esp_camera_sensor_get();
  if (s != NULL) salida.printf("aviso,sensor,0x%04x\n", s->id.PID);  // 0x26 = OV2640 · 0x3660 = OV3660
}

// 10 = mejor imagen y más pesada · 40 = peor imagen y más liviana
void cambiarCalidad(int calidad) {
  sensor_t* s = esp_camera_sensor_get();
  if (s != NULL && calidad >= 10 && calidad <= 40 && s->set_quality(s, calidad) == 0) {
    salida.printf("ok,CALIDAD,%d\n", calidad);
  } else {
    salida.println("error,calidad");
  }
}

// No espera al Wi-Fi: los filtros del EMG siguen corriendo y revisarVideo avisa cuando conecte
void iniciarVideo() {
  if (!iniciarCamara()) {
    salida.println("aviso,camara");
  }
  // el Wi-Fi ya lo prendió iniciarRed() (red.h)
}

void revisarVideo() {
  if (servidorStream == NULL && WiFi.status() == WL_CONNECTED) {
    iniciarServidorStream();
    avisarVideo();
  }
  if (fpsVideo > 0) {
    salida.printf("aviso,video_fps,%.1f,%.1f,%.0f,%.0f,%d\n", fpsVideo, kbVideo, msCamara, msEnvio, WiFi.RSSI());
    fpsVideo = 0;
  }
}
