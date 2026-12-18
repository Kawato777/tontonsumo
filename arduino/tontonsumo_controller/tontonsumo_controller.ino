/*
 * tontonsumo_controller.ino
 * 2対2 トントン相撲 (tontonsumo) 用 Arduino スケッチ（BLE送信＋センサ読み取り）
 *
 * 対応ボード: Arduino Nano 33 IoT / Arduino Nano 33 BLE (3.3Vロジック)
 * 必要ライブラリ: ArduinoBLE
 *
 * 【2台分の書き込み方法】
 *   下の TEAM_ID を 1 (赤チーム: tontonsumo_1) / 2 (青チーム: tontonsumo_2) に
 *   切り替えて、2台のArduinoそれぞれに書き込んでください。
 *
 * 【標準配線 (3.3V厳守・5V入力禁止)】
 *   - 梁の振動センサ:
 *       アナログ出力の場合 -> A0 (差動参照が必要なら A7 を有効化)
 *       デジタルスイッチの場合 -> D2 (VIB_SENSOR_MODE_ANALOG を 0 に変更)
 *   - MEMSマイク基板: VCC -> 3.3V, GND -> GND, OUT -> A1
 */

#include <ArduinoBLE.h>
#include <math.h>

// =========================================================================
// 1. チーム設定（2台に書き込むときここだけ 1 / 2 を切り替える）
// =========================================================================
#define TEAM_ID 1  // 1: 赤チーム ("tontonsumo_1") / 2: 青チーム ("tontonsumo_2")

#if TEAM_ID == 1
  #define LOCAL_NAME "tontonsumo_1"
#elif TEAM_ID == 2
  #define LOCAL_NAME "tontonsumo_2"
#else
  #error "TEAM_ID must be 1 or 2"
#endif

// =========================================================================
// 2. ピン割り当て（配線を変えたらここを合わせる）
// =========================================================================
#define MIC_PIN          A1  // MEMSマイク出力 (無音時 ~1.65V ≒ ADC 2048)

// 梁の振動センサ方式: 1 = アナログ入力(A0), 0 = デジタルスイッチ(D2)
#define VIB_SENSOR_MODE_ANALOG 1

#define VIB_ANALOG_PIN   A0  // 振動センサ（アナログ出力）
#define USE_VIB_DIFF_REF 0   // 1にすると VIB_REF_PIN との差動(A0 - A7)を使う
#define VIB_REF_PIN      A7  // 差動参照ピン (USE_VIB_DIFF_REF == 1 のとき使用)

#define VIB_DIGITAL_PIN  2   // 振動センサ（デジタル出力時）
#define VIB_DIGITAL_ACTIVE_LOW 1  // 1: LOWで検知 (INPUT_PULLUP), 0: HIGHで検知

