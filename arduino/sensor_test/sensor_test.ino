/*
 * sensor_test.ino
 * センサ単体動作確認・しきい値キャリブレーション用スケッチ（BLE不使用）
 *
 * 使い方:
 *   1. Arduino Nano 33 IoT へ書き込む
 *   2. Arduino IDE の「シリアルプロッタ」または「シリアルモニタ (115200 bps)」を開く
 *   3. マイクに向かって普段の声／応援／全力シャウトを出し、micP2P の値を確認
 *   4. 梁の振動センサを叩いて vibDelta のピーク値を確認
 *   5. 確認した値を tontonsumo_controller.ino の定数に反映する
 *      - VIB_THRESHOLD       (叩いたときの vibDelta より少し小さめ、静止ノイズより十分大きく)
 *      - MIC_NOISE_FLOOR_RAW (無音時の micP2P より少し大きめ)
 *      - MIC_MAX_RAW_P2P     (全力シャウト時の micP2P 程度)
 */

#define VIB_ANALOG_PIN   A0  // 梁の振動センサ
#define MIC_PIN          A1  // MEMSマイク
#define USE_VIB_DIFF_REF 0   // 差動(A0 - A7)を使うなら 1
#define VIB_REF_PIN      A7

const unsigned long SAMPLE_WINDOW_MS = 50;

float vibBaseline = 2048.0f;

float readVibRaw() {
#if USE_VIB_DIFF_REF
  return (float)analogRead(VIB_ANALOG_PIN) - (float)analogRead(VIB_REF_PIN);
#else
  return (float)analogRead(VIB_ANALOG_PIN);
#endif
}

void setup() {
  Serial.begin(115200);
  analogReadResolution(12);  // 0〜4095 (3.3V)

  delay(500);
  double sum = 0.0;
  for (int i = 0; i < 200; i++) {
    sum += readVibRaw();
    delay(2);
  }
  vibBaseline = (float)(sum / 200.0);

  Serial.print("Calibrated vibBaseline = ");
  Serial.println(vibBaseline, 1);
  Serial.println("Format: micP2P,vibDelta,vibRaw");
}

void loop() {
  unsigned long startMs = millis();
  int micMin = 4095;
  int micMax = 0;
  float vibDeltaPeak = 0.0f;
  float lastVib = 0.0f;

  while (millis() - startMs < SAMPLE_WINDOW_MS) {
    int m = analogRead(MIC_PIN);
    if (m < micMin) micMin = m;
    if (m > micMax) micMax = m;

    lastVib = readVibRaw();
    float d = fabs(lastVib - vibBaseline);
    if (d > vibDeltaPeak) vibDeltaPeak = d;
  }

  int micP2P = micMax - micMin;

  // Arduino IDE シリアルプロッタ対応フォーマット (ラベル:値)
  Serial.print("micP2P:");
  Serial.print(micP2P);
  Serial.print(",vibDelta:");
  Serial.print(vibDeltaPeak, 1);
  Serial.print(",vibOffset:");
  Serial.println(lastVib - vibBaseline, 1);
}