// =========================================================================
// 3. しきい値・チューニング定数（初期値：PC側の調整画面からBLE経由で動的変更も可能）
// =========================================================================
// 振動センサ（アナログモード時）の検知しきい値（12bit ADC: 0〜4095、静止基準からの変位）
float vibThreshold                  = 180.0f;
// 強弱判定の上限ピーク値（この値以上で強さMAX=100。梁の破損防止のため無理のない強さに設定）
float vibMaxDelta                   = 900.0f;
// 叩き検知後にピーク振れ幅を計測する時間窓 [ms]（短いほど低遅延、20〜30ms推奨）
const unsigned long TAP_PEAK_WINDOW_MS = 22;
// 1回叩いた後のクールダウン時間 [ms]（梁の余韻・チャタリングによる二重検知を防止）
unsigned long tapCooldownMs         = 110;
// 張り付き（ベースライン大幅ズレ）時の自動再校正までの時間 [ms]
const unsigned long STUCK_RECAL_MS  = 900;
// BLEコマンド等による再校正のサンプリング時間 [ms]
const unsigned long RECAL_DURATION_MS = 250;
// 圧電フィルムのゆっくりしたドリフト（押さえ方変化・焦電効果）を追従除去する時定数 [ms]
// 小さいほどゆっくりした押し込みを無視しやすい（50〜120ms推奨）
const float VIB_BASELINE_TAU_MS     = 75.0f;
// 電源ノイズ対策フィルタのON/OFF (true: ON / false: OFF)
// true  -> 8点トリム平均 + 静止時ノイズフロア自動差し引き + 連続検知を有効化（PC給電向け）
// false -> ノイズフィルタを無効化し、通常の生値ベースで即座に検知
const bool  ENABLE_VIB_NOISE_FILTER = true;
// 1回の振動読み取りで行うオーバーサンプリング回数（上下各1点カットのトリム平均で電源リップル除去）
const int   VIB_OVERSAMPLE_COUNT    = 8;
// 静止時の定常ノイズ（PC/USB給電・バッテリーの電源ハム）自動キャンセル設定
const float VIB_NOISE_FLOOR_MAX     = 360.0f; // ノイズフロア差し引き上限（これ以上は感度を奪わない）
const float VIB_NOISE_FLOOR_TAU_MS  = 500.0f; // 静止中のノイズフロア追従時定数 [ms]
const float VIB_NOISE_SIGMA_MULT    = 1.6f;   // 校正時の標準偏差に対する初期ノイズフロア倍率
// 単発の静電スパイク誤検知を防ぐ連続検知回数（2回＝トリム平均×2回連続）
const int   VIB_TRIGGER_CONSECUTIVE = 2;
// 再検知を許可するヒステリシス（一度 vibThreshold * この比率 以下に落ち着くまで次を検知しない）
const float VIB_REARM_RATIO         = 0.55f;
const unsigned long VIB_REARM_QUIET_MS = 18;

// マイク音量スケーリング（Peak-to-Peak生値 → PC送信値 0〜1000）
// 画面のセンサ確認モードで無音時と全力シャウト時の micP2P を見て調整する
int   micNoiseFloorRaw              = 60;    // 無音時の微小ノイズをカットする下限
int   micMaxRawP2P                  = 1600;  // 全力シャウト時のPeak-to-Peak想定値 (= 1000に対応)
// 応援音量の立ち上がり／減衰スムージング（叫んだ勢いが一瞬で途切れないよう少しホールド）
const float MIC_ATTACK_ALPHA        = 0.65f; // 音が大きくなるときの追従（大きいほど即反応）
const float MIC_RELEASE_ALPHA       = 0.15f; // 音が小さくなるときの減衰（小さいほど余韻が残る）

// BLE定期送信間隔 [ms]（2台同時接続の安定性と応答性のバランス: 30〜50ms推奨）
const unsigned long NOTIFY_INTERVAL_MS = 35;

// シリアルモニタへのデバッグ出力 (1: ON / 0: OFF)
// ※ モバイルバッテリー運用時でも止まらないよう while(!Serial) は使わない
#define ENABLE_SERIAL_DEBUG 1
const unsigned long SERIAL_DEBUG_INTERVAL_MS = 150;

// =========================================================================
// 4. BLE UUID設定（Python側 python/config.py と完全一致させる）
// =========================================================================
#define SERVICE_UUID               "F000AC00-0451-4000-B000-000000000000"
#define NOTIFY_CHARACTERISTIC_UUID "F000AC01-0451-4000-B000-000000000000"
#define CMD_CHARACTERISTIC_UUID    "F000AC02-0451-4000-B000-000000000000"

BLEService sumoService(SERVICE_UUID);
BLEStringCharacteristic notifyChar(NOTIFY_CHARACTERISTIC_UUID, BLENotify, 64);
BLEStringCharacteristic cmdChar(CMD_CHARACTERISTIC_UUID, BLEWrite | BLEWriteWithoutResponse, 32);

// =========================================================================
// 内部状態変数
// =========================================================================
unsigned long tapCount = 0;
int lastTapPower = 50;  // 直近タップの強さ (0〜100)
unsigned long lastTapMs = 0;
unsigned long lastMicWindowMs = 0;
unsigned long lastNotifyMs = 0;
unsigned long lastDebugMs = 0;
unsigned long lastLedToggleMs = 0;
bool wasConnected = false;
bool ledBlinkState = false;
bool tapPendingNotify = false;

// 振動センサベースライン & ピーク強弱計測 & 再校正状態
float vibBaseline = 2048.0f;
float vibNoiseFloor = 0.0f;      // 静止時の定常ノイズ（電源ハム・リップル）推定値
float lastVibDelta = 0.0f;
float vibWindowPeak = 0.0f;      // 直近BLE送信ウィンドウ内の最大vibDelta（モニタ波形表示用）
float lastSentVibPeak = 0.0f;
unsigned long lastVibSampleUs = 0;
int vibAboveCount = 0;           // しきい値連続超過カウンタ（単発スパイク除去）
bool tapRearmed = true;          // ヒステリシス再武装フラグ（余韻・張り付きでの連打防止）
unsigned long quietSinceMs = 0;  // 振動が落ち着いた継続時間 [ms]
bool capturingTapPeak = false;
unsigned long tapPeakStartMs = 0;
float currentTapPeak = 0.0f;

bool recalibrating = false;
unsigned long recalStartMs = 0;
double recalSum = 0.0;
double recalSqSum = 0.0;
unsigned long recalCount = 0;
unsigned long highSinceMs = 0;  // 張り付き検知用タイマー

// マイク計測ウィンドウ（NOTIFY_INTERVAL_MS 間の最小/最大でPeak-to-Peakを計測）
int micWindowMin = 4095;
int micWindowMax = 0;
int lastMicRawP2P = 0;
float smoothMicLevel = 0.0f;

// =========================================================================
// センサ読み取りヘルパー
// =========================================================================
float readVibOnce() {
#if USE_VIB_DIFF_REF
  (void)analogRead(VIB_ANALOG_PIN);
  delayMicroseconds(15);
  float v = (float)analogRead(VIB_ANALOG_PIN);
  (void)analogRead(VIB_REF_PIN);
  delayMicroseconds(15);
  float r = (float)analogRead(VIB_REF_PIN);
  return v - r;
#else
  return (float)analogRead(VIB_ANALOG_PIN);
#endif
}

float readVibRaw() {
  if (!ENABLE_VIB_NOISE_FILTER) {
    return readVibOnce();
  }
#if !USE_VIB_DIFF_REF
  // ハイインピーダンスな圧電フィルムでは、マイク(A1)計測直後のADC残留電荷が
  // A0へ回り込むことがあるため、1回捨て読みしてサンプルホールドを安定させる
  (void)analogRead(VIB_ANALOG_PIN);
  delayMicroseconds(20);
#endif
  // 8回サンプリングし、最小・最大を各1点捨てた6点平均（トリム平均）で
  // PC給電・バッテリー由来の電源リップルや単発スパイクを大幅に除去する
  float sum = 0.0f;
  float vMin = 1e9f;
  float vMax = -1e9f;
  for (int i = 0; i < VIB_OVERSAMPLE_COUNT; i++) {
    float v = readVibOnce();
    sum += v;
    if (v < vMin) vMin = v;
    if (v > vMax) vMax = v;
  }
  return (sum - vMin - vMax) / (float)(VIB_OVERSAMPLE_COUNT - 2);
}

void calibrateVibBaseline() {
#if VIB_SENSOR_MODE_ANALOG
  const int samples = 200;
  double sum = 0.0;
  double sqSum = 0.0;
  for (int i = 0; i < samples; i++) {
    float v = readVibRaw();
    sum += v;
    sqSum += (double)v * (double)v;
    delay(2);
  }
  double mean = sum / samples;
  vibBaseline = (float)mean;
  if (ENABLE_VIB_NOISE_FILTER) {
    double var = (sqSum / samples) - (mean * mean);
    if (var < 0.0) var = 0.0;
    vibNoiseFloor = (float)sqrt(var) * VIB_NOISE_SIGMA_MULT;
    if (vibNoiseFloor > VIB_NOISE_FLOOR_MAX) vibNoiseFloor = VIB_NOISE_FLOOR_MAX;
  } else {
    vibNoiseFloor = 0.0f;
  }
  lastVibSampleUs = micros();
#endif
}

int computeNormalizedTapPower(float peakDelta) {
  float denom = vibMaxDelta - vibThreshold;
  if (denom < 1.0f) denom = 1.0f;
  float ratio = (peakDelta - vibThreshold) / denom;
  if (ratio < 0.0f) ratio = 0.0f;
  if (ratio > 1.0f) ratio = 1.0f;
  // 緩やかなべき乗圧縮で、叩き方による極端な飛びを抑えつつ強弱を残す
  float compressed = powf(ratio, 0.75f);
  // 有効な叩きは最低 15〜最大 100 にマッピング
  return 15 + (int)(compressed * 85.0f + 0.5f);
}

void startNonBlockingRecalibration(unsigned long nowMs) {
#if VIB_SENSOR_MODE_ANALOG
  recalibrating = true;
  recalStartMs = nowMs;
  recalSum = 0.0;
  recalSqSum = 0.0;
  recalCount = 0;
  capturingTapPeak = false;
  currentTapPeak = 0.0f;
  vibAboveCount = 0;
  tapRearmed = true;
  quietSinceMs = 0;
  highSinceMs = 0;
#if ENABLE_SERIAL_DEBUG
  if (Serial) {
    Serial.println("[CAL] Recalibrating vibration baseline & noise floor...");
  }
#endif
#endif
}

bool checkVibrationTap(unsigned long nowMs) {
#if VIB_SENSOR_MODE_ANALOG
  unsigned long nowUs = micros();
  float dtMs = (lastVibSampleUs == 0) ? 1.0f : (float)(nowUs - lastVibSampleUs) * 0.001f;
  if (dtMs < 0.0f) dtMs = 0.0f;
  if (dtMs > 100.0f) dtMs = 100.0f;
  lastVibSampleUs = nowUs;

  float raw = readVibRaw();

  // ゼロ点＆ノイズフロア再校正中（ノンブロッキングで RECAL_DURATION_MS 間サンプリング）
  if (recalibrating) {
    recalSum += raw;
    recalSqSum += (double)raw * (double)raw;
    recalCount++;
    lastVibDelta = 0.0f;
    if (nowMs - recalStartMs >= RECAL_DURATION_MS && recalCount > 0) {
      double mean = recalSum / (double)recalCount;
      vibBaseline = (float)mean;
      if (ENABLE_VIB_NOISE_FILTER) {
        double var = (recalSqSum / (double)recalCount) - (mean * mean);
        if (var < 0.0) var = 0.0;
        vibNoiseFloor = (float)sqrt(var) * VIB_NOISE_SIGMA_MULT;
        if (vibNoiseFloor > VIB_NOISE_FLOOR_MAX) vibNoiseFloor = VIB_NOISE_FLOOR_MAX;
      } else {
        vibNoiseFloor = 0.0f;
      }
      recalibrating = false;
      lastTapMs = nowMs;  // 校正直後の誤爆を1クールダウン分防止
#if ENABLE_SERIAL_DEBUG
      if (Serial) {
        Serial.print("[CAL] Done! new vibBaseline=");
        Serial.print(vibBaseline, 1);
        Serial.print(" | noiseFloor=");
        Serial.println(vibNoiseFloor, 1);
      }
#endif
    }
    return false;
  }

  float rawDelta = fabs(raw - vibBaseline);
  float delta = ENABLE_VIB_NOISE_FILTER ? (rawDelta - vibNoiseFloor) : rawDelta;
  if (delta < 0.0f) delta = 0.0f;
  lastVibDelta = delta;
  if (delta > vibWindowPeak) {
    vibWindowPeak = delta;
  }

  // ベースラインが大きくズレて張り付き続けた場合は自動再校正で復帰
  if (delta >= vibThreshold) {
    if (highSinceMs == 0) {
      highSinceMs = nowMs;
    } else if (nowMs - highSinceMs >= STUCK_RECAL_MS) {
      startNonBlockingRecalibration(nowMs);
      return false;
    }
  } else {
    highSinceMs = 0;
  }

  // ピーク計測中: TAP_PEAK_WINDOW_MS の間の最大振れ幅を取って強弱を確定
  // （計測中はベースラインを固定してピーク減衰を防ぐ）
  if (capturingTapPeak) {
    if (delta > currentTapPeak) {
      currentTapPeak = delta;
    }
    if (nowMs - tapPeakStartMs >= TAP_PEAK_WINDOW_MS) {
      lastTapPower = computeNormalizedTapPower(currentTapPeak);
      lastTapMs = nowMs;
      capturingTapPeak = false;
      currentTapPeak = 0.0f;
      vibAboveCount = 0;
      tapRearmed = false;
      quietSinceMs = 0;
      return true;
    }
    return false;
  }

  // ハイパス的なベースライン追従:
  // 押さえ方変更や焦電効果によるゆっくりしたドリフトに自動追従し、
  // 叩いた瞬間の急峻な振動だけを delta として抽出する
  float baseAlpha = dtMs / (VIB_BASELINE_TAU_MS + dtMs);
  vibBaseline += (raw - vibBaseline) * baseAlpha;

  // ヒステリシス再武装:
  // 一度しきい値の55%以下に落ち着くまで次の叩きを検知しない（余韻・張り付き連打を防止）
  if (!tapRearmed) {
    if (delta < vibThreshold * VIB_REARM_RATIO) {
      if (quietSinceMs == 0) {
        quietSinceMs = nowMs;
      } else if (nowMs - quietSinceMs >= VIB_REARM_QUIET_MS) {
        tapRearmed = true;
        quietSinceMs = 0;
      }
    } else {
      quietSinceMs = 0;
    }
    vibAboveCount = 0;
    return false;
  }

  // クールダウン中は再検知しない
  if (nowMs - lastTapMs < tapCooldownMs) {
    vibAboveCount = 0;
    return false;
  }

  // しきい値を連続で超えたらピーク計測を開始（単発ノイズによる誤検知を防止）
  int requiredConsecutive = ENABLE_VIB_NOISE_FILTER ? VIB_TRIGGER_CONSECUTIVE : 1;
  if (delta >= vibThreshold) {
    vibAboveCount++;
    if (vibAboveCount >= requiredConsecutive) {
      capturingTapPeak = true;
      tapPeakStartMs = nowMs;
      currentTapPeak = delta;
      vibAboveCount = 0;
    }
    return false;
  }

  // 静止中のみ定常ノイズフロア（PC給電の電源ハム等）をゆっくり自動追従
  if (ENABLE_VIB_NOISE_FILTER && delta < vibThreshold * 0.7f) {
    float nfAlpha = dtMs / (VIB_NOISE_FLOOR_TAU_MS + dtMs);
    float targetFloor = rawDelta * 1.25f;
    if (targetFloor > VIB_NOISE_FLOOR_MAX) targetFloor = VIB_NOISE_FLOOR_MAX;
    vibNoiseFloor += (targetFloor - vibNoiseFloor) * nfAlpha;
  }

  vibAboveCount = 0;
  return false;
#else
  if (nowMs - lastTapMs < tapCooldownMs) {
    return false;
  }
  int state = digitalRead(VIB_DIGITAL_PIN);
  bool triggered = (VIB_DIGITAL_ACTIVE_LOW ? (state == LOW) : (state == HIGH));
  lastVibDelta = triggered ? 1000.0f : 0.0f;
  if (lastVibDelta > vibWindowPeak) vibWindowPeak = lastVibDelta;
  if (triggered) {
    lastTapPower = 50;  // デジタルスイッチは中強度固定
    lastTapMs = nowMs;
    return true;
  }
  return false;
#endif
}

void sampleMic() {
  int v = analogRead(MIC_PIN);
  if (v < micWindowMin) micWindowMin = v;
  if (v > micWindowMax) micWindowMax = v;
}

float finalizeMicWindow() {
  int p2p = (micWindowMax >= micWindowMin) ? (micWindowMax - micWindowMin) : 0;
  lastMicRawP2P = p2p;

  // 次のウィンドウに向けてリセット
  micWindowMin = 4095;
  micWindowMax = 0;

  // ノイズフロア除去 & 0〜1000 へスケーリング
  int effective = p2p - micNoiseFloorRaw;
  if (effective < 0) effective = 0;

  float denom = (float)(micMaxRawP2P - micNoiseFloorRaw);
  if (denom < 1.0f) denom = 1.0f;

  float normalized = ((float)effective / denom) * 1000.0f;
  if (normalized > 1000.0f) normalized = 1000.0f;

  // 高速アタック・緩やかリリースで応援の叫びを扱いやすくする
  float alpha = (normalized > smoothMicLevel) ? MIC_ATTACK_ALPHA : MIC_RELEASE_ALPHA;
  smoothMicLevel += (normalized - smoothMicLevel) * alpha;
  return smoothMicLevel;
}

void sendBlePayload(BLEDevice &central) {
  if (!central || !central.connected()) {
    return;
  }
  // Python側 ble_receiver.py が期待する形式:
  // "<tap_count>,<mic_level>,<tap_power>,<vib_delta_peak>,<mic_raw_p2p>"
  lastSentVibPeak = vibWindowPeak;
  vibWindowPeak = 0.0f;
  char payload[64];
  snprintf(
    payload,
    sizeof(payload),
    "%lu,%d,%d,%d,%d",
    tapCount,
    (int)(smoothMicLevel + 0.5f),
    lastTapPower,
    (int)(lastSentVibPeak + 0.5f),
    lastMicRawP2P
  );
  notifyChar.writeValue(payload);
}

void handleBleCommand(const String &rawCmd, unsigned long nowMs) {
  String cmd = rawCmd;
  cmd.trim();
  if (cmd.startsWith("CAL") || cmd == "C") {
    startNonBlockingRecalibration(nowMs);
    return;
  }
  // "THR:<vibThreshold>,<vibMaxDelta>,<tapCooldownMs>"
  if (cmd.startsWith("THR:")) {
    int c1 = cmd.indexOf(',', 4);
    int c2 = (c1 >= 0) ? cmd.indexOf(',', c1 + 1) : -1;
    if (c1 > 4 && c2 > c1) {
      float thr = cmd.substring(4, c1).toFloat();
      float maxD = cmd.substring(c1 + 1, c2).toFloat();
      long cd = cmd.substring(c2 + 1).toInt();
      if (thr >= 20.0f && thr <= 3000.0f) vibThreshold = thr;
      if (maxD >= vibThreshold + 50.0f && maxD <= 4095.0f) vibMaxDelta = maxD;
      if (cd >= 30 && cd <= 1000) tapCooldownMs = (unsigned long)cd;
#if ENABLE_SERIAL_DEBUG
      if (Serial) {
        Serial.print("[CFG] THR=");
        Serial.print(vibThreshold, 0);
        Serial.print(" MAX=");
        Serial.print(vibMaxDelta, 0);
        Serial.print(" CD=");
        Serial.println(tapCooldownMs);
      }
#endif
    }
    return;
  }
  // "MIC:<noiseFloor>,<maxP2P>"
  if (cmd.startsWith("MIC:")) {
    int c1 = cmd.indexOf(',', 4);
    if (c1 > 4) {
      int nf = cmd.substring(4, c1).toInt();
      int mp = cmd.substring(c1 + 1).toInt();
      if (nf >= 0 && nf <= 2000) micNoiseFloorRaw = nf;
      if (mp >= micNoiseFloorRaw + 50 && mp <= 4095) micMaxRawP2P = mp;
    }
  }
}

void updateStatusLed(bool isConnected, unsigned long nowMs) {
  if (!isConnected) {
    // 接続待ち: 0.5秒ごとに点滅
    if (nowMs - lastLedToggleMs >= 500) {
      lastLedToggleMs = nowMs;
      ledBlinkState = !ledBlinkState;
      digitalWrite(LED_BUILTIN, ledBlinkState ? HIGH : LOW);
    }
  } else {
    // 接続中: 基本点灯、タップ直後 60ms だけ一瞬消灯して反応を可視化
    bool flashOff = (nowMs - lastTapMs < 60);
    digitalWrite(LED_BUILTIN, flashOff ? LOW : HIGH);
  }
}

// =========================================================================
// setup / loop
// =========================================================================
void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(LED_BUILTIN, LOW);

#if ENABLE_SERIAL_DEBUG
  Serial.begin(115200);
#endif

  analogReadResolution(12);  // 0〜4095 (3.3V)

#if !VIB_SENSOR_MODE_ANALOG
  pinMode(VIB_DIGITAL_PIN, VIB_DIGITAL_ACTIVE_LOW ? INPUT_PULLUP : INPUT);
#endif

  // 起動直後に梁の静止時ベースラインを自動取得（起動時は梁に触らない）
  calibrateVibBaseline();

  if (!BLE.begin()) {
#if ENABLE_SERIAL_DEBUG
    Serial.println("ERROR: BLE.begin() failed!");
#endif
    // BLE初期化失敗時は高速点滅で通知
    while (true) {
      digitalWrite(LED_BUILTIN, HIGH);
      delay(100);
      digitalWrite(LED_BUILTIN, LOW);
      delay(100);
    }
  }

  BLE.setLocalName(LOCAL_NAME);
  BLE.setDeviceName(LOCAL_NAME);
  BLE.setAdvertisedService(sumoService);
  sumoService.addCharacteristic(notifyChar);
  sumoService.addCharacteristic(cmdChar);
  BLE.addService(sumoService);

  notifyChar.writeValue("0,0,50,0,0");
  cmdChar.writeValue("");
  BLE.advertise();

#if ENABLE_SERIAL_DEBUG
  Serial.print("TontonSumo Controller started: ");
  Serial.print(LOCAL_NAME);
  Serial.print(" | vibBaseline=");
  Serial.print(vibBaseline, 1);
  Serial.print(" | vibNoiseFloor=");
  Serial.println(vibNoiseFloor, 1);
#endif
}

void loop() {
  // BLEイベント処理（接続・切断・Notify維持）
  BLE.poll();
  BLEDevice central = BLE.central();
  bool isConnected = (central && central.connected());

  // 切断されたら念のため再アドバタイズを明示（リセット不要で再接続できるようにする）
  if (wasConnected && !isConnected) {
    BLE.advertise();
  }
  wasConnected = isConnected;

  unsigned long nowMs = millis();

  // 0. PCからのBLEコマンド確認（"CAL" / "THR:..." / "MIC:..."）
  if (cmdChar.written()) {
    handleBleCommand(cmdChar.value(), nowMs);
  }

  // 1. マイクと振動センサをノンブロッキングで高速サンプリング
  sampleMic();
  if (checkVibrationTap(nowMs)) {
    tapCount++;
    tapPendingNotify = true;
  }

  // 2. マイク計測ウィンドウの定期確定（タップタイミングと独立して常に一定周期で計測）
  if (nowMs - lastMicWindowMs >= NOTIFY_INTERVAL_MS) {
    finalizeMicWindow();
    lastMicWindowMs = nowMs;
  }

  // 3. 定期送信、またはタップ発生直後にBLE送信
  bool intervalElapsed = (nowMs - lastNotifyMs >= NOTIFY_INTERVAL_MS);
  bool immediateTapSend = (tapPendingNotify && (nowMs - lastNotifyMs >= 15));

  if (intervalElapsed || immediateTapSend) {
    if (isConnected) {
      sendBlePayload(central);
    }
    lastNotifyMs = nowMs;
    tapPendingNotify = false;
  }

  // 4. 状態LED更新
  updateStatusLed(isConnected, nowMs);

  // 5. シリアルデバッグ出力（USB接続時の確認・しきい値調整用）
#if ENABLE_SERIAL_DEBUG
  if (Serial && (nowMs - lastDebugMs >= SERIAL_DEBUG_INTERVAL_MS)) {
    lastDebugMs = nowMs;
    Serial.print("BLE:");
    Serial.print(isConnected ? "ON" : "WAIT");
    Serial.print(" | tap:");
    Serial.print(tapCount);
    Serial.print(" | tapPwr:");
    Serial.print(lastTapPower);
    Serial.print(" | vibDelta:");
    Serial.print(lastVibDelta, 1);
    Serial.print(" | micP2P:");
    Serial.print(lastMicRawP2P);
    Serial.print(" | micLvl:");
    Serial.println((int)(smoothMicLevel + 0.5f));
  }
#endif
}
