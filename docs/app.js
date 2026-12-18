"use strict";

/**
 * 息ぴったり！応援トントン相撲 3D — GitHub Pages Web版
 *
 * モード構成:
 *   1. HOME   : モード選択ランチャー（3D土俵ライブ背景）
 *   2. GAME   : キーボード（＋実マイク）3D対戦モード
 *   3. MONITOR: Arduino 2台 BLE接続風 センサ波形・音量・しきい値設定画面
 */
(function (global) {
  const TAU = Math.PI * 2;
  const W = 1280;
  const H = 780;
  const STORAGE_KEY = "tontonsumo_web_settings_v1";

  // =========================================================
  // 1. 設定定数 (python/config.py と同期)
  // =========================================================
  const CFG = {
    BPM: 100.0,
    BEAT_SEC: 60.0 / 100.0,
    MATCH_DURATION_SEC: 45.0,
    CLIMAX_REMAINING_SEC: 10.0,
    COUNTDOWN_BEATS: 4,
    CALIBRATION_DURATION_SEC: 5.0,

    PERFECT_WINDOW_SEC: 0.11,
    GOOD_WINDOW_SEC: 0.21,
    VOICE_SYNC_WINDOW_SEC: 0.22,
    VOICE_POST_GRACE_SEC: 0.16,

    DOHYO_LIMIT: 100.0,
    BASE_PUSH_POWER: 5.2,
    RHYTHM_MULT_PERFECT: 1.3,
    RHYTHM_MULT_GOOD: 1.05,
    RHYTHM_MULT_OFFBEAT: 0.45,
    SYNC_BONUS_MULT: 1.55,
    SYNC_POST_BONUS_ADD: 0.55,
    CHARGE_BONUS_MULT: 1.55,
    CHARGE_BURST_GAUGE_MULT: 2.0,

    TAP_POWER_CAP: 100,
    TAP_POWER_WEAK_MAX: 55,
    TAP_POWER_MIN_MULT: 0.72,
    TAP_POWER_MAX_MULT: 1.35,
    TAP_POWER_MED_THRESHOLD: 45,
    TAP_POWER_STRONG_THRESHOLD: 75,

    MIC_LEVEL_MAX: 1000.0,
    MIC_THRESHOLD_X2: 300.0,
    MIC_THRESHOLD_X3: 680.0,
    VOICE_ONSET_DELTA: 120.0,
    VOICE_RESET_LEVEL: 180.0,
    VOICE_HOLD_FATIGUE_SEC: 0.48,

    BURST_REQUIRED_GAUGE: 3.0,
    BURST_GAUGE_GAIN_NORMAL: 1.0,
    BURST_GAUGE_GAIN_CLIMAX: 1.5,
    BURST_BASE_PUSH: 34.0,
    BURST_NO_VOICE_PUSH: 14.0,
    GUARD_DAMAGE_REDUCTION: 0.65,
  };

  const COL = {
    BG: [20, 24, 38],
    BG_TOP: [16, 20, 34],
    BG_BOT: [30, 36, 56],
    PANEL: [26, 31, 48],
    PANEL_BORDER: [74, 86, 120],
    TEXT_MAIN: [246, 244, 238],
    TEXT_MUTED: [162, 172, 198],
    GOLD: [248, 204, 72],
    GREEN: [74, 218, 140],
    YELLOW: [250, 204, 65],
    CYAN: [82, 214, 248],
    ORANGE: [255, 132, 62],
    RED_WARN: [246, 82, 82],
  };

  const TEAMS = {
    1: {
      name: "赤チーム（東）",
      short: "東・赤",
      deviceName: "tontonsumo_1",
      primary: [228, 72, 72],
      light: [255, 142, 132],
      dark: [138, 32, 38],
      mawashi: [198, 34, 46],
      skin: [236, 186, 150],
    },
    2: {
      name: "青チーム（西）",
      short: "西・青",
      deviceName: "tontonsumo_2",
      primary: [64, 142, 244],
      light: [136, 196, 255],
      dark: [30, 72, 148],
      mawashi: [34, 96, 202],
      skin: [234, 182, 146],
    },
  };

  function defaultTeamSettings(tid) {
    // 実機 settings.json と同じ個体差イメージをデフォルトに採用
    if (tid === 1) {
      return {
        vib_threshold: 480,
        vib_max_delta: 750,
        tap_cooldown_ms: 110,
        mic_threshold_x2: 300,
        mic_threshold_x3: 680,
        mic_noise_floor_raw: 60,
        mic_max_raw_p2p: 1600,
      };
    }
    return {
      vib_threshold: 160,
      vib_max_delta: 600,
      tap_cooldown_ms: 110,
      mic_threshold_x2: 300,
      mic_threshold_x3: 680,
      mic_noise_floor_raw: 60,
      mic_max_raw_p2p: 1600,
    };
  }

  function defaultAudioSettings() {
    return { beat_volume: 100, se_volume: 85 };
  }

  function loadSettings() {
    const team = { 1: defaultTeamSettings(1), 2: defaultTeamSettings(2) };
    const audio = defaultAudioSettings();
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return { team, audio };
      const parsed = JSON.parse(raw);
      for (const tid of [1, 2]) {
        const src = parsed[String(tid)];
        if (src && typeof src === "object") {
          for (const k of Object.keys(team[tid])) {
            if (typeof src[k] === "number" && Number.isFinite(src[k])) {
              team[tid][k] = src[k];
            }
          }
        }
      }
      if (parsed.audio && typeof parsed.audio === "object") {
        for (const k of Object.keys(audio)) {
          if (typeof parsed.audio[k] === "number" && Number.isFinite(parsed.audio[k])) {
            audio[k] = Math.max(0, Math.min(100, parsed.audio[k]));
          }
        }
      }
    } catch (_e) {
      // Ignore storage errors
    }
    return { team, audio };
  }

  function saveSettings(team, audio) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ 1: team[1], 2: team[2], audio }));
    } catch (_e) {
      // Ignore storage errors
    }
  }

  // =========================================================
  // 2. 描画ユーティリティ
  // =========================================================
  const FONT_FAMILY =
    '"Hiragino Sans", "Hiragino Kaku Gothic ProN", "Yu Gothic", "Meiryo", system-ui, -apple-system, sans-serif';

  function fontStr(size, bold = false) {
    return `${bold ? "700" : "500"} ${size}px ${FONT_FAMILY}`;
  }

  function roundRectPath(ctx, x, y, w, h, r) {
    const rad = Math.min(r, w * 0.5, h * 0.5);
    ctx.beginPath();
    ctx.moveTo(x + rad, y);
    ctx.arcTo(x + w, y, x + w, y + h, rad);
    ctx.arcTo(x + w, y + h, x, y + h, rad);
    ctx.arcTo(x, y + h, x, y, rad);
    ctx.arcTo(x, y, x + w, y, rad);
    ctx.closePath();
  }

  function fillRoundRect(ctx, x, y, w, h, r, fillCol, alpha = 1) {
    roundRectPath(ctx, x, y, w, h, r);
    ctx.fillStyle = rgbStr(fillCol, alpha);
    ctx.fill();
  }

  function strokeRoundRect(ctx, x, y, w, h, r, strokeCol, lineWidth = 1, alpha = 1) {
    roundRectPath(ctx, x, y, w, h, r);
    ctx.strokeStyle = rgbStr(strokeCol, alpha);
    ctx.lineWidth = lineWidth;
    ctx.stroke();
  }

  function drawText(ctx, text, x, y, size, color, opts = {}) {
    ctx.font = fontStr(size, !!opts.bold);
    ctx.fillStyle = rgbStr(color, opts.alpha ?? 1);
    ctx.textAlign = opts.align || "left";
    ctx.textBaseline = opts.baseline || "top";
    if (opts.shadow) {
      ctx.fillStyle = "rgba(10,12,20,0.85)";
      ctx.fillText(text, x + 2, y + 2);
      ctx.fillStyle = rgbStr(color, opts.alpha ?? 1);
    }
    ctx.fillText(text, x, y);
  }

  function measureTextW(ctx, text, size, bold = false) {
    ctx.font = fontStr(size, bold);
    return ctx.measureText(text).width;
  }

  function computeCheerTier(micLevel, x2Thr, x3Thr) {
    if (micLevel >= x3Thr) return 3;
    if (micLevel >= x2Thr) return 2;
    return 1;
  }

  function cheerLabel(tier) {
    if (tier === 3) return "全力シャウト!!";
    if (tier === 2) return "応援パワー!";
    return "通常";
  }

  function cheerColor(tier) {
    if (tier === 3) return COL.ORANGE;
    if (tier === 2) return COL.YELLOW;
    return COL.GREEN;
  }

  function tapStrengthLabel(power) {
    if (power >= CFG.TAP_POWER_STRONG_THRESHOLD) return ["強", COL.ORANGE];
    if (power >= CFG.TAP_POWER_MED_THRESHOLD) return ["中", COL.YELLOW];
    return ["弱", COL.TEXT_MUTED];
  }

  // =========================================================
  // 3. チーム状態クラス
  // =========================================================
  class TeamState {
    constructor(teamId) {
      this.teamId = teamId;
      // Arduino BLE シミュレーション状態
      this.bleStatus = "connected"; // connected | scanning | connecting | disconnected
      this.bleDetail = TEAMS[teamId].deviceName;
      this.bleReconnectTimer = 0;

      // センサ生値 & 波形バッファ
      this.micLevel = 35;
      this.smoothMic = 35;
      this.micRawP2p = 95;
      this.vibDeltaPeak = 28;
      this.recentVibMax = 28;
      this.recentVibMaxTimer = 0;
      this.lastTapPower = 0;
      this.vibHistory = new Array(110).fill(28);
      this.simVibEnv = 0;
      this.simCooldownUntil = 0;
      this.simMicBoost = 0;
      this.simMicHoldTimer = 0;

      this.monitorTaps = 0;
      this.tapFlashTimer = 0;

      // 個人差キャリブレーション
      this.tapCalibPeak = 95.0;
      this.micCalibPeak = 820.0;
      this.calibSamplesTap = [];
      this.calibSamplesMic = [];

      this.resetForMatch();
    }

    resetForMatch() {
      this.voiceActive = false;
      this.voiceHoldTime = 0;
      this.voiceFatigued = false;
      this.lastVoiceOnsetTime = -10;
      this.lastVoiceOnsetUsed = true;
      this.voiceFlashTimer = 0;
      this.micBaseline = 40;

      this.lastConsumedBeat = -999;
      this.lastAnyTapBeat = -999;
      this.lastTapTime = -10;
      this.chargeReady = false;
      this.burstGauge = 0;
      this.syncStreak = 0;
      this.pendingSync = null;

      this.hopTimer = 0;
      this.hopPower = 0;
      this.lunge = 0;
      this.armPunch = 0;
      this.crouchGuard = 0;
      this.hurtRecoil = 0;

      this.lastJudgeText = "";
      this.lastJudgeColor = COL.GOLD;
      this.lastJudgeTimer = 0;

      this.rhythmFxGrade = "";
      this.rhythmFxLabel = "";
      this.rhythmFxSub = "";
      this.rhythmFxColor = COL.GOLD;
      this.rhythmFxTimer = 0;
      this.rhythmFxMaxTime = 0.65;
      this.rhythmFxOffset = 0;
      this.beatResults = new Map();

      this.matchTaps = 0;
      this.tapAttempts = 0;
      this.rhythmHits = 0;
      this.syncSuccesses = 0;
      this.maxSyncStreak = 0;
      this.chargedHits = 0;
      this.burstSuccesses = 0;
      this.guardSuccesses = 0;
      this.voiceOnsetsTotal = 0;
      this.voiceMissedOrFatigued = 0;
      this.spamTaps = 0;
      this.recentSyncWindow = [];
    }

    get syncRatePct() {
      if (this.recentSyncWindow.length === 0) return 0;
      const hits = this.recentSyncWindow.filter(Boolean).length;
      return Math.round((100 * hits) / this.recentSyncWindow.length);
    }

    get overallSyncPct() {
      if (this.tapAttempts <= 0) return 0;
      return Math.round((100 * this.syncSuccesses) / this.tapAttempts);
    }

    recordSyncResult(ok) {
      this.recentSyncWindow.push(ok);
      if (this.recentSyncWindow.length > 8) this.recentSyncWindow.shift();
    }

    computeTitle(isWinner) {
      const pct = this.overallSyncPct;
      if (this.syncSuccesses >= 4 && pct >= 68) {
        return ["阿吽の呼吸", `シンクロ率 ${pct}%！完璧なコンビネーション！`];
      }
      if (this.burstSuccesses >= 2) {
        return ["どすこい演奏家", `必殺バースト ${this.burstSuccesses} 回炸裂！`];
      }
      if (this.guardSuccesses >= 1) {
        return ["鉄壁の踏ん張り", `相手の必殺技を ${this.guardSuccesses} 回見事に耐えた！`];
      }
      if (this.chargedHits >= 3 && this.chargedHits >= Math.max(1, this.rhythmHits) * 0.35) {
        return ["一撃必殺", `ため攻撃 ${this.chargedHits} 回！狙い澄ました一撃！`];
      }
      if (this.voiceMissedOrFatigued >= 4 && pct < 45) {
        return ["空回り応援団", "声は立派だがタイミングがズレがち！？"];
      }
      if (this.spamTaps >= 6) {
        return ["暴走連打マシーン", `連打無効 ${this.spamTaps} 回！リズムを聴こう！`];
      }
      if (isWinner) {
        return ["土俵の覇者", "堂々たる相撲で勝利を掴んだ！"];
      }
      return ["熱血チャレンジャー", "次は息を合わせてリベンジだ！"];
    }
  }

  // =========================================================
  // 4. メインアプリケーション
  // =========================================================
  class TontonSumoWebApp {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.setupHiDPI();

      const saved = loadSettings();
      this.teamSettings = saved.team;
      this.audioSettings = saved.audio;
      this.tuneTarget = 1; // 1 | 2 | 0 (both)

      this.screenMode = "HOME"; // HOME | GAME | MONITOR
      this.phase = "READY"; // READY | CALIBRATING | COUNTDOWN | FIGHTING | FINISHED

      this.sound = new SoundBank();
      this.sound.setVolumes(this.audioSettings.beat_volume, this.audioSettings.se_volume);
      this.mic = new BrowserMicInput();
      this.renderer = new Renderer3D(W, H, 44.0);

      this.teams = { 1: new TeamState(1), 2: new TeamState(2) };
      this.keysDown = new Set();

      // 試合状態
      this.animTime = 0;
      this.songTime = 0;
      this.countdownElapsed = 0;
      this.calibElapsed = 0;
      this.matchElapsed = 0;
      this.finishTimer = 0;
      this.winner = null;
      this.winReason = "";
      this.lastBeatIndex = -1;
      this.beatPulse = 0;
      this.position = 0;
      this.displayPosition = 0;

      // 3D 物理演出
      this.dohyoBounce = 0;
      this.dohyoBounceVel = 0;
      this.dohyoTilt = 0;
      this.dohyoTiltVel = 0;
      this.camShake = 0;
      this.camZoom = 0;

      this.burst = null;
      this.burstCooldownUntilBeat = -1;
      this.particles = [];
      this.shockwaves = [];
      this.banners = [];

      // UI & トースト
      this.toastText = "";
      this.toastTimer = 0;
      this.clickables = [];
      this.mousePos = { x: -1, y: -1 };

      // Arduino BLE シミュレーション用タイマー
      this.simAutoWave = true; // 設定画面での自動波形デモ
      this.simSampleAccum = 0;
      this.simNextTapTime = { 1: 0.9, 2: 1.45 };
      this.simNextVoiceTime = { 1: 1.9, 2: 2.8 };

      this._bindEvents();
      this._lastFrameMs = performance.now();
      requestAnimationFrame((ts) => this._loop(ts));
    }

    setupHiDPI() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.canvas.width = Math.round(W * dpr);
      this.canvas.height = Math.round(H * dpr);
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    get remainingSec() {
      return Math.max(0, CFG.MATCH_DURATION_SEC - this.matchElapsed);
    }

    get isClimax() {
      return this.phase === "FIGHTING" && this.remainingSec <= CFG.CLIMAX_REMAINING_SEC;
    }

    showToast(text, duration = 2.0) {
      this.toastText = text;
      this.toastTimer = duration;
    }

    switchScreen(mode) {
      this.screenMode = mode;
      if (mode === "GAME") {
        this.resetToReady();
      } else if (mode === "MONITOR") {
        // 設定画面に入ったとき波形が見やすいよう初期パルスを少し整える
        this.simNextTapTime[1] = this.animTime + 0.55;
        this.simNextTapTime[2] = this.animTime + 1.1;
      }
    }

    // ---------------------------------------------------------
    // 実マイク制御
    // ---------------------------------------------------------
    async cycleMicTarget() {
      this.sound.ensureContext();
      const order = ["off", "team1", "team2", "both"];
      const cur = this.mic.active ? this.mic.target : "off";
      const next = order[(order.indexOf(cur) + 1) % order.length];
      await this.setMicTarget(next);
    }

    async setMicTarget(target) {
      this.sound.ensureContext();
      if (target === "off") {
        this.mic.disable();
        this.showToast("ブラウザ実マイクを OFF にしました（[W]/[O] キーで掛け声）", 1.8);
        return;
      }
      const ok = await this.mic.enable(target);
      if (!ok) {
        this.showToast(this.mic.error || "マイクを起動できませんでした", 2.4);
        return;
      }
      const labels = {
        team1: "東・赤チーム",
        team2: "西・青チーム",
        both: "両チーム共通",
      };
      this.showToast(`実マイク ON（${labels[target]} の応援係に接続）`, 2.0);
    }

    micStatusShort() {
      if (this.mic.connecting) return "マイク準備中...";
      if (!this.mic.active) return "実マイク: OFF";
      if (this.mic.target === "team1") return "実マイク: 東・赤";
      if (this.mic.target === "team2") return "実マイク: 西・青";
      return "実マイク: 両チーム";
    }

    isTeamUsingRealMic(tid) {
      if (!this.mic.active) return false;
      if (this.mic.target === "both") return true;
      return (tid === 1 && this.mic.target === "team1") || (tid === 2 && this.mic.target === "team2");
    }

    // ---------------------------------------------------------
    // 設定・音量・擬似Arduino操作
    // ---------------------------------------------------------
    _activeTuneTeamIds() {
      return this.tuneTarget === 0 ? [1, 2] : [this.tuneTarget];
    }

    setTuneTarget(tid) {
      this.tuneTarget = tid;
    }

    adjustSetting(key, delta, minVal, maxVal, syncBle = true) {
      for (const tid of this._activeTuneTeamIds()) {
        const s = this.teamSettings[tid];
        s[key] = Math.max(minVal, Math.min(maxVal, s[key] + delta));
        if (s.vib_max_delta <= s.vib_threshold + 60) {
          s.vib_max_delta = Math.min(3500, s.vib_threshold + 60);
        }
        if (s.mic_threshold_x3 <= s.mic_threshold_x2 + 40) {
          s.mic_threshold_x3 = Math.min(980, s.mic_threshold_x2 + 40);
        }
      }
      saveSettings(this.teamSettings, this.audioSettings);
      if (syncBle) {
        this.pushSettingsToArduinoSim(this.tuneTarget === 0 ? null : this.tuneTarget, true);
      }
    }

    adjustAudioSetting(key, delta, testSound = null) {
      const cur = this.audioSettings[key] ?? 100;
      const next = Math.max(0, Math.min(100, cur + delta));
      this.audioSettings[key] = next;
      this.sound.setVolumes(this.audioSettings.beat_volume, this.audioSettings.se_volume);
      saveSettings(this.teamSettings, this.audioSettings);
      if (testSound) {
        this.sound.muted = false;
        this.sound.play(testSound);
      }
      const lbl = key === "beat_volume" ? "リズム音(ピッ)" : "効果音(SE)";
      this.showToast(`${lbl}: ${Math.round(next)}%`, 1.1);
    }

    toggleMute() {
      this.sound.muted = !this.sound.muted;
      this.showToast(this.sound.muted ? "音声をミュートにしました" : "音声 ON にしました", 1.2);
    }

    resetSettingsDefault() {
      for (const tid of this._activeTuneTeamIds()) {
        this.teamSettings[tid] = defaultTeamSettings(tid);
      }
      saveSettings(this.teamSettings, this.audioSettings);
      this.pushSettingsToArduinoSim(this.tuneTarget === 0 ? null : this.tuneTarget, false);
      const who = this.tuneTarget === 0 ? "両チーム" : TEAMS[this.tuneTarget].name;
      this.showToast(`${who} のしきい値を初期値に戻しました`, 1.8);
    }

    copySettingsToOtherTeam() {
      if (this.tuneTarget !== 1 && this.tuneTarget !== 2) return;
      const src = this.tuneTarget;
      const dst = src === 1 ? 2 : 1;
      this.teamSettings[dst] = { ...this.teamSettings[src] };
      saveSettings(this.teamSettings, this.audioSettings);
      this.pushSettingsToArduinoSim(dst, false);
      this.showToast(`${TEAMS[src].short} の設定を ${TEAMS[dst].short} へコピーしました`, 1.8);
    }

    pushSettingsToArduinoSim(teamId = null, quiet = false) {
      if (quiet) return;
      if (teamId === null) {
        const s1 = this.teamSettings[1];
        const s2 = this.teamSettings[2];
        this.showToast(
          `BLE Write 完了: 東(VIB:${s1.vib_threshold}/${s1.vib_max_delta}) 西(VIB:${s2.vib_threshold}/${s2.vib_max_delta})`,
          2.0
        );
      } else {
        const s = this.teamSettings[teamId];
        this.showToast(
          `BLE Write → ${TEAMS[teamId].deviceName}: VIB:${s.vib_threshold},${s.vib_max_delta},${s.tap_cooldown_ms}`,
          1.8
        );
      }
    }

    calibrateSensorsSim(teamId = null) {
      const targets = teamId ? [teamId] : [1, 2];
      for (const tid of targets) {
        const t = this.teams[tid];
        t.simVibEnv = 0;
        t.vibDeltaPeak = 18;
        t.recentVibMax = 24;
        t.vibHistory = new Array(110).fill(18);
      }
      this.sound.play("charge");
      if (teamId === null) {
        this.showToast("両台の振動センサへゼロ点校正 (CAL) を送信しました！", 1.8);
      } else {
        this.showToast(`${TEAMS[teamId].name} (${TEAMS[teamId].deviceName}) へゼロ点校正 (CAL) を送信！`, 1.6);
      }
    }

    toggleSimulatedBleConnection(teamId) {
      const t = this.teams[teamId];
      if (t.bleStatus === "connected") {
        t.bleStatus = "disconnected";
        t.bleDetail = "切断中（クリックで再接続）";
        t.bleReconnectTimer = 0;
        this.showToast(`${TEAMS[teamId].deviceName} の擬似BLE接続を切断しました`, 1.5);
      } else {
        t.bleStatus = "scanning";
        t.bleDetail = `${TEAMS[teamId].deviceName} を探索中...`;
        t.bleReconnectTimer = 1.1;
        this.showToast(`${TEAMS[teamId].deviceName} へ再接続中...`, 1.2);
      }
    }

    injectSimulatedTap(teamId, strengthLevel = "strong") {
      const t = this.teams[teamId];
      if (t.bleStatus !== "connected") return;
      const s = this.teamSettings[teamId];
      let peak;
      if (strengthLevel === "weak") {
        peak = s.vib_threshold * 1.12 + 40;
      } else if (strengthLevel === "med") {
        peak = s.vib_threshold + (s.vib_max_delta - s.vib_threshold) * 0.58;
      } else {
        peak = s.vib_max_delta * 1.08 + 60;
      }
      t.simVibEnv = Math.max(t.simVibEnv, Math.min(3400, peak));
    }

    // ---------------------------------------------------------
    // 個人差キャリブレーション・試合フロー
    // ---------------------------------------------------------
    startPersonalCalibration() {
      this.sound.ensureContext();
      this.phase = "CALIBRATING";
      this.calibElapsed = 0;
      for (const tid of [1, 2]) {
        this.teams[tid].calibSamplesTap = [];
        this.teams[tid].calibSamplesMic = [];
      }
    }

    finishPersonalCalibration() {
      for (const tid of [1, 2]) {
        const t = this.teams[tid];
        if (t.calibSamplesTap.length > 0) {
          t.tapCalibPeak = Math.max(40, Math.min(100, Math.max(...t.calibSamplesTap)));
        }
        if (t.calibSamplesMic.length > 0) {
          t.micCalibPeak = Math.max(350, Math.min(1000, Math.max(...t.calibSamplesMic)));
        }
      }
      this.phase = "READY";
      this._addBanner(W * 0.5, 220, "個人差キャリブレーション完了！", COL.GREEN, 30);
      this.sound.play("sync");
    }

    startMatch() {
      this.sound.ensureContext();
      this.phase = "COUNTDOWN";
      this.countdownElapsed = 0;
      this.songTime = -CFG.COUNTDOWN_BEATS * CFG.BEAT_SEC;
      this.lastBeatIndex = -CFG.COUNTDOWN_BEATS - 1;
      this.matchElapsed = 0;
      this.finishTimer = 0;
      this.winner = null;
      this.winReason = "";
      this.position = 0;
      this.displayPosition = 0;
      this.burst = null;
      this.burstCooldownUntilBeat = -1;
      this.particles = [];
      this.shockwaves = [];
      this.banners = [];
      this.teams[1].resetForMatch();
      this.teams[2].resetForMatch();
    }

    resetToReady() {
      this.phase = "READY";
      this.countdownElapsed = 0;
      this.matchElapsed = 0;
      this.winner = null;
      this.winReason = "";
      this.finishTimer = 0;
      this.position = 0;
      this.displayPosition = 0;
      this.burst = null;
      this.teams[1].resetForMatch();
      this.teams[2].resetForMatch();
    }

    _finishMatch(winner, reason) {
      if (this.phase === "FINISHED") return;
      this.phase = "FINISHED";
      this.winner = winner;
      this.winReason = reason;
      this.finishTimer = 0;
      this.burst = null;
      this.camShake = 0.55;
      this.sound.play("win");
      const cx = (this.displayPosition / CFG.DOHYO_LIMIT) * 3.1;
      const winCol = winner === 1 || winner === 2 ? TEAMS[winner].primary : COL.GOLD;
      this._spawnSparks3D(cx, 1.4, 0, 48, winCol);
    }

    // ---------------------------------------------------------
    // 音声立ち上がり検出（叫びっぱなし対策）
    // ---------------------------------------------------------
    _voiceOnsetThreshold(teamId) {
      const tsX2 = this.teamSettings[teamId].mic_threshold_x2;
      return Math.max(140, Math.min(650, tsX2 * 0.88));
    }

    _normalizeTapPower(team, rawPower) {
      const scaled = (rawPower / Math.max(40, team.tapCalibPeak)) * 100;
      return Math.max(10, Math.min(CFG.TAP_POWER_CAP, Math.round(scaled)));
    }

    _normalizeMic(team, rawMic) {
      const scaled = (rawMic / Math.max(350, team.micCalibPeak)) * 850;
      return Math.max(0, Math.min(CFG.MIC_LEVEL_MAX, scaled));
    }

    _updateVoiceDetector(team, dt) {
      const now = this.songTime;
      const mic = this._normalizeMic(team, team.micLevel);
      const onsetAbs = this._voiceOnsetThreshold(team.teamId);
      const resetLvl = Math.min(CFG.VOICE_RESET_LEVEL, onsetAbs * 0.68);

      if (this.phase === "CALIBRATING" && team.micLevel > 120) {
        team.calibSamplesMic.push(team.micLevel);
      }

      if (team.voiceFlashTimer > 0) {
        team.voiceFlashTimer = Math.max(0, team.voiceFlashTimer - dt);
      }

      if (mic <= resetLvl) {
        if (team.voiceActive && !team.lastVoiceOnsetUsed && this.phase === "FIGHTING") {
          team.voiceMissedOrFatigued += 1;
        }
        team.voiceActive = false;
        team.voiceFatigued = false;
        team.voiceHoldTime = 0;
        team.micBaseline += (mic - team.micBaseline) * Math.min(1, dt * 6);
        return;
      }

      if (!team.voiceActive) {
        const isSpike =
          mic >= onsetAbs && (mic - team.micBaseline >= CFG.VOICE_ONSET_DELTA || mic >= onsetAbs * 1.15);
        if (isSpike) {
          team.voiceActive = true;
          team.voiceHoldTime = 0;
          team.voiceFatigued = false;
          this._onVoiceOnset(team, now);
        }
      } else {
        team.voiceHoldTime += dt;
        if (team.voiceHoldTime >= CFG.VOICE_HOLD_FATIGUE_SEC && !team.voiceFatigued) {
          team.voiceFatigued = true;
          if (this.phase === "FIGHTING") {
            team.voiceMissedOrFatigued += 1;
            this._setTeamJudge(team, "叫びっぱなし！息継ぎ！", COL.RED_WARN);
          }
        }
      }
    }

    _onVoiceOnset(team, now) {
      team.lastVoiceOnsetTime = now;
      team.lastVoiceOnsetUsed = false;
      team.voiceFlashTimer = 0.28;
      if (this.phase === "FIGHTING") {
        team.voiceOnsetsTotal += 1;
      }

      // 必殺技 Step 3
      if (this.phase === "FIGHTING" && this.burst && !this.burst.resolved) {
        const step3Time = (this.burst.startBeat + 3) * CFG.BEAT_SEC;
        if (Math.abs(now - step3Time) <= CFG.GOOD_WINDOW_SEC + 0.06) {
          if (team.teamId === this.burst.attackerId) {
            this.burst.step3VoiceOk = true;
            team.lastVoiceOnsetUsed = true;
            this._checkBurstStep3Immediate();
            return;
          }
          if (team.teamId === this.burst.defenderId && this.burst.guardRestOk) {
            this.burst.guardVoiceOk = true;
            team.lastVoiceOnsetUsed = true;
            this._checkGuardCompletion();
            return;
          }
        }
      }

      // 後追い掛け声
      if (this.phase === "FIGHTING" && team.pendingSync) {
        const pend = team.pendingSync;
        if (now <= pend.expireTime) {
          team.pendingSync = null;
          team.lastVoiceOnsetUsed = true;
          this._applyPostSyncBonus(team, pend);
        }
      }
    }

    // ---------------------------------------------------------
    // 叩きイベント処理
    // ---------------------------------------------------------
    setRhythmFx(team, grade, label, sub, color, offset = 0, beatIdx = null, duration = 0.68) {
      team.rhythmFxGrade = grade;
      team.rhythmFxLabel = label;
      team.rhythmFxSub = sub;
      team.rhythmFxColor = color;
      team.rhythmFxTimer = duration;
      team.rhythmFxMaxTime = duration;
      team.rhythmFxOffset = offset;
      if (beatIdx !== null) {
        team.beatResults.set(beatIdx, grade);
      }
    }

    triggerTap(teamId, tapPower = 62) {
      this.sound.ensureContext();
      const team = this.teams[teamId];
      const now = this.songTime;
      const clampedRaw = Math.max(0, Math.min(100, Math.round(tapPower)));
      const power = this._normalizeTapPower(team, clampedRaw);

      team.lastTapPower = clampedRaw;
      team.lastTapTime = now;
      team.tapFlashTimer = 0.25;
      team.monitorTaps += 1;

      if (this.screenMode === "MONITOR") {
        this.sound.play(clampedRaw >= 75 ? "tap_strong" : "tap");
        return;
      }

      if (this.phase === "CALIBRATING") {
        team.calibSamplesTap.push(clampedRaw);
        this._animateTap(team, power, false);
        this.sound.play("tap");
        return;
      }

      if (this.screenMode !== "GAME" || this.phase !== "FIGHTING") {
        this._animateTap(team, power, false);
        this.sound.play("tap");
        return;
      }

      const nearestBeat = Math.round(now / CFG.BEAT_SEC);
      const offset = now - nearestBeat * CFG.BEAT_SEC;
      const absOffset = Math.abs(offset);

      if (this.burst && !this.burst.resolved) {
        if (this._handleTapDuringBurst(team, power, nearestBeat, absOffset, now)) {
          return;
        }
      }

      const prevAnyTapBeat = team.lastAnyTapBeat;
      team.lastAnyTapBeat = nearestBeat;
      if (nearestBeat === team.lastConsumedBeat) {
        team.spamTaps += 1;
        this._setTeamJudge(team, "連打無効！(1拍1回)", COL.TEXT_MUTED);
        this.setRhythmFx(team, "SPAM", "不可", "連打!", COL.RED_WARN, offset, null, 0.52);
        this._animateTap(team, 20, false);
        return;
      }

      team.matchTaps += 1;
      team.tapAttempts += 1;

      let grade;
      let rhythmMult;
      if (absOffset <= CFG.PERFECT_WINDOW_SEC) {
        grade = "PERFECT";
        rhythmMult = CFG.RHYTHM_MULT_PERFECT;
      } else if (absOffset <= CFG.GOOD_WINDOW_SEC) {
        grade = "GOOD";
        rhythmMult = CFG.RHYTHM_MULT_GOOD;
      } else {
        grade = "OFF";
        rhythmMult = CFG.RHYTHM_MULT_OFFBEAT;
      }

      team.lastConsumedBeat = nearestBeat;
      const strengthMult =
        CFG.TAP_POWER_MIN_MULT + (power / 100) * (CFG.TAP_POWER_MAX_MULT - CFG.TAP_POWER_MIN_MULT);

      if (grade === "OFF") {
        team.chargeReady = false;
        team.syncStreak = 0;
        team.recordSyncResult(false);
        const push = CFG.BASE_PUSH_POWER * rhythmMult * strengthMult;
        this._applyPush(teamId, push);
        this._animateTap(team, power, false);
        this.sound.play("tap");
        this._setTeamJudge(team, `リズム外れ +${push.toFixed(1)}`, COL.TEXT_MUTED);
        const subDir = offset < 0 ? "早い←" : "→遅い";
        this.setRhythmFx(team, "MISS", "不可", subDir, COL.RED_WARN, offset, nearestBeat);
        return;
      }

      team.rhythmHits += 1;

      const wasCharged =
        team.chargeReady || (nearestBeat >= 1 && prevAnyTapBeat < nearestBeat - 1 && !this.burst);
      team.chargeReady = false;
      const chargeMult = wasCharged ? CFG.CHARGE_BONUS_MULT : 1.0;
      if (wasCharged) team.chargedHits += 1;

      const basePush = CFG.BASE_PUSH_POWER * rhythmMult * strengthMult * chargeMult;

      const voiceDt = Math.abs(now - team.lastVoiceOnsetTime);
      const hasFreshVoice =
        !team.lastVoiceOnsetUsed && !team.voiceFatigued && voiceDt <= CFG.VOICE_SYNC_WINDOW_SEC;

      const timingSub = absOffset <= 0.045 ? "ビタ!!" : offset < 0 ? "早い" : "遅い";
      if (hasFreshVoice) {
        team.lastVoiceOnsetUsed = true;
        team.pendingSync = null;
        const totalPush = basePush * CFG.SYNC_BONUS_MULT;
        this._applyPush(teamId, totalPush);
        this._rewardSyncSuccess(team, totalPush, wasCharged);
        this._animateTap(team, power, true);
        this.sound.play("sync");
        const lbl = grade === "PERFECT" ? "良!! 息ぴったり!" : "可! 息ぴったり!";
        this.setRhythmFx(team, "SYNC", lbl, timingSub, COL.GOLD, offset, nearestBeat, 0.75);
      } else {
        this._applyPush(teamId, basePush);
        this._animateTap(team, power, false);
        this.sound.play(wasCharged || power >= 75 ? "tap_strong" : "tap");
        team.pendingSync = {
          tapTime: now,
          expireTime: now + CFG.VOICE_POST_GRACE_SEC,
          basePush,
          wasCharged,
          rhythmGrade: grade,
        };
        const tag = wasCharged ? "ため強打!" : grade === "PERFECT" ? "ビタ押し!" : "ドン!";
        const col = wasCharged ? COL.GOLD : TEAMS[teamId].light;
        this._setTeamJudge(team, `${tag} +${basePush.toFixed(1)}`, col);
        if (grade === "PERFECT") {
          this.setRhythmFx(team, "PERFECT", "良!!", wasCharged ? "ため!" : timingSub, COL.GOLD, offset, nearestBeat);
        } else {
          this.setRhythmFx(team, "GOOD", "可!", timingSub, COL.CYAN, offset, nearestBeat);
        }
      }
    }

    _applyPostSyncBonus(team, pend) {
      const bonusPush = pend.basePush * CFG.SYNC_POST_BONUS_ADD;
      const totalPush = pend.basePush + bonusPush;
      this._applyPush(team.teamId, bonusPush);
      this._rewardSyncSuccess(team, totalPush, pend.wasCharged);
      const lbl = pend.rhythmGrade === "PERFECT" ? "良!! 息ぴったり!" : "可! 息ぴったり!";
      this.setRhythmFx(
        team,
        "SYNC",
        lbl,
        "声シンクロ!",
        COL.GOLD,
        team.rhythmFxOffset,
        team.lastConsumedBeat,
        0.75
      );
      this.sound.play("sync");
    }

    _rewardSyncSuccess(team, totalPush, wasCharged) {
      team.syncSuccesses += 1;
      team.syncStreak += 1;
      team.maxSyncStreak = Math.max(team.maxSyncStreak, team.syncStreak);
      team.recordSyncResult(true);

      let gain = this.isClimax ? CFG.BURST_GAUGE_GAIN_CLIMAX : CFG.BURST_GAUGE_GAIN_NORMAL;
      if (wasCharged) gain *= CFG.CHARGE_BURST_GAUGE_MULT;
      team.burstGauge = Math.min(CFG.BURST_REQUIRED_GAUGE, team.burstGauge + gain);

      const cx = (this.displayPosition / CFG.DOHYO_LIMIT) * 3.1;
      this._spawnShockwave3D(cx, 0.35, 0, 2.8, COL.GOLD);
      this._spawnSparks3D(cx, 1.3, 0, 18, COL.GOLD);
      this.camShake = Math.max(this.camShake, wasCharged ? 0.24 : 0.16);

      const prefix = wasCharged ? "ため息ぴったり(2倍)!!" : "息ぴったり!!";
      this._setTeamJudge(team, `${prefix} ${team.syncStreak}連 +${totalPush.toFixed(1)}`, COL.GOLD);
      this._tryStartBurstFor(team.teamId);
    }

    _tryStartBurstFor(teamId) {
      if (this.phase !== "FIGHTING" || this.burst) return;
      const team = this.teams[teamId];
      if (team.burstGauge < CFG.BURST_REQUIRED_GAUGE - 1e-6) return;
      const currentBeat = Math.max(0, Math.floor(this.songTime / CFG.BEAT_SEC));
      if (currentBeat < this.burstCooldownUntilBeat) return;

      const startBeat = currentBeat + 2;
      const defenderId = teamId === 1 ? 2 : 1;
      this.burst = {
        attackerId: teamId,
        defenderId,
        startBeat,
        stepStatus: ["pending", "pending", "pending", "pending"],
        step3TapOk: false,
        step3VoiceOk: false,
        guardRestOk: true,
        guardTapOk: false,
        guardVoiceOk: false,
        guardSucceeded: false,
        resolved: false,
      };
      this.teams[1].pendingSync = null;
      this.teams[2].pendingSync = null;
      this.teams[1].chargeReady = false;
      this.teams[2].chargeReady = false;
      this.sound.play("burst_cue");
      this._addBanner(W * 0.5, 195, `${TEAMS[teamId].name} どすこいバースト予告!!`, TEAMS[teamId].light, 34);
    }

    _handleTapDuringBurst(team, power, nearestBeat, absOffset, now) {
      const b = this.burst;
      const step = nearestBeat - b.startBeat;

      if (step < 0) {
        if (team.teamId === b.attackerId) {
          this._setTeamJudge(team, "待って！合図から！", COL.ORANGE);
          return true;
        }
        return false;
      }

      if (team.teamId === b.attackerId) {
        const offsetB = now - nearestBeat * CFG.BEAT_SEC;
        if (step === 0 || step === 1) {
          if (b.stepStatus[step] === "pending") {
            if (absOffset <= CFG.GOOD_WINDOW_SEC) {
              b.stepStatus[step] = "ok";
              this._animateTap(team, 85, true);
              this.sound.play("tap_strong");
              this._setTeamJudge(team, `ドン！ (${step + 1}/2)`, COL.GOLD);
              this.setRhythmFx(team, "BURST_OK", "良!! ドン!", `${step + 1}/2`, COL.GOLD, offsetB, nearestBeat);
            } else {
              this._failBurst("リズムズレ！バースト不発！");
            }
          } else {
            this._failBurst("余計に叩いた！バースト不発！");
          }
          return true;
        }
        if (step === 2) {
          this._failBurst("休みで叩いた！バースト不発！");
          return true;
        }
        if (step === 3) {
          if (b.stepStatus[3] === "pending") {
            if (absOffset <= CFG.GOOD_WINDOW_SEC + 0.04) {
              b.step3TapOk = true;
              b.stepStatus[3] = "ok";
              if (
                !team.lastVoiceOnsetUsed &&
                !team.voiceFatigued &&
                Math.abs(now - team.lastVoiceOnsetTime) <= CFG.VOICE_SYNC_WINDOW_SEC + 0.05
              ) {
                team.lastVoiceOnsetUsed = true;
                b.step3VoiceOk = true;
              }
              this._animateTap(team, 100, true);
              this.sound.play("tap_strong");
              this.setRhythmFx(team, "BURST_OK", "良!! ドーン!!", "フィニッシュ!", COL.ORANGE, offsetB, nearestBeat, 0.8);
              this._checkBurstStep3Immediate();
            } else {
              this._failBurst("フィニッシュズレ！不発！");
            }
          }
          return true;
        }
        return true;
      }

      if (team.teamId === b.defenderId) {
        const offsetB = now - nearestBeat * CFG.BEAT_SEC;
        if (step === 0 || step === 1) return false;
        if (step === 2) {
          b.guardRestOk = false;
          this._setTeamJudge(team, "休めず！踏ん張り失敗！", COL.RED_WARN);
          this.setRhythmFx(team, "BURST_NG", "不可!", "休みで叩いた", COL.RED_WARN, offsetB, nearestBeat);
          this._animateTap(team, power, false);
          return true;
        }
        if (step === 3) {
          if (!b.guardRestOk) {
            this._setTeamJudge(team, "構え未完了！", COL.RED_WARN);
            this.setRhythmFx(team, "BURST_NG", "不可!", "構え失敗", COL.RED_WARN, offsetB);
            return true;
          }
          if (power > CFG.TAP_POWER_WEAK_MAX) {
            b.guardRestOk = false;
            this._setTeamJudge(team, "強すぎ！弱く叩いて！", COL.RED_WARN);
            this.setRhythmFx(team, "BURST_NG", "不可!", "強すぎ!", COL.RED_WARN, offsetB);
            return true;
          }
          if (absOffset <= CFG.GOOD_WINDOW_SEC + 0.05) {
            b.guardTapOk = true;
            team.crouchGuard = 0.65;
            if (
              !team.lastVoiceOnsetUsed &&
              !team.voiceFatigued &&
              Math.abs(now - team.lastVoiceOnsetTime) <= CFG.VOICE_SYNC_WINDOW_SEC + 0.05
            ) {
              team.lastVoiceOnsetUsed = true;
              b.guardVoiceOk = true;
            }
            this.setRhythmFx(team, "GOOD", "可! 弱ドン!", "声合わせ!", COL.CYAN, offsetB, nearestBeat);
            this._checkGuardCompletion();
          }
          return true;
        }
        return true;
      }
      return false;
    }

    _checkGuardCompletion() {
      if (!this.burst || this.burst.resolved) return;
      const b = this.burst;
      if (b.guardRestOk && b.guardTapOk && b.guardVoiceOk && !b.guardSucceeded) {
        b.guardSucceeded = true;
        const defender = this.teams[b.defenderId];
        defender.guardSuccesses += 1;
        defender.crouchGuard = 1.0;
        this.sound.play("guard");
        this._setTeamJudge(defender, "踏ん張り成功!! 65%軽減!", COL.CYAN);
        this.setRhythmFx(defender, "GUARD_OK", "良!! 踏ん張り!", "65%軽減!", COL.CYAN, 0, null, 0.85);
        const cx = (this.displayPosition / CFG.DOHYO_LIMIT) * 3.1;
        this._spawnShockwave3D(cx, 0.9, 0, 2.4, COL.CYAN);
        this._checkBurstStep3Immediate();
      }
    }

    _checkBurstStep3Immediate() {
      if (!this.burst || this.burst.resolved) return;
      const b = this.burst;
      if (b.step3TapOk && b.step3VoiceOk && (b.guardSucceeded || !b.guardRestOk)) {
        this._resolveBurstStep3();
      }
    }

    _failBurst(reason) {
      if (!this.burst || this.burst.resolved) return;
      const b = this.burst;
      b.resolved = true;
      const attacker = this.teams[b.attackerId];
      attacker.burstGauge = 0;
      attacker.syncStreak = 0;
      this.sound.play("burst_fail");
      const atkShort = TEAMS[b.attackerId].short;
      this._setTeamJudge(attacker, reason, COL.RED_WARN);
      this.setRhythmFx(attacker, "BURST_NG", "不可!!", "バースト不発", COL.RED_WARN, 0, null, 0.8);
      this._addBanner(W * 0.5, 200, `${atkShort} ${reason}`, COL.RED_WARN, 30);
      const currentBeat = Math.max(0, Math.floor(this.songTime / CFG.BEAT_SEC));
      this.burstCooldownUntilBeat = currentBeat + 2;
      this.burst = null;
    }

    _resolveBurstStep3() {
      if (!this.burst || this.burst.resolved) return;
      const b = this.burst;
      b.resolved = true;
      const attacker = this.teams[b.attackerId];
      const defender = this.teams[b.defenderId];
      attacker.burstGauge = 0;
      attacker.syncStreak = 0;

      const cx = (this.displayPosition / CFG.DOHYO_LIMIT) * 3.1;
      const atkShort = TEAMS[b.attackerId].short;
      const atkLight = TEAMS[b.attackerId].light;

      if (b.step3TapOk && b.step3VoiceOk) {
        attacker.burstSuccesses += 1;
        let push = CFG.BURST_BASE_PUSH;
        let msg;
        let bannerCol;
        if (b.guardSucceeded) {
          push *= 1 - CFG.GUARD_DAMAGE_REDUCTION;
          msg = `${atkShort} バースト！(踏ん張り軽減 +${push.toFixed(1)})`;
          bannerCol = COL.CYAN;
        } else {
          msg = `${atkShort} どすこいバースト炸裂!! +${push.toFixed(1)}`;
          bannerCol = atkLight;
        }
        this._applyPush(b.attackerId, push);
        defender.hurtRecoil = b.guardSucceeded ? 0.35 : 1.0;
        this.camShake = b.guardSucceeded ? 0.25 : 0.52;
        this.dohyoBounceVel += 9.5;
        this.sound.play("burst_hit");
        this._spawnShockwave3D(cx, 0.6, 0, 4.6, bannerCol);
        this._spawnSparks3D(cx, 1.5, 0, 38, bannerCol);
        this._addBanner(W * 0.5, 190, msg, bannerCol, 34);
      } else if (b.step3TapOk) {
        const push = CFG.BURST_NO_VOICE_PUSH * (b.guardSucceeded ? 0.5 : 1.0);
        this._applyPush(b.attackerId, push);
        this.camShake = 0.22;
        this.sound.play("tap_strong");
        this._addBanner(
          W * 0.5,
          195,
          `${atkShort} 掛け声ズレ！強攻撃どまり +${push.toFixed(1)}`,
          COL.ORANGE,
          28
        );
      } else {
        this.sound.play("burst_fail");
        this._addBanner(W * 0.5, 195, `${atkShort} フィニッシュ失敗！不発！`, COL.RED_WARN, 28);
      }

      const currentBeat = Math.max(0, Math.floor(this.songTime / CFG.BEAT_SEC));
      this.burstCooldownUntilBeat = currentBeat + 2;
      this.burst = null;

      if (this.phase === "FIGHTING") {
        this._tryStartBurstFor(b.defenderId);
      }
    }

    _updateBurstSequence() {
      if (!this.burst || this.burst.resolved) return;
      const b = this.burst;
      const t = this.songTime;

      for (const s of [0, 1]) {
        const deadline = (b.startBeat + s) * CFG.BEAT_SEC + CFG.GOOD_WINDOW_SEC;
        if (t > deadline && b.stepStatus[s] === "pending") {
          this._failBurst(`Step${s + 1} 空振り！バースト不発！`);
          return;
        }
      }

      const step2Deadline = (b.startBeat + 2) * CFG.BEAT_SEC + CFG.GOOD_WINDOW_SEC;
      if (t > step2Deadline && b.stepStatus[2] === "pending") {
        b.stepStatus[2] = "ok";
        if (b.guardRestOk) {
          this._setTeamJudge(this.teams[b.defenderId], "今！弱ドン＋短声！", COL.CYAN);
        }
      }

      const step3Deadline = (b.startBeat + 3) * CFG.BEAT_SEC + CFG.GOOD_WINDOW_SEC + 0.05;
      if (t > step3Deadline) {
        this._resolveBurstStep3();
      }
    }

    // ---------------------------------------------------------
    // 押し出し・演出
    // ---------------------------------------------------------
    _applyPush(teamId, amount) {
      const dir = teamId === 1 ? 1 : -1;
      this.position = Math.max(-CFG.DOHYO_LIMIT, Math.min(CFG.DOHYO_LIMIT, this.position + dir * amount));
      this.dohyoTiltVel += dir * Math.min(4.5, amount * 0.16);
      if (this.position >= CFG.DOHYO_LIMIT) {
        this._finishMatch(1, "土俵外へ押し出し勝利！");
      } else if (this.position <= -CFG.DOHYO_LIMIT) {
        this._finishMatch(2, "土俵外へ押し出し勝利！");
      }
    }

    _animateTap(team, power, isSync) {
      team.hopTimer = 0.22;
      team.hopPower = (0.65 + 0.55 * (power / 100)) * (isSync ? 1.28 : 1.0);
      team.lunge = Math.min(1.0, team.lunge + 0.65);
      team.armPunch = 1.0;
      this.dohyoBounceVel = Math.min(this.dohyoBounceVel + 4.8 * team.hopPower, 11.0);
    }

    _setTeamJudge(team, text, color) {
      team.lastJudgeText = text;
      team.lastJudgeColor = color;
      team.lastJudgeTimer = 1.05;
    }

    _addBanner(x, y, text, color, size = 28) {
      this.banners.push({ x, y, vy: -26, text, color, size, life: 1.35, maxLife: 1.35 });
    }

    _spawnSparks3D(x, y, z, count, color) {
      for (let i = 0; i < count; i++) {
        const ang = Math.random() * TAU;
        const spd = 1.8 + Math.random() * 3.6;
        this.particles.push({
          x,
          y,
          z,
          vx: Math.cos(ang) * spd,
          vy: 2.0 + Math.random() * 4.2,
          vz: Math.sin(ang) * spd,
          color: Math.random() < 0.7 ? color : COL.GOLD,
          radius: 0.06 + Math.random() * 0.09,
          life: 0.3 + Math.random() * 0.35,
        });
      }
    }

    _spawnShockwave3D(x, y, z, maxR, color) {
      this.shockwaves.push({ x, y, z, radius: 0.3, maxRadius: maxR, color, life: 0.34, maxLife: 0.34 });
    }

    _onNewBeat(beatIdx) {
      this.beatPulse = 1.0;
      if (this.phase === "COUNTDOWN") {
        this.sound.play(beatIdx === 0 ? "beat_strong" : "beat_weak");
        return;
      }
      if (this.phase !== "FIGHTING") return;

      if (this.burst && beatIdx >= this.burst.startBeat) {
        const step = beatIdx - this.burst.startBeat;
        this.sound.play(step === 0 || step === 1 || step === 3 ? "burst_cue" : "beat_weak");
      } else {
        this.sound.play(beatIdx % 4 === 0 ? "beat_strong" : "beat_weak");
      }

      if (!this.burst) {
        this._tryStartBurstFor(1);
        this._tryStartBurstFor(2);
      }
    }

    // ---------------------------------------------------------
    // 入力・イベントバインド
    // ---------------------------------------------------------
    _toLogicalPos(clientX, clientY) {
      const rect = this.canvas.getBoundingClientRect();
      return {
        x: ((clientX - rect.left) / rect.width) * W,
        y: ((clientY - rect.top) / rect.height) * H,
      };
    }

    _bindEvents() {
      this.canvas.addEventListener("mousemove", (e) => {
        this.mousePos = this._toLogicalPos(e.clientX, e.clientY);
        const hovering = this.clickables.some(
          (r) =>
            this.mousePos.x >= r.x &&
            this.mousePos.x <= r.x + r.w &&
            this.mousePos.y >= r.y &&
            this.mousePos.y <= r.y + r.h
        );
        this.canvas.style.cursor = hovering ? "pointer" : "default";
      });

      this.canvas.addEventListener("mouseleave", () => {
        this.mousePos = { x: -1, y: -1 };
        this.canvas.style.cursor = "default";
      });

      this.canvas.addEventListener("mousedown", (e) => {
        if (e.button !== 0) return;
        this.sound.ensureContext();
        const pos = this._toLogicalPos(e.clientX, e.clientY);
        this.mousePos = pos;
        for (let i = this.clickables.length - 1; i >= 0; i--) {
          const r = this.clickables[i];
          if (pos.x >= r.x && pos.x <= r.x + r.w && pos.y >= r.y && pos.y <= r.y + r.h) {
            r.action();
            return;
          }
        }
      });

      window.addEventListener("keydown", (e) => {
        const code = e.code;
        if (
          code === "Space" ||
          code === "ArrowUp" ||
          code === "ArrowDown" ||
          code === "ArrowLeft" ||
          code === "ArrowRight"
        ) {
          e.preventDefault();
        }
        if (e.repeat) return;
        this.keysDown.add(code);
        this.sound.ensureContext();
        this._handleKeyDown(code);
      });

      window.addEventListener("keyup", (e) => {
        this.keysDown.delete(e.code);
      });

      window.addEventListener("blur", () => {
        this.keysDown.clear();
      });
    }

    _handleKeyDown(code) {
      if (this.screenMode === "HOME") {
        if (code === "Digit1" || code === "Numpad1") this.switchScreen("GAME");
        else if (code === "Digit2" || code === "Numpad2") this.switchScreen("MONITOR");
        return;
      }

      if (this.screenMode === "MONITOR") {
        if (code === "Escape") this.switchScreen("HOME");
        else if (code === "KeyC") this.calibrateSensorsSim();
        else if (code === "Digit1" || code === "Numpad1") this.setTuneTarget(1);
        else if (code === "Digit2" || code === "Numpad2") this.setTuneTarget(2);
        else if (code === "Digit0" || code === "Numpad0") this.setTuneTarget(0);
        else if (code === "Space") this.switchScreen("GAME");
        else if (code === "KeyM") this.toggleMute();
        // 設定画面でもキーボードで振動テスト可能
        else if (code === "KeyS") this.injectSimulatedTap(1, "weak");
        else if (code === "KeyA" || code === "KeyF") this.injectSimulatedTap(1, "med");
        else if (code === "KeyD") this.injectSimulatedTap(1, "strong");
        else if (code === "KeyK") this.injectSimulatedTap(2, "weak");
        else if (code === "KeyL") this.injectSimulatedTap(2, "med");
        else if (code === "KeyJ") this.injectSimulatedTap(2, "strong");
        return;
      }

      // GAME モード
      if (code === "Escape") {
        this.switchScreen("HOME");
        return;
      }
      if (code === "KeyM") {
        this.toggleMute();
      } else if (code === "Space") {
        if (this.phase === "READY" || this.phase === "FINISHED") this.startMatch();
        else if (this.phase === "CALIBRATING") this.finishPersonalCalibration();
      } else if (code === "KeyC" || code === "KeyV") {
        if (this.phase === "READY" || this.phase === "FINISHED") this.startPersonalCalibration();
      } else if (code === "KeyR") {
        this.resetToReady();
      } else if (code === "KeyS") {
        this.triggerTap(1, 32);
      } else if (code === "KeyA" || code === "KeyF") {
        this.triggerTap(1, 62);
      } else if (code === "KeyD") {
        this.triggerTap(1, 95);
      } else if (code === "KeyK") {
        this.triggerTap(2, 32);
      } else if (code === "KeyL") {
        this.triggerTap(2, 62);
      } else if (code === "KeyJ") {
        this.triggerTap(2, 95);
      }
    }

    // ---------------------------------------------------------
    // 毎フレーム更新
    // ---------------------------------------------------------
    _updateSimulatedArduinoMonitor(dt) {
      // 擬似再接続ステート遷移
      for (const tid of [1, 2]) {
        const t = this.teams[tid];
        if (t.bleReconnectTimer > 0) {
          t.bleReconnectTimer -= dt;
          if (t.bleReconnectTimer <= 0.45 && t.bleStatus === "scanning") {
            t.bleStatus = "connecting";
            t.bleDetail = "GATTサービス接続中...";
          }
          if (t.bleReconnectTimer <= 0) {
            t.bleStatus = "connected";
            t.bleDetail = TEAMS[tid].deviceName;
            this.pushSettingsToArduinoSim(tid, false);
          }
        }
      }

      // 35ms (約28.5Hz) ごとに Arduino BLE Notify パケット風の波形サンプルを更新
      this.simSampleAccum += dt;
      const sampleStep = 0.035;
      while (this.simSampleAccum >= sampleStep) {
        this.simSampleAccum -= sampleStep;
        for (const tid of [1, 2]) {
          const t = this.teams[tid];
          const s = this.teamSettings[tid];

          if (t.bleStatus !== "connected") {
            t.vibDeltaPeak = 0;
            t.vibHistory.push(0);
            if (t.vibHistory.length > 110) t.vibHistory.shift();
            continue;
          }

          // 自動デモ波形が ON のとき、適度な間隔で圧電スパイクを発生
          if (this.screenMode === "MONITOR" && this.simAutoWave && this.animTime >= this.simNextTapTime[tid]) {
            const kinds = ["weak", "med", "strong", "strong"];
            const kind = kinds[Math.floor(Math.random() * kinds.length)];
            this.injectSimulatedTap(tid, kind);
            this.simNextTapTime[tid] = this.animTime + 1.25 + Math.random() * 1.1;
          }

          // 指数減衰 + 圧電センサ特有の微細静止ノイズ
          const noise = 18 + Math.sin(this.animTime * (6.5 + tid * 2.1)) * 9 + Math.random() * 18;
          const val = Math.min(3500, Math.round(noise + t.simVibEnv));
          t.simVibEnv *= 0.66;
          if (t.simVibEnv < 3) t.simVibEnv = 0;

          t.vibDeltaPeak = val;
          t.vibHistory.push(val);
          if (t.vibHistory.length > 110) t.vibHistory.shift();

          if (val >= t.recentVibMax) {
            t.recentVibMax = val;
            t.recentVibMaxTimer = 2.0;
          }

          // Arduino側のしきい値 + クールダウン判定を忠実にシミュレート
          if (val >= s.vib_threshold && this.animTime >= t.simCooldownUntil) {
            const span = Math.max(40, s.vib_max_delta - s.vib_threshold);
            const norm = Math.max(0, Math.min(1, (val - s.vib_threshold) / span));
            const pwr = Math.max(15, Math.min(100, Math.round(15 + norm * 85)));
            t.lastTapPower = pwr;
            t.tapFlashTimer = 0.26;
            t.monitorTaps += 1;
            t.simCooldownUntil = this.animTime + s.tap_cooldown_ms / 1000;
            if (this.screenMode === "MONITOR" && !this.simAutoWave) {
              this.sound.play(pwr >= 75 ? "tap_strong" : "tap");
            }
          }
        }
      }
    }

    _updateMicLevels(dt) {
      // まず実マイクをサンプリング
      for (const tid of [1, 2]) {
        const t = this.teams[tid];
        const s = this.teamSettings[tid];
        const keyCode = tid === 1 ? "KeyW" : "KeyO";
        const keyHeld = this.keysDown.has(keyCode);

        let targetLevel = 35;
        let rawP2p = 75 + Math.round(Math.random() * 25);

        if (this.isTeamUsingRealMic(tid)) {
          const sample = this.mic.sample(s.mic_noise_floor_raw, s.mic_max_raw_p2p);
          targetLevel = sample.level;
          rawP2p = sample.rawP2p;
        }

        if (keyHeld) {
          // キーボード [W]/[O] 併用（実マイクと高い方を優先）
          const keyLvl = Math.min(CFG.MIC_LEVEL_MAX, Math.max(760, t.micLevel + 1600 * dt));
          if (keyLvl > targetLevel) {
            targetLevel = keyLvl;
            rawP2p = Math.max(rawP2p, Math.round((keyLvl / 1000) * s.mic_max_raw_p2p));
          }
        } else if (this.screenMode === "MONITOR" && !this.isTeamUsingRealMic(tid) && t.bleStatus === "connected") {
          // 設定画面で実マイクOFFのとき：自動デモ掛け声 or 手動ブースト
          if (this.simAutoWave && this.animTime >= this.simNextVoiceTime[tid]) {
            t.simMicBoost = 420 + Math.random() * 480;
            t.simMicHoldTimer = 0.35 + Math.random() * 0.25;
            this.simNextVoiceTime[tid] = this.animTime + 2.0 + Math.random() * 1.8;
          }
          if (t.simMicHoldTimer > 0) {
            t.simMicHoldTimer -= dt;
            targetLevel = Math.max(targetLevel, t.simMicBoost);
          } else {
            t.simMicBoost = Math.max(0, t.simMicBoost - 1400 * dt);
            targetLevel = Math.max(targetLevel, t.simMicBoost + 30 + Math.sin(this.animTime * 4 + tid) * 12);
          }
          rawP2p = Math.round((targetLevel / 1000) * s.mic_max_raw_p2p + s.mic_noise_floor_raw);
        } else if (!this.isTeamUsingRealMic(tid)) {
          // ゲーム中のキーボード未押下時は素早く減衰
          targetLevel = Math.max(35, t.micLevel - 5500 * dt);
          rawP2p = Math.round((targetLevel / 1000) * s.mic_max_raw_p2p + s.mic_noise_floor_raw);
        }

        if (this.screenMode === "MONITOR" && t.bleStatus !== "connected") {
          targetLevel = 0;
          rawP2p = 0;
        }

        t.micLevel = targetLevel;
        t.micRawP2p = rawP2p;
        t.smoothMic += (t.micLevel - t.smoothMic) * Math.min(1, dt * 15);
      }
    }

    update(dt) {
      dt = Math.min(0.05, Math.max(0.001, dt));
      this.animTime += dt;
      this.toastTimer = Math.max(0, this.toastTimer - dt);

      this._updateSimulatedArduinoMonitor(dt);
      this._updateMicLevels(dt);

      for (const tid of [1, 2]) {
        const t = this.teams[tid];
        t.tapFlashTimer = Math.max(0, t.tapFlashTimer - dt);
        if (t.recentVibMaxTimer > 0) {
          t.recentVibMaxTimer -= dt;
          if (t.recentVibMaxTimer <= 0) t.recentVibMax = t.vibDeltaPeak;
        }
      }

      if (this.screenMode !== "GAME") return;

      if (this.phase === "CALIBRATING") {
        this.calibElapsed += dt;
        this._updateVoiceDetector(this.teams[1], dt);
        this._updateVoiceDetector(this.teams[2], dt);
        if (this.calibElapsed >= CFG.CALIBRATION_DURATION_SEC) {
          this.finishPersonalCalibration();
        }
      } else if (this.phase === "COUNTDOWN") {
        this.countdownElapsed += dt;
        this.songTime += dt;
        const beatIdx = Math.floor(this.songTime / CFG.BEAT_SEC);
        if (beatIdx > this.lastBeatIndex) {
          this.lastBeatIndex = beatIdx;
          this._onNewBeat(beatIdx);
        }
        this._updateVoiceDetector(this.teams[1], dt);
        this._updateVoiceDetector(this.teams[2], dt);
        if (this.songTime >= 0) {
          this.phase = "FIGHTING";
          this.songTime = 0;
          this.lastBeatIndex = 0;
          this.beatPulse = 1.0;
          this.camShake = 0.22;
          this.sound.play("tap_strong");
          this._addBanner(W * 0.5, 210, "はっけよい、のこった!!", COL.GOLD, 42);
        }
      } else if (this.phase === "FIGHTING") {
        this.songTime += dt;
        this.matchElapsed += dt;

        const beatIdx = Math.floor(this.songTime / CFG.BEAT_SEC);
        if (beatIdx > this.lastBeatIndex) {
          this.lastBeatIndex = beatIdx;
          this._onNewBeat(beatIdx);
        }

        if (!this.burst && beatIdx >= 0 && this.songTime > beatIdx * CFG.BEAT_SEC + CFG.GOOD_WINDOW_SEC) {
          for (const tid of [1, 2]) {
            const t = this.teams[tid];
            if (t.lastAnyTapBeat < beatIdx && !t.chargeReady) {
              t.chargeReady = true;
              this.sound.play("charge");
            }
          }
        }

        for (const tid of [1, 2]) {
          const t = this.teams[tid];
          this._updateVoiceDetector(t, dt);
          if (t.pendingSync && this.songTime > t.pendingSync.expireTime) {
            t.pendingSync = null;
            t.syncStreak = 0;
            t.recordSyncResult(false);
          }
        }

        this._updateBurstSequence();

        if (this.matchElapsed >= CFG.MATCH_DURATION_SEC) {
          if (Math.abs(this.position) < 0.5) {
            this._finishMatch(0, "時間切れ：完全引き分け！");
          } else if (this.position > 0) {
            this._finishMatch(1, "時間切れ：押し込み優勢で勝利！");
          } else {
            this._finishMatch(2, "時間切れ：押し込み優勢で勝利！");
          }
        }
      } else if (this.phase === "FINISHED") {
        this.finishTimer += dt;
      }

      // 共通アニメーション・物理更新
      this.displayPosition += (this.position - this.displayPosition) * Math.min(1, dt * 11);
      this.beatPulse = Math.max(0, this.beatPulse - dt * 3.4);
      this.camShake = Math.max(0, this.camShake - dt * 1.9);
      const targetZoom = this.burst ? 0.55 : this.isClimax ? 0.25 : 0;
      this.camZoom += (targetZoom - this.camZoom) * Math.min(1, dt * 4.5);

      const springK = 160;
      const damp = 14;
      this.dohyoBounceVel += (-springK * this.dohyoBounce - damp * this.dohyoBounceVel) * dt;
      this.dohyoBounce = Math.max(-0.5, Math.min(0.6, this.dohyoBounce + this.dohyoBounceVel * dt));

      this.dohyoTiltVel += (-95 * this.dohyoTilt - 10 * this.dohyoTiltVel) * dt;
      this.dohyoTilt = Math.max(-0.18, Math.min(0.18, this.dohyoTilt + this.dohyoTiltVel * dt));

      for (const tid of [1, 2]) {
        const t = this.teams[tid];
        t.hopTimer = Math.max(0, t.hopTimer - dt);
        t.lunge = Math.max(0, t.lunge - dt * 3.8);
        t.armPunch = Math.max(0, t.armPunch - dt * 5.0);
        t.crouchGuard = Math.max(0, t.crouchGuard - dt * 1.6);
        t.hurtRecoil = Math.max(0, t.hurtRecoil - dt * 2.8);
        t.lastJudgeTimer = Math.max(0, t.lastJudgeTimer - dt);
        t.rhythmFxTimer = Math.max(0, t.rhythmFxTimer - dt);
      }

      for (let i = this.particles.length - 1; i >= 0; i--) {
        const p = this.particles[i];
        p.life -= dt;
        if (p.life <= 0) {
          this.particles.splice(i, 1);
          continue;
        }
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        p.z += p.vz * dt;
        p.vy -= 12.5 * dt;
      }

      for (let i = this.shockwaves.length - 1; i >= 0; i--) {
        const sw = this.shockwaves[i];
        sw.life -= dt;
        if (sw.life <= 0) {
          this.shockwaves.splice(i, 1);
          continue;
        }
        const prog = 1 - sw.life / sw.maxLife;
        sw.radius = 0.3 + (sw.maxRadius - 0.3) * prog;
      }

      for (let i = this.banners.length - 1; i >= 0; i--) {
        const bn = this.banners[i];
        bn.life -= dt;
        if (bn.life <= 0) {
          this.banners.splice(i, 1);
          continue;
        }
        bn.y += bn.vy * dt;
      }
    }

    // ---------------------------------------------------------
    // ボタン登録＆描画
    // ---------------------------------------------------------
    _drawButton(x, y, w, h, label, action, opts = {}) {
      const ctx = this.ctx;
      const hover =
        this.mousePos.x >= x &&
        this.mousePos.x <= x + w &&
        this.mousePos.y >= y &&
        this.mousePos.y <= y + h;
      const baseBg = opts.bg || [36, 44, 68];
      const bg = hover
        ? [Math.min(255, baseBg[0] + 18), Math.min(255, baseBg[1] + 20), Math.min(255, baseBg[2] + 26)]
        : baseBg;
      const border = opts.border || COL.PANEL_BORDER;
      const textCol = opts.textColor || COL.TEXT_MAIN;
      const radius = opts.radius ?? 9;

      fillRoundRect(ctx, x, y, w, h, radius, bg);
      strokeRoundRect(ctx, x, y, w, h, radius, border, opts.borderWidth || (hover ? 2 : 1.5));
      drawText(ctx, label, x + w * 0.5, y + h * 0.5, opts.fontSize || 14, textCol, {
        bold: opts.bold !== false,
        align: "center",
        baseline: "middle",
      });

      this.clickables.push({ x, y, w, h, action });
    }

    _drawGradientBg(climax = false) {
      const ctx = this.ctx;
      const grad = ctx.createLinearGradient(0, 0, 0, H);
      if (climax) {
        grad.addColorStop(0, "rgb(56,16,28)");
        grad.addColorStop(1, "rgb(28,16,32)");
      } else {
        grad.addColorStop(0, rgbStr(COL.BG_TOP));
        grad.addColorStop(1, rgbStr(COL.BG_BOT));
      }
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, W, H);
    }

    // =========================================================
    // 5. 3D 土俵＆力士ビルド
    // =========================================================
    _addDohyoStage3D(by, tilt, withPillars = true) {
      const r = this.renderer;
      r.addBox([0, -0.85 + by, 0], [10.2, 1.2, 6.8], [146, 98, 56], tilt, [88, 54, 28]);
      r.addBox([0, -0.08 + by, 0], [8.8, 0.42, 5.8], [192, 152, 96], tilt, [126, 94, 52]);
      r.addCylinder(
        [0, 0.16 + by, 0],
        3.75,
        3.95,
        0.14,
        24,
        [184, 146, 86],
        tilt,
        [230, 202, 148],
        [152, 118, 66]
      );
      const ringCol = this.isClimax ? [240, 178, 72] : [194, 150, 74];
      r.addRing3D([0, 0.27 + by, 0], 3.62, ringCol, 32, 6, -0.12);
      r.addRing3D([0, 0.28 + by, 0], 3.74, [130, 96, 42], 32, 3, -0.1);

      for (const ox of [-0.42, 0.42]) {
        r.addLine([ox, 0.28 + by, -0.75], [ox, 0.28 + by, 0.75], [250, 248, 240], 4, -0.15);
      }
      r.addLine([-3.25, 0.28 + by, -1.1], [-3.25, 0.28 + by, 1.1], TEAMS[1].primary, 4, -0.15);
      r.addLine([3.25, 0.28 + by, -1.1], [3.25, 0.28 + by, 1.1], TEAMS[2].primary, 4, -0.15);

      if (withPillars) {
        const pillars = [
          [-4.4, -2.7, TEAMS[1].primary],
          [4.4, -2.7, TEAMS[2].primary],
          [-4.4, 2.7, [238, 238, 238]],
          [4.4, 2.7, [44, 48, 60]],
        ];
        for (const [px, pz, tasselCol] of pillars) {
          r.addBox([px, 1.2 + by, pz], [0.28, 3.2, 0.28], [112, 72, 42], [0, 0, 0], [66, 40, 22]);
          r.addBox([px, 2.75 + by, pz], [0.42, 0.22, 0.42], tasselCol, [0, 0, 0], [40, 40, 48]);
        }
      }
    }

    _addRikishi3D(teamId, x, groundY, z, facing, fall = 0, demo = false) {
      const r = this.renderer;
      const t = this.teams[teamId];
      const st = TEAMS[teamId];

      let hopY = 0;
      if (!demo && t.hopTimer > 0) {
        hopY = Math.sin((t.hopTimer / 0.22) * Math.PI) * 0.58 * t.hopPower;
      }
      const idleBob =
        !demo && this.phase === "FIGHTING"
          ? this.beatPulse * 0.08
          : Math.sin(this.animTime * 3.0 + teamId) * 0.04;
      const crouchDrop = demo ? 0 : t.crouchGuard * 0.26;

      let fallY = 0;
      let fallRotZ = 0;
      if (fall > 0) {
        fallY = Math.sin(fall * Math.PI) * 1.4 - fall * fall * 1.9;
        fallRotZ = -facing * fall * 1.85;
      }

      const isWinnerPose = !demo && this.phase === "FINISHED" && this.winner === teamId;
      if (isWinnerPose) {
        hopY += Math.abs(Math.sin(this.finishTimer * 6.5)) * 0.35;
      }

      const isBurstAtk = !demo && this.burst && this.burst.attackerId === teamId;
      const scale = isBurstAtk ? 1.12 : 1.0;

      const baseY = groundY + hopY + idleBob - crouchDrop + fallY;
      const lunge = demo ? 0 : t.lunge;
      const recoil = demo ? 0 : t.hurtRecoil;
      const lean = facing * (-0.18 - lunge * 0.24 + recoil * 0.32) + fallRotZ;
      const bodyRot = [0, 0, lean];

      if (!demo && fall <= 0.01) {
        if (isBurstAtk) {
          const pulse = Math.sin(this.animTime * 14) * 0.12;
          r.addRing3D([x, groundY + 0.06, z], 1.05 + pulse, st.primary, 20, 5);
          r.addRing3D([x, groundY + 0.12, z], 1.28 - pulse * 0.6, COL.GOLD, 20, 3);
        } else if (t.chargeReady) {
          r.addRing3D([x, groundY + 0.06, z], 0.85 + Math.sin(this.animTime * 10) * 0.08, COL.GOLD, 16, 4);
        }
        if (t.voiceFlashTimer > 0) {
          r.addRing3D([x, groundY + 0.1, z], 1.08, COL.CYAN, 16, 3);
        }
      }

      // 両脚
      const legH = 0.56 * scale;
      for (const sideZ of [-0.3 * scale, 0.3 * scale]) {
        const lx = x - facing * 0.12 * scale;
        r.addBox(
          [lx, baseY + legH * 0.5, z + sideZ],
          [0.32 * scale, legH, 0.28 * scale],
          st.skin,
          [0, 0, fallRotZ],
          [120, 82, 58]
        );
      }

      // まわし
      const waistY = baseY + 0.64 * scale;
      r.addCylinder([x, waistY, z], 0.58 * scale, 0.6 * scale, 0.38 * scale, 10, st.mawashi, bodyRot, null, st.dark);

      // 胴体
      const torsoY = baseY + 1.24 * scale;
      r.addCylinder(
        [x + facing * 0.06 * scale, torsoY, z],
        0.5 * scale,
        0.62 * scale,
        0.92 * scale,
        10,
        st.skin,
        bodyRot,
        null,
        [135, 92, 66]
      );

      // 両腕
      const armPunch = demo ? 0 : t.armPunch;
      const armReach = (0.48 + armPunch * 0.42) * scale;
      [-0.56 * scale, 0.56 * scale].forEach((sideZ, idx) => {
        let ax;
        let ay;
        let arot;
        if (isWinnerPose) {
          ax = x + facing * 0.15;
          ay = torsoY + 0.62 * scale;
          arot = [0, 0, facing * -0.45];
        } else if (!demo && t.crouchGuard > 0.1) {
          ax = x + facing * 0.42 * scale;
          ay = torsoY - 0.1 * scale;
          arot = [0, 0, 0];
        } else {
          const punchAlt = idx === 0 || armPunch > 0.3 ? armReach : armReach * 0.72;
          ax = x + facing * punchAlt;
          ay = torsoY + (idx === 0 ? 0.14 : -0.02) * scale;
          arot = [0, 0, lean * 0.5];
        }
        r.addBox([ax, ay, z + sideZ], [0.58 * scale, 0.24 * scale, 0.24 * scale], st.skin, arot, [130, 88, 62]);
      });

      // 頭部・鉢巻・ちょんまげ・表情
      const headX = x + facing * (0.14 + lunge * 0.08) * scale;
      const headY = baseY + 1.94 * scale;
      r.addCylinder(
        [headX, headY, z],
        0.34 * scale,
        0.37 * scale,
        0.52 * scale,
        10,
        st.skin,
        bodyRot,
        [32, 30, 36],
        [110, 74, 52]
      );
      r.addCylinder([headX, headY + 0.12 * scale, z], 0.36 * scale, 0.36 * scale, 0.11 * scale, 10, st.primary, bodyRot);
      r.addBox([headX + facing * 0.08 * scale, headY + 0.34 * scale, z], [0.26 * scale, 0.14 * scale, 0.16 * scale], [28, 26, 32], bodyRot);

      const faceX = headX + facing * 0.27 * scale;
      for (const ez of [-0.11 * scale, 0.11 * scale]) {
        r.addSphereDot([faceX, headY + 0.03 * scale, z + ez + 0.06], 0.045 * scale, [26, 22, 24], -0.18);
      }
      r.addSphereDot([faceX + facing * 0.02, headY - 0.1 * scale, z + 0.08], 0.055 * scale, [190, 82, 76], -0.18);

      if (!demo && t.crouchGuard > 0.25) {
        const sx = x + facing * 0.85;
        r.addLine([sx, baseY + 0.2, z - 0.8], [sx, baseY + 2.1, z - 0.8], COL.CYAN, 4, -0.25);
        r.addLine([sx, baseY + 0.2, z + 0.8], [sx, baseY + 2.1, z + 0.8], COL.CYAN, 4, -0.25);
        r.addLine([sx, baseY + 2.1, z - 0.8], [sx, baseY + 2.1, z + 0.8], COL.CYAN, 4, -0.25);
        r.addLine([sx, baseY + 0.2, z - 0.8], [sx, baseY + 0.2, z + 0.8], COL.CYAN, 4, -0.25);
      }
    }

    // =========================================================
    // 6. 画面 1: ホーム画面 (2モード選択)
    // =========================================================
    _drawHomeScreen() {
      const ctx = this.ctx;
      this._drawGradientBg(false);

      // 背景に3D土俵をゆっくり回転描画
      const r = this.renderer;
      r.setViewportCenter(W * 0.5, H * 0.36);
      r.beginFrame();
      const ang = this.animTime * 0.32;
      r.setCamera([Math.sin(ang) * 2.8, 5.1, 11.4], [0, 0.9, 0]);
      this._addDohyoStage3D(0, [0, 0, 0], false);
      this._addRikishi3D(1, -1.25, 0.24, 0, 1, 0, true);
      this._addRikishi3D(2, 1.25, 0.24, 0, -1, 0, true);
      r.flush(ctx);

      // 半透明ダークベール（テキスト視認性確保）
      const veil = ctx.createLinearGradient(0, 0, 0, H);
      veil.addColorStop(0, "rgba(16,20,34,0.68)");
      veil.addColorStop(0.32, "rgba(16,20,34,0.48)");
      veil.addColorStop(0.55, "rgba(16,20,34,0.88)");
      veil.addColorStop(1, "rgba(16,20,34,0.95)");
      ctx.fillStyle = veil;
      ctx.fillRect(0, 0, W, H);

      // タイトル
      drawText(ctx, "息ぴったり！応援トントン相撲 3D", W * 0.5, 36, 48, COL.GOLD, {
        bold: true,
        align: "center",
        shadow: true,
      });
      drawText(
        ctx,
        "2対2 リズム協力 IoT 対戦ゲーム  —  GitHub Pages Web デモ版（キーボード＋マイク ＆ Arduino設定）",
        W * 0.5,
        100,
        17,
        COL.TEXT_MAIN,
        { align: "center" }
      );

      // 2枚の大型モード選択カード
      const cardW = 540;
      const cardH = 345;
      const gap = 46;
      const startX = (W - (cardW * 2 + gap)) * 0.5;
      const cardY = 236;

      const cards = [
        {
          num: "1",
          title: "キーボード（＋マイク）3D対戦",
          subtitle: "ブラウザだけですぐ遊べるフル3Dリズム対戦モード",
          accent: COL.GOLD,
          bullets: [
            "・ 100 BPM リズム判定 ＋ 連打無効 ＋ 掛け声シンクロ",
            "・ PCの実マイク（Web Audio）で「ヨイショ！」掛け声に対応",
            "・ 1拍休み「ため攻撃」・必殺「どすこいバースト」・防御「踏ん張り」",
            "・ 残り10秒「大一番」・5秒個人差キャリブレーション・称号判定",
          ],
          cta: "クリック または [1] キーで開く",
          action: () => this.switchScreen("GAME"),
        },
        {
          num: "2",
          title: "設定（Arduino BLE 接続・センサ・音量）",
          subtitle: "Arduino 2台接続風モニタ ＆ リアルタイムしきい値調整",
          accent: COL.GREEN,
          bullets: [
            "・ tontonsumo_1 / tontonsumo_2 のBLE接続＆振動生波形を再現",
            "・ 振動しきい値・強さMAX・連打クールダウンを動かして検知テスト",
            "・ 実マイク連動のマイク(A1)メータ＆応援(×2)/全力(×3)ライン調整",
            "・ リズム音(ピッピッピ)＆効果音の音量調整・試聴（自動保存）",
          ],
          cta: "クリック または [2] キーで開く",
          action: () => this.switchScreen("MONITOR"),
        },
      ];

      cards.forEach((c, idx) => {
        const cx = startX + idx * (cardW + gap);
        const hover =
          this.mousePos.x >= cx &&
          this.mousePos.x <= cx + cardW &&
          this.mousePos.y >= cardY &&
          this.mousePos.y <= cardY + cardH;

        fillRoundRect(ctx, cx, cardY, cardW, cardH, 20, hover ? [32, 38, 60] : [22, 27, 44], 0.96);
        strokeRoundRect(ctx, cx, cardY, cardW, cardH, 20, c.accent, hover ? 3 : 2);

        // 番号バッジ
        fillRoundRect(ctx, cx + 24, cardY + 22, 46, 46, 12, c.accent);
        drawText(ctx, c.num, cx + 47, cardY + 45, 24, [18, 22, 34], {
          bold: true,
          align: "center",
          baseline: "middle",
        });

        drawText(ctx, c.title, cx + 24, cardY + 84, 24, COL.TEXT_MAIN, { bold: true });
        drawText(ctx, c.subtitle, cx + 24, cardY + 118, 14, c.accent, { bold: true });

        ctx.beginPath();
        ctx.moveTo(cx + 24, cardY + 146);
        ctx.lineTo(cx + cardW - 24, cardY + 146);
        ctx.strokeStyle = rgbStr(COL.PANEL_BORDER, 0.7);
        ctx.lineWidth = 1;
        ctx.stroke();

        c.bullets.forEach((line, li) => {
          drawText(ctx, line, cx + 24, cardY + 162 + li * 27, 14, [220, 226, 242]);
        });

        // CTA ボタン風バー
        const bx = cx + 24;
        const by = cardY + cardH - 56;
        const bw = cardW - 48;
        const bh = 38;
        fillRoundRect(ctx, bx, by, bw, bh, 10, hover ? c.accent : [18, 22, 36]);
        strokeRoundRect(ctx, bx, by, bw, bh, 10, c.accent, 1.5);
        drawText(ctx, c.cta, bx + bw * 0.5, by + bh * 0.5, 15, hover ? [18, 22, 34] : COL.TEXT_MAIN, {
          bold: true,
          align: "center",
          baseline: "middle",
        });

        this.clickables.push({ x: cx, y: cardY, w: cardW, h: cardH, action: c.action });
      });

      // 下部ステータスバー
      const footX = startX;
      const footY = 616;
      const footW = cardW * 2 + gap;
      const footH = 114;
      fillRoundRect(ctx, footX, footY, footW, footH, 14, [18, 22, 36], 0.92);
      strokeRoundRect(ctx, footX, footY, footW, footH, 14, COL.PANEL_BORDER, 1.2);

      const s1 = this.teamSettings[1];
      const s2 = this.teamSettings[2];
      drawText(
        ctx,
        `赤(tontonsumo_1): 振動 ${s1.vib_threshold}〜${s1.vib_max_delta} (CD ${s1.tap_cooldown_ms}ms) / マイク x2:${s1.mic_threshold_x2} x3:${s1.mic_threshold_x3}`,
        W * 0.5,
        footY + 18,
        14,
        TEAMS[1].light,
        { align: "center" }
      );
      drawText(
        ctx,
        `青(tontonsumo_2): 振動 ${s2.vib_threshold}〜${s2.vib_max_delta} (CD ${s2.tap_cooldown_ms}ms) / マイク x2:${s2.mic_threshold_x2} x3:${s2.mic_threshold_x3}`,
        W * 0.5,
        footY + 44,
        14,
        TEAMS[2].light,
        { align: "center" }
      );
      const st1 = this.teams[1].bleStatus.toUpperCase();
      const st2 = this.teams[2].bleStatus.toUpperCase();
      drawText(
        ctx,
        `BLE状態(擬似): 東=${st1}  |  西=${st2}  |  ${this.micStatusShort()}  |  音量: ピッ音 ${Math.round(this.audioSettings.beat_volume)}% / 効果音 ${Math.round(this.audioSettings.se_volume)}%`,
        W * 0.5,
        footY + 76,
        13,
        COL.TEXT_MUTED,
        { align: "center" }
      );
    }

    // =========================================================
    // 7. 画面 2: Arduino 接続風 設定・センサモニタ画面
    // =========================================================
    _drawMonitorScreen() {
      const ctx = this.ctx;
      this._drawGradientBg(false);

      // ヘッダーバー
      fillRoundRect(ctx, 0, 0, W, 68, 0, [14, 18, 30]);
      ctx.beginPath();
      ctx.moveTo(0, 68);
      ctx.lineTo(W, 68);
      ctx.strokeStyle = rgbStr(COL.PANEL_BORDER);
      ctx.lineWidth = 2;
      ctx.stroke();

      this._drawButton(18, 16, 110, 38, "← ホーム", () => this.switchScreen("HOME"), { fontSize: 14 });

      drawText(ctx, "Arduino 接続確認・センサ値&音量・しきい値設定", 150, 14, 21, COL.GOLD, { bold: true });
      drawText(
        ctx,
        "BLE 接続シミュレーション（キー [S/A/D] [K/L/J] [W/O] やボタン・実マイクでリアルタイム検証）",
        150,
        42,
        12,
        COL.TEXT_MUTED
      );

      // ヘッダー右側ボタン群
      this._drawButton(
        704,
        16,
        132,
        38,
        this.simAutoWave ? "デモ波形: ON" : "デモ波形: OFF",
        () => {
          this.simAutoWave = !this.simAutoWave;
          this.showToast(
            this.simAutoWave
              ? "自動デモ波形 ON（Arduinoから定期的に振動・声が届く演出）"
              : "自動デモ波形 OFF（キーボードや「叩く」ボタンで手動テスト）",
            1.8
          );
        },
        {
          bg: this.simAutoWave ? [34, 54, 86] : [36, 40, 56],
          border: this.simAutoWave ? COL.CYAN : COL.PANEL_BORDER,
          fontSize: 12,
        }
      );

      this._drawButton(
        844,
        16,
        138,
        38,
        this.micStatusShort(),
        () => this.cycleMicTarget(),
        {
          bg: this.mic.active ? [28, 72, 62] : [36, 44, 66],
          border: this.mic.active ? COL.GREEN : COL.GOLD,
          fontSize: 12,
        }
      );

      this._drawButton(
        990,
        16,
        130,
        38,
        "両台 ゼロ点校正",
        () => this.calibrateSensorsSim(null),
        { bg: [32, 74, 58], border: COL.GREEN, fontSize: 12 }
      );

      this._drawButton(
        1128,
        16,
        134,
        38,
        "3D対戦へ進む →",
        () => this.switchScreen("GAME"),
        { bg: [92, 34, 42], border: TEAMS[1].primary, fontSize: 13 }
      );

      // 左右デバイスカード
      const cardW = 608;
      const cardH = 330;
      this._drawMonitorTeamCard(1, 24, 84, cardW, cardH);
      this._drawMonitorTeamCard(2, W - 24 - cardW, 84, cardW, cardH);

      // 下段チューニングパネル
      this._drawThresholdTuningPanel(24, 430, W - 48, 334);
    }

    _drawMonitorTeamCard(teamId, x, y, w, h) {
      const ctx = this.ctx;
      const team = this.teams[teamId];
      const tcol = TEAMS[teamId];
      const ts = this.teamSettings[teamId];
      const x2Thr = ts.mic_threshold_x2;
      const x3Thr = ts.mic_threshold_x3;
      const isSelected = this.tuneTarget === 0 || this.tuneTarget === teamId;

      fillRoundRect(ctx, x, y, w, h, 16, COL.PANEL);
      strokeRoundRect(
        ctx,
        x,
        y,
        w,
        h,
        16,
        isSelected ? (this.tuneTarget === 0 ? COL.GOLD : tcol.primary) : COL.PANEL_BORDER,
        isSelected ? 2.5 : 1.2
      );

      // チーム名
      drawText(ctx, `${tcol.name}  (${tcol.deviceName})`, x + 16, y + 12, 19, COL.TEXT_MAIN, { bold: true });

      // 擬似BLEステータス（クリックで切断/再接続デモ）
      const stColors = {
        connected: COL.GREEN,
        scanning: COL.YELLOW,
        connecting: COL.YELLOW,
        disconnected: COL.RED_WARN,
      };
      const dotCol = stColors[team.bleStatus] || COL.TEXT_MUTED;
      ctx.beginPath();
      ctx.arc(x + 22, y + 48, 5.5, 0, TAU);
      ctx.fillStyle = rgbStr(dotCol);
      ctx.fill();
      const micTag = this.isTeamUsingRealMic(teamId) ? "  [実マイク連動中]" : "";
      drawText(ctx, `${team.bleStatus.toUpperCase()} : ${team.bleDetail}${micTag}`, x + 34, y + 40, 12, COL.TEXT_MUTED);
      this.clickables.push({
        x: x + 12,
        y: y + 36,
        w: 260,
        h: 24,
        action: () => this.toggleSimulatedBleConnection(teamId),
      });

      // TAP ランプ
      const lampOn = team.tapFlashTimer > 0;
      const lampX = x + w - 294;
      const lampY = y + 12;
      fillRoundRect(ctx, lampX, lampY, 100, 32, 8, lampOn ? COL.GOLD : [24, 28, 42]);
      strokeRoundRect(ctx, lampX, lampY, 100, 32, 8, COL.GOLD, 1.2);
      drawText(
        ctx,
        lampOn ? "TAP検知!!" : `TAP: ${team.monitorTaps}`,
        lampX + 50,
        lampY + 16,
        13,
        lampOn ? COL.BG : COL.TEXT_MUTED,
        { bold: true, align: "center", baseline: "middle" }
      );

      // 叩くテストボタン
      this._drawButton(
        x + w - 186,
        y + 12,
        92,
        32,
        "叩くテスト",
        () => this.injectSimulatedTap(teamId, "strong"),
        { bg: [54, 42, 32], border: COL.ORANGE, fontSize: 12 }
      );

      // 個別校正ボタン
      this._drawButton(
        x + w - 86,
        y + 12,
        70,
        32,
        "校正",
        () => this.calibrateSensorsSim(teamId),
        { bg: [34, 68, 56], border: COL.GREEN, fontSize: 12 }
      );

      // 振動波形グラフ
      const gx = x + 16;
      const gy = y + 66;
      const gw = w - 32;
      const gh = 132;
      fillRoundRect(ctx, gx, gy, gw, gh, 10, [18, 22, 34]);

      const vibThr = ts.vib_threshold;
      const vibMax = ts.vib_max_delta;
      const yScaleMax = Math.max(1400, vibMax * 1.25, team.recentVibMax * 1.15);

      // グリッド線
      ctx.strokeStyle = "rgb(34,40,58)";
      ctx.lineWidth = 1;
      for (const frac of [0.25, 0.5, 0.75]) {
        const ly = gy + gh - gh * frac;
        ctx.beginPath();
        ctx.moveTo(gx + 4, ly);
        ctx.lineTo(gx + gw - 4, ly);
        ctx.stroke();
      }

      // しきい値＆強さMAXライン
      const guideLines = [
        [vibThr, COL.YELLOW, `しきい値 ${Math.round(vibThr)}`],
        [vibMax, COL.ORANGE, `強さMAX ${Math.round(vibMax)}`],
      ];
      for (const [val, col, lbl] of guideLines) {
        const py = gy + gh - Math.min(1, val / yScaleMax) * (gh - 8) - 4;
        ctx.beginPath();
        ctx.moveTo(gx + 4, py);
        ctx.lineTo(gx + gw - 4, py);
        ctx.strokeStyle = rgbStr(col);
        ctx.lineWidth = 2;
        ctx.stroke();
        drawText(ctx, lbl, gx + gw - 8, Math.max(gy + 4, py - 15), 11, col, { bold: true, align: "right" });
      }

      // 波形折れ線
      const hist = team.vibHistory;
      if (hist.length >= 2) {
        ctx.beginPath();
        const stepX = (gw - 8) / (hist.length - 1);
        for (let i = 0; i < hist.length; i++) {
          const px = gx + 4 + i * stepX;
          const py = gy + gh - 4 - Math.min(1, Math.max(0, hist[i] / yScaleMax)) * (gh - 8);
          if (i === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        ctx.strokeStyle = rgbStr(tcol.light);
        ctx.lineWidth = 2;
        ctx.stroke();
      }

      strokeRoundRect(ctx, gx, gy, gw, gh, 10, COL.PANEL_BORDER, 1);

      const [sLbl] = tapStrengthLabel(team.lastTapPower);
      const vibInfo = `振動 vibDelta: 現在 ${Math.round(team.vibDeltaPeak)}  |  直近ピーク ${Math.round(team.recentVibMax)}  |  強さ ${sLbl}(${team.lastTapPower}%)`;
      drawText(ctx, vibInfo, gx + 10, gy + 7, 12, COL.TEXT_MAIN, { bold: true });

      // マイクメーター
      const micY = gy + gh + 14;
      const tier = computeCheerTier(team.smoothMic, x2Thr, x3Thr);
      const ccol = cheerColor(tier);
      drawText(
        ctx,
        `マイク(A1): ${Math.round(team.smoothMic)} / 1000   (生値 micP2P: ${team.micRawP2p})`,
        x + 16,
        micY + 1,
        13,
        COL.TEXT_MAIN,
        { bold: true }
      );
      drawText(ctx, `×${tier} ${cheerLabel(tier)}`, x + w - 16, micY, 14, ccol, { bold: true, align: "right" });

      const bx = x + 16;
      const by = micY + 25;
      const bw = w - 32;
      const bh = 26;
      fillRoundRect(ctx, bx, by, bw, bh, 8, [18, 22, 34]);
      const fillW = Math.round((bw - 6) * Math.max(0, Math.min(1, team.smoothMic / CFG.MIC_LEVEL_MAX)));
      if (fillW > 0) {
        fillRoundRect(ctx, bx + 3, by + 3, fillW, bh - 6, 6, ccol);
      }

      for (const [thrVal, lbl] of [
        [x2Thr, "x2/発声"],
        [x3Thr, "x3"],
      ]) {
        const tx = bx + Math.round((thrVal / CFG.MIC_LEVEL_MAX) * bw);
        ctx.beginPath();
        ctx.moveTo(tx, by - 4);
        ctx.lineTo(tx, by + bh + 4);
        ctx.strokeStyle = rgbStr(COL.TEXT_MAIN);
        ctx.lineWidth = 2;
        ctx.stroke();
        drawText(ctx, lbl, tx, by + bh + 5, 11, COL.TEXT_MAIN, { bold: true, align: "center" });
      }

      strokeRoundRect(ctx, bx, by, bw, bh, 8, COL.PANEL_BORDER, 1);

      const keyHint = teamId === 1 ? "[S/A/D]叩く [W]声" : "[K/L/J]叩く [O]声";
      drawText(
        ctx,
        `※ 波形が黄線を超えるとTAP検知（${keyHint} / ステータスクリックで擬似切断テスト）`,
        x + 16,
        y + h - 24,
        11.5,
        COL.TEXT_MUTED
      );
    }

    _drawThresholdTuningPanel(x, y, w, h) {
      const ctx = this.ctx;
      fillRoundRect(ctx, x, y, w, h, 16, COL.PANEL);
      const accent = this.tuneTarget === 0 ? COL.GOLD : TEAMS[this.tuneTarget].primary;
      strokeRoundRect(ctx, x, y, w, h, 16, accent, 2);

      // タブ行
      const tabY = y + 10;
      const tabs = [
        [1, "赤 (tontonsumo_1)", TEAMS[1].primary, [92, 34, 40], 186],
        [2, "青 (tontonsumo_2)", TEAMS[2].primary, [30, 56, 102], 186],
        [0, "両チーム同時", COL.GOLD, [78, 64, 28], 140],
      ];
      let tx = x + 18;
      for (const [tid, tlabel, tborder, tbg, tw] of tabs) {
        const active = this.tuneTarget === tid;
        this._drawButton(tx, tabY, tw, 34, tlabel, () => this.setTuneTarget(tid), {
          bg: active ? tbg : [24, 28, 42],
          border: active ? tborder : COL.PANEL_BORDER,
          textColor: active ? COL.TEXT_MAIN : COL.TEXT_MUTED,
          fontSize: 13,
          bold: active,
        });
        tx += tw + 10;
      }

      if (this.tuneTarget === 1 || this.tuneTarget === 2) {
        const otherShort = TEAMS[this.tuneTarget === 1 ? 2 : 1].short;
        this._drawButton(
          x + w - 436,
          tabY,
          134,
          34,
          `${otherShort}へコピー`,
          () => this.copySettingsToOtherTeam(),
          { bg: [38, 48, 70], border: COL.PANEL_BORDER, fontSize: 13 }
        );
      }

      this._drawButton(x + w - 292, tabY, 126, 34, "初期値に戻す", () => this.resetSettingsDefault(), {
        bg: [52, 42, 48],
        border: [180, 110, 110],
        fontSize: 13,
      });

      this._drawButton(
        x + w - 156,
        tabY,
        138,
        34,
        "Arduinoへ再送信",
        () => this.pushSettingsToArduinoSim(null, false),
        { bg: [36, 62, 92], border: TEAMS[2].primary, fontSize: 13 }
      );

      // 6つの設定コントロール
      const controls = [
        ["vib_threshold", "振動 最小しきい値", "", 20, 40, 2000, COL.YELLOW, true, "静止ノイズより大きく設定"],
        ["vib_max_delta", "振動 強さMAX上限", "", 50, 200, 3500, COL.ORANGE, true, "強タップ時のピークに合わせる"],
        ["tap_cooldown_ms", "連打クールダウン", "ms", 10, 40, 400, TEAMS[1].light, true, "二重検知するなら増やす"],
        ["mic_threshold_x2", "マイク 掛け声/応援ライン", "", 25, 80, 850, COL.YELLOW, false, "掛け声検知＆応援の境目"],
        ["mic_threshold_x3", "マイク 全力(×3)ライン", "", 25, 150, 980, COL.ORANGE, false, "全力シャウトの目安"],
        ["mic_max_raw_p2p", "マイク 生値MAX (micP2P)", "", 100, 300, 3800, COL.GREEN, true, "叫んだ時のmicP2Pに合わせる"],
      ];

      const cols = 3;
      const cellW = Math.floor((w - 36 - 24) / cols);
      const cellH = 86;
      controls.forEach(([key, label, unit, step, minV, maxV, cellAccent, syncBle, helpTxt], idx) => {
        const colI = idx % cols;
        const rowI = Math.floor(idx / cols);
        const cx = x + 18 + colI * (cellW + 12);
        const cy = y + 54 + rowI * (cellH + 10);

        fillRoundRect(ctx, cx, cy, cellW, cellH, 12, [22, 26, 40]);
        strokeRoundRect(ctx, cx, cy, cellW, cellH, 12, COL.PANEL_BORDER, 1);

        drawText(ctx, label, cx + 12, cy + 7, 14, cellAccent, { bold: true });
        drawText(ctx, helpTxt, cx + 12, cy + 26, 11, COL.TEXT_MUTED);

        const btnY = cy + 46;
        this._drawButton(
          cx + 12,
          btnY,
          62,
          30,
          `-${step}`,
          () => this.adjustSetting(key, -step, minV, maxV, syncBle),
          { fontSize: 14 }
        );

        let valStr;
        let valSize;
        if (this.tuneTarget === 0) {
          const v1 = Math.round(this.teamSettings[1][key]);
          const v2 = Math.round(this.teamSettings[2][key]);
          valStr = v1 === v2 ? `${v1}${unit}` : `${v1} / ${v2}`;
          valSize = v1 === v2 ? 20 : 17;
        } else {
          valStr = `${Math.round(this.teamSettings[this.tuneTarget][key])}${unit}`;
          valSize = 21;
        }
        drawText(ctx, valStr, cx + cellW * 0.5, btnY + 15, valSize, COL.TEXT_MAIN, {
          bold: true,
          align: "center",
          baseline: "middle",
        });

        this._drawButton(
          cx + cellW - 74,
          btnY,
          62,
          30,
          `+${step}`,
          () => this.adjustSetting(key, step, minV, maxV, syncBle),
          { fontSize: 14 }
        );
      });

      // 音量設定バー
      const ax0 = x + 18;
      const ay0 = y + 250;
      const aw = w - 36;
      const ah = 68;
      fillRoundRect(ctx, ax0, ay0, aw, ah, 12, [20, 26, 42]);
      strokeRoundRect(ctx, ax0, ay0, aw, ah, 12, COL.CYAN, 1);

      const audioSpecs = [
        ["beat_volume", "リズム音 (ピッピッピ)", "beat_strong", COL.GOLD, ax0 + 14],
        ["se_volume", "効果音 (太鼓・掛け声・必殺)", "tap_strong", COL.CYAN, ax0 + 530],
      ];
      for (const [akey, alabel, testSnd, acol, sx] of audioSpecs) {
        const val = Math.round(this.audioSettings[akey] ?? 100);
        drawText(ctx, alabel, sx, ay0 + 7, 13, acol, { bold: true });
        const by = ay0 + 29;
        this._drawButton(sx, by, 54, 28, "-10%", () => this.adjustAudioSetting(akey, -10, testSnd), {
          fontSize: 12,
        });

        const barX = sx + 62;
        const barY = by + 6;
        const barW = 130;
        const barH = 16;
        fillRoundRect(ctx, barX, barY, barW, barH, 8, [14, 18, 30]);
        const fw = Math.round((barW - 4) * Math.max(0, Math.min(1, val / 100)));
        if (fw > 0) {
          fillRoundRect(ctx, barX + 2, barY + 2, fw, barH - 4, 6, this.sound.muted ? COL.TEXT_MUTED : acol);
        }
        strokeRoundRect(ctx, barX, barY, barW, barH, 8, COL.PANEL_BORDER, 1);

        drawText(ctx, `${val}%`, sx + 224, by + 14, 15, COL.TEXT_MAIN, {
          bold: true,
          align: "center",
          baseline: "middle",
        });
        this._drawButton(sx + 256, by, 54, 28, "+10%", () => this.adjustAudioSetting(akey, 10, testSnd), {
          fontSize: 12,
        });
        this._drawButton(
          sx + 318,
          by,
          68,
          28,
          "試聴",
          () => {
            this.sound.muted = false;
            this.sound.play(testSnd);
          },
          { bg: [34, 48, 70], border: acol, fontSize: 13 }
        );
      }

      const muteLbl = this.sound.muted ? "ミュート中" : "音声 ON";
      this._drawButton(ax0 + aw - 134, ay0 + 18, 120, 32, muteLbl, () => this.toggleMute(), {
        bg: this.sound.muted ? [88, 34, 38] : [28, 66, 52],
        border: this.sound.muted ? COL.RED_WARN : COL.GREEN,
        fontSize: 14,
      });
    }

    // =========================================================
    // 8. 画面 3: キーボード（＋マイク）3D対戦画面
    // =========================================================
    _buildGame3DScene() {
      const r = this.renderer;
      r.setViewportCenter(W * 0.5, H * 0.4);
      r.beginFrame();

      const clashX = (this.displayPosition / CFG.DOHYO_LIMIT) * 3.1;
      const orbit =
        this.phase === "FINISHED"
          ? Math.sin(this.finishTimer * 1.1) * 2.2
          : Math.sin(this.animTime * 0.45) * 0.45;
      const sx = this.camShake > 0.01 ? (Math.random() * 2 - 1) * this.camShake : 0;
      const sy = this.camShake > 0.01 ? (Math.random() * 2 - 1) * this.camShake : 0;

      r.setCamera(
        [clashX * 0.45 + orbit + sx, 5.4 - this.camZoom * 0.45 + sy, 11.8 - this.camZoom * 1.35],
        [clashX * 0.55, 1.05, 0]
      );

      const by = -this.dohyoBounce * 0.35;
      const tilt = [0, 0, this.dohyoTilt];
      this._addDohyoStage3D(by, tilt, true);

      if (this.beatPulse > 0.05) {
        const pulseR = 3.85 + (1 - this.beatPulse) * 0.9;
        r.addRing3D([0, 0.22 + by, 0], pulseR, this.isClimax ? COL.ORANGE : COL.GOLD, 28, 2, -0.05);
      }

      const sep = this.phase === "READY" || this.phase === "COUNTDOWN" || this.phase === "CALIBRATING" ? 1.25 : 0.86;
      let p1x = clashX - sep + this.teams[1].lunge * 0.24 - this.teams[1].hurtRecoil * 0.45;
      let p2x = clashX + sep - this.teams[2].lunge * 0.24 + this.teams[2].hurtRecoil * 0.45;

      let p1Fall = 0;
      let p2Fall = 0;
      if (this.phase === "FINISHED") {
        const fp = Math.min(1, this.finishTimer * 1.9);
        if (this.winner === 1) {
          p2x += fp * 2.6;
          p2Fall = fp;
        } else if (this.winner === 2) {
          p1x -= fp * 2.6;
          p1Fall = fp;
        }
      }

      this._addRikishi3D(1, p1x, 0.24 + by, 0, 1, p1Fall, false);
      this._addRikishi3D(2, p2x, 0.24 + by, 0, -1, p2Fall, false);

      for (const sw of this.shockwaves) {
        r.addRing3D([sw.x, sw.y, sw.z], sw.radius, sw.color, 24, 4, -0.2);
      }
      for (const p of this.particles) {
        r.addSphereDot([p.x, p.y, p.z], p.radius, p.color, -0.22);
      }
    }

    _drawGameScreen() {
      this._drawGradientBg(this.isClimax);
      this._buildGame3DScene();
      this.renderer.flush(this.ctx);

      this._drawBurstBanner();
      this._drawGameTopHud();
      this._drawTeamJudgePopups();
      this._drawRhythmBar();
      this._drawGameBottomPanels();
      this._drawBanners();
      this._drawPhaseOverlays();
    }

    _drawBurstBanner() {
      if (!this.burst || this.phase !== "FIGHTING") return;
      const ctx = this.ctx;
      const b = this.burst;
      const atkSt = TEAMS[b.attackerId];
      const defSt = TEAMS[b.defenderId];
      const pulse = 0.5 + 0.5 * Math.sin(this.animTime * 14);

      const edgeW = 10;
      const edgeX = b.attackerId === 1 ? 0 : W - edgeW;
      ctx.fillStyle = rgbStr(pulse > 0.5 ? atkSt.light : atkSt.primary);
      ctx.fillRect(edgeX, 102, edgeW, H - 102);

      const bw = 680;
      const bh = 56;
      const bx = (W - bw) * 0.5;
      const by = 108;
      fillRoundRect(ctx, bx, by, bw, bh, 14, b.attackerId === 1 ? [140, 26, 34] : [22, 60, 140]);
      strokeRoundRect(ctx, bx, by, bw, bh, 14, pulse > 0.45 ? COL.GOLD : atkSt.light, 4);

      const arrow = b.attackerId === 1 ? "←←" : "→→";
      drawText(ctx, `${arrow} ${atkSt.name} の どすこいバースト!! ${arrow}`, W * 0.5, by + 6, 21, COL.TEXT_MAIN, {
        bold: true,
        align: "center",
      });
      drawText(
        ctx,
        `攻撃(${atkSt.short}): ドン・ドン・休み・ドーン(+声)   ｜   防御(${defSt.short}): 休み→弱ドン+短声`,
        W * 0.5,
        by + 35,
        12,
        COL.GOLD,
        { bold: true, align: "center" }
      );
    }

    _drawGameTopHud() {
      const ctx = this.ctx;
      fillRoundRect(ctx, 0, 0, W, 102, 0, [14, 18, 30]);
      ctx.beginPath();
      ctx.moveTo(0, 102);
      ctx.lineTo(W, 102);
      ctx.strokeStyle = rgbStr(COL.PANEL_BORDER);
      ctx.lineWidth = 2;
      ctx.stroke();

      this._drawButton(14, 12, 88, 32, "← ホーム", () => this.switchScreen("HOME"), { fontSize: 13 });
      this._drawButton(14, 52, 88, 32, "設定・音量", () => this.switchScreen("MONITOR"), {
        bg: [30, 62, 52],
        border: COL.GREEN,
        fontSize: 12,
      });

      // タイマー
      const timerCol = this.isClimax ? COL.ORANGE : COL.GOLD;
      drawText(ctx, `${this.remainingSec.toFixed(1).padStart(4, "0")}s`, W * 0.5, 6, 34, timerCol, {
        bold: true,
        align: "center",
      });

      const subTxt = this.isClimax
        ? "大一番!! 必殺ゲージ1.5倍!!"
        : `BPM ${Math.round(CFG.BPM)}  |  キーボード（＋マイク）3D対戦`;
      drawText(ctx, subTxt, W * 0.5, 45, 13, this.isClimax ? COL.ORANGE : COL.TEXT_MUTED, {
        bold: this.isClimax,
        align: "center",
      });

      // 土俵押し合いゲージ
      const gx = 380;
      const gy = 66;
      const gw = W - 760;
      const gh = 24;
      fillRoundRect(ctx, gx, gy, gw, gh, 12, [30, 36, 54]);
      const ratio = Math.max(0, Math.min(1, (this.displayPosition + CFG.DOHYO_LIMIT) / (2 * CFG.DOHYO_LIMIT)));
      const mx = gx + ratio * gw;
      const cx = gx + gw * 0.5;
      if (mx > cx) {
        fillRoundRect(ctx, cx, gy + 3, mx - cx, gh - 6, 6, TEAMS[1].primary);
      } else if (mx < cx) {
        fillRoundRect(ctx, mx, gy + 3, cx - mx, gh - 6, 6, TEAMS[2].primary);
      }
      strokeRoundRect(ctx, gx, gy, gw, gh, 12, COL.PANEL_BORDER, 2);

      ctx.beginPath();
      ctx.moveTo(cx, gy - 3);
      ctx.lineTo(cx, gy + gh + 3);
      ctx.strokeStyle = rgbStr(COL.TEXT_MAIN);
      ctx.lineWidth = 2;
      ctx.stroke();

      ctx.beginPath();
      ctx.arc(mx, gy + gh * 0.5, 9, 0, TAU);
      ctx.fillStyle = rgbStr(COL.GOLD);
      ctx.fill();

      // 左右チームバッジ
      const badgeSpecs = [
        [1, 110, 12, 256, 78],
        [2, W - 270, 12, 256, 78],
      ];
      for (const [tid, bx, by, bw, bh] of badgeSpecs) {
        const t = this.teams[tid];
        const st = TEAMS[tid];
        const isAtk = this.burst && this.phase === "FIGHTING" && this.burst.attackerId === tid;
        const isDef = this.burst && this.phase === "FIGHTING" && this.burst.defenderId === tid;

        fillRoundRect(ctx, bx, by, bw, bh, 12, isAtk ? st.dark : COL.PANEL);
        strokeRoundRect(
          ctx,
          bx,
          by,
          bw,
          bh,
          12,
          isAtk ? COL.GOLD : isDef ? COL.CYAN : st.primary,
          isAtk ? 4 : isDef ? 3 : 2
        );
        drawText(ctx, st.name, bx + 10, by + 10, 16, COL.TEXT_MAIN, { bold: true });

        if (isAtk) {
          drawText(ctx, "★ バースト攻撃!!", bx + bw - 10, by + 11, 14, COL.GOLD, { bold: true, align: "right" });
        } else if (isDef) {
          drawText(ctx, "◆ 踏ん張り防御", bx + bw - 10, by + 11, 14, COL.CYAN, { bold: true, align: "right" });
        } else {
          const scol = t.syncRatePct >= 70 ? COL.GOLD : t.syncRatePct >= 40 ? COL.GREEN : COL.TEXT_MUTED;
          drawText(ctx, `シンクロ ${t.syncRatePct}%`, bx + bw - 10, by + 11, 15, scol, { bold: true, align: "right" });
        }

        const useMic = this.isTeamUsingRealMic(tid);
        const dotCol = useMic ? COL.GREEN : COL.GOLD;
        const stTxt = useMic ? "KEYBOARD + 実マイク(声)" : "KEYBOARD (W/Oで声)";
        ctx.beginPath();
        ctx.arc(bx + 16, by + 56, 5, 0, TAU);
        ctx.fillStyle = rgbStr(dotCol);
        ctx.fill();
        drawText(ctx, stTxt, bx + 28, by + 49, 12, useMic ? COL.GREEN : COL.TEXT_MUTED, { bold: useMic });
      }
    }

    _drawRhythmBar() {
      const ctx = this.ctx;
      const barW = 588;
      const barH = 64;
      const barY = H - 210;
      const specs = [
        [1, 24],
        [2, W - 24 - barW],
      ];
      const baseT = this.phase === "COUNTDOWN" || this.phase === "FIGHTING" ? this.songTime : this.animTime;
      const curB = Math.floor(baseT / CFG.BEAT_SEC);
      const pxPerSec = 215.0;
      const goodW = Math.round(CFG.GOOD_WINDOW_SEC * pxPerSec * 2);
      const perfW = Math.round(CFG.PERFECT_WINDOW_SEC * pxPerSec * 2);
      const pulse = 0.5 + 0.5 * Math.sin(this.animTime * 14);

      for (const [tid, bx] of specs) {
        const t = this.teams[tid];
        const st = TEAMS[tid];
        const isBurst = this.burst && this.phase === "FIGHTING";
        const isAtk = isBurst && this.burst.attackerId === tid;
        const isDef = isBurst && this.burst.defenderId === tid;

        const fxActive = t.rhythmFxTimer > 0 && !!t.rhythmFxGrade;
        const fxProg = fxActive ? 1 - t.rhythmFxTimer / Math.max(0.01, t.rhythmFxMaxTime) : 1;
        const fxIsMiss = fxActive && ["MISS", "SPAM", "BURST_NG"].includes(t.rhythmFxGrade);
        const fxIsGreat = fxActive && ["SYNC", "PERFECT", "BURST_OK", "GUARD_OK"].includes(t.rhythmFxGrade);
        const fxIsGood = fxActive && t.rhythmFxGrade === "GOOD";

        let bgCol;
        let borderCol;
        let borderW;
        if (fxIsMiss && fxProg < 0.45) {
          bgCol = [54, 18, 22];
          borderCol = COL.RED_WARN;
          borderW = 3;
        } else if (isAtk) {
          bgCol = tid === 1 ? [56, 18, 24] : [16, 30, 62];
          borderCol = pulse > 0.5 ? COL.GOLD : st.light;
          borderW = 4;
        } else if (isDef) {
          bgCol = [14, 34, 46];
          borderCol = COL.CYAN;
          borderW = 3;
        } else if (t.chargeReady) {
          bgCol = [34, 30, 20];
          borderCol = COL.GOLD;
          borderW = 3;
        } else {
          bgCol = [18, 22, 36];
          borderCol = st.primary;
          borderW = 2;
        }

        fillRoundRect(ctx, bx, barY, barW, barH, 14, bgCol);
        strokeRoundRect(ctx, bx, barY, barW, barH, 14, borderCol, borderW);

        const shakeX = fxIsMiss ? Math.round(Math.sin(fxProg * 38) * 5 * (1 - fxProg)) : 0;
        const hitX = bx + barW * 0.5;
        const ringX = hitX + shakeX;
        const ringY = barY + barH * 0.5;

        const goodCol = isAtk && tid === 1 ? [64, 38, 44] : isAtk && tid === 2 ? [30, 48, 80] : [34, 44, 68];
        fillRoundRect(ctx, hitX - goodW * 0.5, barY + 6, goodW, barH - 12, 8, goodCol);
        fillRoundRect(ctx, hitX - perfW * 0.5, barY + 6, perfW, barH - 12, 6, [68, 58, 28]);

        ctx.beginPath();
        ctx.moveTo(hitX, barY + 4);
        ctx.lineTo(hitX, barY + barH - 4);
        ctx.strokeStyle = "rgb(110,120,146)";
        ctx.lineWidth = 1;
        ctx.stroke();

        // ターゲット丸枠
        const targetR = 22;
        let targetFill = [26, 32, 48];
        if (fxIsGreat && fxProg < 0.4) targetFill = t.rhythmFxColor;
        else if (fxIsGood && fxProg < 0.35) targetFill = [36, 98, 118];
        else if (fxIsMiss && fxProg < 0.4) targetFill = [92, 24, 28];

        ctx.beginPath();
        ctx.arc(ringX, ringY, targetR, 0, TAU);
        ctx.fillStyle = rgbStr(targetFill);
        ctx.fill();

        const targetBd =
          fxActive && fxProg < 0.65 ? t.rhythmFxColor : t.chargeReady ? COL.GOLD : [210, 214, 228];
        ctx.strokeStyle = rgbStr(targetBd);
        ctx.lineWidth = 3;
        ctx.stroke();

        ctx.beginPath();
        ctx.arc(ringX, ringY, targetR - 5, 0, TAU);
        ctx.strokeStyle = "rgb(140,148,170)";
        ctx.lineWidth = 1;
        ctx.stroke();

        // バー上ラベル
        let tagTxt;
        let tagBg;
        let tagFg;
        let guideTxt;
        let guideCol;
        if (isAtk) {
          tagTxt = `★ ${st.short} バースト攻撃!!`;
          tagBg = st.primary;
          tagFg = COL.TEXT_MAIN;
          guideTxt = "ドン・ドン・休み・ドーン(+声)";
          guideCol = COL.GOLD;
        } else if (isDef) {
          tagTxt = `◆ ${st.short} 踏ん張り防御`;
          tagBg = COL.CYAN;
          tagFg = [14, 22, 32];
          guideTxt = "3拍目「休み」→ 4拍目「弱ドン+短声」!";
          guideCol = COL.CYAN;
        } else if (t.chargeReady) {
          tagTxt = `${st.short} リズム`;
          tagBg = st.primary;
          tagFg = COL.TEXT_MAIN;
          guideTxt = "★ ため完了! 次の一撃で威力1.55倍 & ゲージ2倍!";
          guideCol = COL.GOLD;
        } else {
          tagTxt = `${st.short} リズム`;
          tagBg = st.primary;
          tagFg = COL.TEXT_MAIN;
          guideTxt = "丸枠に合わせて「ドン！」+「ヨイショ！」 (1拍休み＝ため)";
          guideCol = [218, 226, 244];
        }

        const tagW = measureTextW(ctx, tagTxt, 12, true) + 14;
        fillRoundRect(ctx, bx + 4, barY - 24, tagW, 20, 6, tagBg);
        drawText(ctx, tagTxt, bx + 11, barY - 14, 12, tagFg, { bold: true, baseline: "middle" });

        const gsW = measureTextW(ctx, guideTxt, 12, !!(isBurst || t.chargeReady)) + 12;
        fillRoundRect(ctx, bx + 4 + tagW + 4, barY - 24, gsW, 20, 6, [16, 20, 32]);
        drawText(ctx, guideTxt, bx + 4 + tagW + 10, barY - 14, 12, guideCol, {
          bold: !!(isBurst || t.chargeReady),
          baseline: "middle",
        });

        // ノーツ
        for (let bIdx = curB - 2; bIdx <= curB + 4; bIdx++) {
          const dtBeat = bIdx * CFG.BEAT_SEC - baseT;
          const nx = hitX + dtBeat * pxPerSec;
          if (nx < bx + 20 || nx > bx + barW - 20) continue;

          let label = "";
          let ncol = bIdx % 4 === 0 ? COL.GOLD : st.light;
          let rad = bIdx % 4 === 0 ? 15 : 13;
          let isPill = false;
          let badgeChar = "";
          let badgeFg = [18, 22, 32];

          const res = this.phase === "FIGHTING" ? t.beatResults.get(bIdx) : null;

          if (isAtk && this.burst) {
            const step = bIdx - this.burst.startBeat;
            if (step === 0 || step === 1) {
              const done = this.burst.stepStatus[step] === "ok";
              label = done ? "良!" : "ドン!";
              ncol = done ? COL.GREEN : st.light;
              rad = 16;
              isPill = true;
            } else if (step === 2) {
              label = "休み";
              ncol = COL.RED_WARN;
              rad = 15;
              isPill = true;
            } else if (step === 3) {
              label = "ドーン!!";
              ncol = pulse > 0.5 ? COL.GOLD : COL.ORANGE;
              rad = 19;
              isPill = true;
            }
          } else if (isDef && this.burst) {
            const step = bIdx - this.burst.startBeat;
            if (step === 0 || step === 1) {
              ncol = COL.TEXT_MUTED;
              rad = 9;
            } else if (step === 2) {
              label = "休み!";
              ncol = COL.RED_WARN;
              rad = 15;
              isPill = true;
            } else if (step === 3) {
              label = this.burst.guardSucceeded ? "良!防御" : "弱+声!";
              ncol = this.burst.guardSucceeded ? COL.GREEN : COL.CYAN;
              rad = 18;
              isPill = true;
            }
          } else if (res === "SYNC") {
            ncol = COL.GOLD;
            rad = 16;
            badgeChar = "★";
          } else if (res === "PERFECT") {
            ncol = COL.GOLD;
            rad = 15;
            badgeChar = "良";
          } else if (res === "GOOD") {
            ncol = COL.CYAN;
            rad = 14;
            badgeChar = "可";
          } else if (res === "MISS" || res === "BURST_NG") {
            ncol = COL.RED_WARN;
            rad = 14;
            badgeChar = "×";
            badgeFg = COL.TEXT_MAIN;
          } else if (t.chargeReady && bIdx >= curB) {
            label = "ため!";
            ncol = COL.GOLD;
            rad = 15;
            isPill = true;
          }

          if (isPill) {
            const tw = measureTextW(ctx, label, 12, true);
            const pillW = Math.max(rad * 2 + 10, tw + 14);
            const pillH = 30;
            fillRoundRect(ctx, nx - pillW * 0.5, ringY - pillH * 0.5, pillW, pillH, 12, ncol);
            strokeRoundRect(ctx, nx - pillW * 0.5, ringY - pillH * 0.5, pillW, pillH, 12, [20, 24, 38], 2);
            drawText(ctx, label, nx, ringY, 12, [18, 22, 32], {
              bold: true,
              align: "center",
              baseline: "middle",
            });
          } else {
            ctx.beginPath();
            ctx.arc(nx, ringY, rad, 0, TAU);
            ctx.fillStyle = rgbStr(ncol);
            ctx.fill();
            ctx.strokeStyle = res ? "rgb(20,24,38)" : "rgb(245,246,250)";
            ctx.lineWidth = 2;
            ctx.stroke();
            if (badgeChar) {
              drawText(ctx, badgeChar, nx, ringY, 13, badgeFg, {
                bold: true,
                align: "center",
                baseline: "middle",
              });
            }
          }
        }

        // ヒットエフェクト
        if (fxActive) {
          if (t.rhythmFxTimer > 0.14) {
            const mkX = Math.max(bx + 12, Math.min(bx + barW - 12, hitX + t.rhythmFxOffset * pxPerSec));
            ctx.beginPath();
            ctx.moveTo(mkX, barY + 8);
            ctx.lineTo(mkX, barY + barH - 8);
            ctx.strokeStyle = rgbStr(t.rhythmFxColor);
            ctx.lineWidth = 3;
            ctx.stroke();
          }

          if (fxIsMiss) {
            const xr = 11;
            ctx.strokeStyle = rgbStr(COL.RED_WARN);
            ctx.lineWidth = 4;
            ctx.beginPath();
            ctx.moveTo(ringX - xr, ringY - xr);
            ctx.lineTo(ringX + xr, ringY + xr);
            ctx.moveTo(ringX + xr, ringY - xr);
            ctx.lineTo(ringX - xr, ringY + xr);
            ctx.stroke();
          } else {
            const expR = targetR + fxProg * 28;
            const expW = Math.max(1, 5 * (1 - fxProg));
            ctx.beginPath();
            ctx.arc(ringX, ringY, expR, 0, TAU);
            ctx.strokeStyle = rgbStr(t.rhythmFxColor);
            ctx.lineWidth = expW;
            ctx.stroke();

            if (fxIsGreat) {
              ctx.beginPath();
              ctx.arc(ringX, ringY, targetR + 6 + fxProg * 40, 0, TAU);
              ctx.strokeStyle = rgbStr(t.rhythmFxGrade === "SYNC" ? COL.ORANGE : COL.GOLD);
              ctx.lineWidth = Math.max(1, expW - 1);
              ctx.stroke();
              for (let si = 0; si < 8; si++) {
                const ang = si * (TAU / 8) + fxProg * 0.6;
                const dist = targetR + 4 + fxProg * 32;
                ctx.beginPath();
                ctx.arc(ringX + Math.cos(ang) * dist, ringY + Math.sin(ang) * dist, Math.max(1, 4 * (1 - fxProg)), 0, TAU);
                ctx.fillStyle = rgbStr(COL.GOLD);
                ctx.fill();
              }
            }
          }

          // ポップ判定バッジ
          const popY = barY - 56 - fxProg * 10;
          const lblW = measureTextW(ctx, t.rhythmFxLabel, 17, true);
          const subW = t.rhythmFxSub ? measureTextW(ctx, t.rhythmFxSub, 12, true) : 0;
          const gapW = t.rhythmFxSub ? 8 : 0;
          const boxW = lblW + subW + 24 + gapW;
          const boxH = 26;
          fillRoundRect(ctx, hitX - boxW * 0.5, popY, boxW, boxH, 10, [14, 18, 30]);
          strokeRoundRect(ctx, hitX - boxW * 0.5, popY, boxW, boxH, 10, t.rhythmFxColor, 2);
          drawText(ctx, t.rhythmFxLabel, hitX - boxW * 0.5 + 12, popY + 13, 17, t.rhythmFxColor, {
            bold: true,
            baseline: "middle",
          });
          if (t.rhythmFxSub) {
            drawText(ctx, t.rhythmFxSub, hitX - boxW * 0.5 + 12 + lblW + gapW, popY + 13, 12, COL.TEXT_MAIN, {
              bold: true,
              baseline: "middle",
            });
          }
        }
      }
    }

    _drawGameBottomPanels() {
      const ctx = this.ctx;
      const panelY = H - 134;
      const panelH = 120;
      const panelW = 436;

      for (const [tid, px] of [
        [1, 24],
        [2, W - 24 - panelW],
      ]) {
        const t = this.teams[tid];
        const st = TEAMS[tid];
        const isAtk = this.burst && this.phase === "FIGHTING" && this.burst.attackerId === tid;
        const isDef = this.burst && this.phase === "FIGHTING" && this.burst.defenderId === tid;
        const panelBg = isAtk && tid === 1 ? [48, 20, 28] : isAtk && tid === 2 ? [18, 32, 60] : COL.PANEL;
        const panelBorder = isAtk ? COL.GOLD : isDef ? COL.CYAN : st.primary;

        fillRoundRect(ctx, px, panelY, panelW, panelH, 14, panelBg);
        strokeRoundRect(ctx, px, panelY, panelW, panelH, 14, panelBorder, isAtk ? 4 : isDef ? 3 : 2);

        drawText(ctx, "必殺ゲージ (ため2倍)", px + 14, panelY + 10, 14, COL.TEXT_MAIN, { bold: true });

        if (isAtk) {
          drawText(ctx, "★ バースト攻撃中!!", px + panelW - 14, panelY + 10, 14, COL.GOLD, {
            bold: true,
            align: "right",
          });
        } else if (isDef) {
          drawText(ctx, "◆ 踏ん張り防御!!", px + panelW - 14, panelY + 10, 14, COL.CYAN, {
            bold: true,
            align: "right",
          });
        } else if (t.chargeReady) {
          drawText(ctx, "★ ため完了 (x1.55 / ゲージ2倍)", px + panelW - 14, panelY + 10, 13, COL.GOLD, {
            bold: true,
            align: "right",
          });
        } else if (t.voiceFatigued) {
          drawText(ctx, "⚠ 叫びっぱなし！息継ぎ！", px + panelW - 14, panelY + 10, 13, COL.RED_WARN, {
            bold: true,
            align: "right",
          });
        }

        // 必殺ゲージ 3セグメント
        const segW = Math.floor((panelW - 28 - 16) / 3);
        for (let i = 0; i < 3; i++) {
          const sx = px + 14 + i * (segW + 8);
          const sy = panelY + 34;
          fillRoundRect(ctx, sx, sy, segW, 18, 6, [36, 42, 62]);
          const frac = Math.max(0, Math.min(1, t.burstGauge - i));
          if (frac > 0) {
            const fc = t.burstGauge >= CFG.BURST_REQUIRED_GAUGE ? COL.ORANGE : COL.GOLD;
            fillRoundRect(ctx, sx, sy, Math.round(segW * frac), 18, 6, fc);
          }
          strokeRoundRect(ctx, sx, sy, segW, 18, 6, COL.PANEL_BORDER, 1);
        }

        const micSub = this.isTeamUsingRealMic(tid)
          ? "応援マイク（ブラウザ実マイク入力中）"
          : "応援マイク（立ち上がり検知）";
        drawText(ctx, micSub, px + 14, panelY + 59, 12.5, this.isTeamUsingRealMic(tid) ? COL.GREEN : COL.TEXT_MUTED, {
          bold: this.isTeamUsingRealMic(tid),
        });
        if (t.voiceFlashTimer > 0) {
          drawText(ctx, "ヨイショ!! 検知!", px + panelW - 14, panelY + 58, 14, COL.CYAN, {
            bold: true,
            align: "right",
          });
        }

        const mx = px + 14;
        const my = panelY + 79;
        const mw = panelW - 28;
        const mh = 16;
        fillRoundRect(ctx, mx, my, mw, mh, 8, [20, 24, 38]);
        const micRatio = Math.max(0, Math.min(1, this._normalizeMic(t, t.smoothMic) / CFG.MIC_LEVEL_MAX));
        const mcol = t.voiceFatigued ? COL.RED_WARN : t.voiceFlashTimer > 0 ? COL.CYAN : COL.GREEN;
        if (micRatio > 0) {
          fillRoundRect(ctx, mx, my, Math.round(mw * micRatio), mh, 8, mcol);
        }
        const thX = mx + Math.round(mw * (this._voiceOnsetThreshold(tid) / CFG.MIC_LEVEL_MAX));
        ctx.beginPath();
        ctx.moveTo(thX, my - 2);
        ctx.lineTo(thX, my + mh + 2);
        ctx.strokeStyle = rgbStr(COL.GOLD);
        ctx.lineWidth = 2;
        ctx.stroke();

        const hint =
          tid === 1 ? "[S]弱 [A]中 [D]強  |  [W]掛け声 (or 実マイク)" : "[K]弱 [L]中 [J]強  |  [O]掛け声 (or 実マイク)";
        drawText(ctx, hint, px + 14, panelY + 99, 12, COL.TEXT_MUTED);
      }

      // 中央コンパクトパネル（実マイク切替＋音量調整）
      const vx = 474;
      const vw = 332;
      const vh = 104;
      fillRoundRect(ctx, vx, panelY, vw, vh, 12, COL.PANEL);
      strokeRoundRect(ctx, vx, panelY, vw, vh, 12, COL.PANEL_BORDER, 1);

      // 実マイク切替ボタン（上段左）
      this._drawButton(vx + 10, panelY + 6, 174, 24, `🎙 ${this.micStatusShort()}`, () => this.cycleMicTarget(), {
        bg: this.mic.active ? [24, 68, 56] : [32, 42, 64],
        border: this.mic.active ? COL.GREEN : COL.GOLD,
        fontSize: 11.5,
      });

      // ミュートボタン（上段右）
      this._drawButton(
        vx + vw - 90,
        panelY + 6,
        80,
        24,
        this.sound.muted ? "ミュート" : "音声ON",
        () => this.toggleMute(),
        {
          bg: this.sound.muted ? [88, 34, 38] : [28, 66, 52],
          border: this.sound.muted ? COL.RED_WARN : COL.GREEN,
          fontSize: 11,
        }
      );

      const miniRows = [
        ["beat_volume", "ピッ音", "beat_strong", COL.GOLD, panelY + 38],
        ["se_volume", "効果音", "tap_strong", COL.CYAN, panelY + 70],
      ];
      for (const [akey, albl, tsnd, acol, ry] of miniRows) {
        const val = Math.round(this.audioSettings[akey] ?? 100);
        drawText(ctx, albl, vx + 12, ry + 5, 12, acol, { bold: true });
        this._drawButton(vx + 68, ry, 44, 24, "-10", () => this.adjustAudioSetting(akey, -10, tsnd), {
          fontSize: 12,
        });
        drawText(ctx, `${val}%`, vx + 144, ry + 12, 13, COL.TEXT_MAIN, {
          bold: true,
          align: "center",
          baseline: "middle",
        });
        this._drawButton(vx + 176, ry, 44, 24, "+10", () => this.adjustAudioSetting(akey, 10, tsnd), {
          fontSize: 12,
        });
        this._drawButton(
          vx + vw - 98,
          ry,
          88,
          24,
          "試聴",
          () => {
            this.sound.muted = false;
            this.sound.play(tsnd);
          },
          { bg: [32, 44, 66], border: acol, fontSize: 11 }
        );
      }

      drawText(ctx, "[SPACE]開始 [C]個人校正 [M]音 [R]リセット [ESC]ホーム", W * 0.5, H - 22, 11.5, COL.TEXT_MUTED, {
        align: "center",
      });
    }

    _drawTeamJudgePopups() {
      const baseY = this.burst && this.phase === "FIGHTING" ? 188 : 140;
      for (const [tid, bx] of [
        [1, 210],
        [2, W - 210],
      ]) {
        const t = this.teams[tid];
        if (t.lastJudgeTimer > 0 && t.lastJudgeText) {
          const yOff = (1.05 - t.lastJudgeTimer) * 24;
          drawText(this.ctx, t.lastJudgeText, bx, baseY - yOff, 20, t.lastJudgeColor, {
            bold: true,
            align: "center",
            shadow: true,
          });
        }
      }
    }

    _drawBanners() {
      for (const bn of this.banners) {
        drawText(this.ctx, bn.text, bn.x, bn.y, bn.size, bn.color, {
          bold: true,
          align: "center",
          shadow: true,
        });
      }
    }

    _drawPhaseOverlays() {
      const ctx = this.ctx;
      const cx = W * 0.5;

      if (this.phase === "READY") {
        const cw = 670;
        const ch = 156;
        const x = cx - cw * 0.5;
        const y = 122;
        fillRoundRect(ctx, x, y, cw, ch, 16, [18, 22, 36], 0.94);
        strokeRoundRect(ctx, x, y, cw, ch, 16, COL.GOLD, 2);

        drawText(ctx, "息ぴったり！応援トントン相撲 3D", cx, y + 14, 27, COL.GOLD, {
          bold: true,
          align: "center",
        });
        drawText(
          ctx,
          "リズムに合わせて叩き、同じ瞬間に「ヨイショ！」（[W]/[O] または実マイク）で強化！",
          cx,
          y + 52,
          14,
          COL.TEXT_MAIN,
          { align: "center" }
        );

        // クリックで即スタートできるボタン群
        this._drawButton(cx - 295, y + 92, 186, 42, "▶ 取り組み開始 [SPACE]", () => this.startMatch(), {
          bg: [98, 42, 30],
          border: COL.GOLD,
          fontSize: 14,
        });
        this._drawButton(cx - 95, y + 92, 190, 42, `🎙 ${this.micStatusShort()}`, () => this.cycleMicTarget(), {
          bg: this.mic.active ? [28, 72, 60] : [32, 42, 66],
          border: this.mic.active ? COL.GREEN : COL.CYAN,
          fontSize: 13,
        });
        this._drawButton(cx + 109, y + 92, 186, 42, "個人差校正 (5秒) [C]", () => this.startPersonalCalibration(), {
          bg: [34, 48, 72],
          border: COL.PANEL_BORDER,
          fontSize: 13,
        });
      } else if (this.phase === "CALIBRATING") {
        const rem = Math.max(0, CFG.CALIBRATION_DURATION_SEC - this.calibElapsed);
        const cw = 640;
        const ch = 148;
        const x = cx - cw * 0.5;
        const y = 126;
        fillRoundRect(ctx, x, y, cw, ch, 16, [18, 28, 42], 0.94);
        strokeRoundRect(ctx, x, y, cw, ch, 16, COL.CYAN, 2);

        drawText(ctx, `個人差キャリブレーション中... 残り ${rem.toFixed(1)}秒`, cx, y + 18, 25, COL.CYAN, {
          bold: true,
          align: "center",
        });
        drawText(ctx, "両チームとも普段の強さで叩いて、「ヨイショ！」と叫んでください", cx, y + 60, 15, COL.TEXT_MAIN, {
          align: "center",
        });
        this._drawButton(cx - 110, y + 96, 220, 36, "今すぐ確定して完了 [SPACE]", () => this.finishPersonalCalibration(), {
          bg: [28, 66, 62],
          border: COL.CYAN,
          fontSize: 13,
        });
      } else if (this.phase === "COUNTDOWN") {
        const remBeats = Math.ceil(-this.songTime / CFG.BEAT_SEC);
        const txt = remBeats >= 1 ? String(remBeats) : "はっけよい!";
        drawText(ctx, txt, cx, 150, 78, COL.GOLD, { bold: true, align: "center", shadow: true });
      } else if (this.phase === "FINISHED") {
        const cw = 820;
        const ch = 318;
        const x = cx - cw * 0.5;
        const y = 118;
        fillRoundRect(ctx, x, y, cw, ch, 18, [16, 20, 34], 0.93);
        const wcol = this.winner === 1 || this.winner === 2 ? TEAMS[this.winner].primary : COL.GOLD;
        strokeRoundRect(ctx, x, y, cw, ch, 18, wcol, 3);

        const head =
          this.winner === 1 || this.winner === 2 ? `勝者：${TEAMS[this.winner].name}!!` : "勝負あり：引き分け！";
        drawText(ctx, head, cx, y + 16, 34, COL.GOLD, { bold: true, align: "center" });
        drawText(ctx, this.winReason, cx, y + 60, 16, COL.TEXT_MAIN, { align: "center" });

        [1, 2].forEach((tid, idx) => {
          const t = this.teams[tid];
          const st = TEAMS[tid];
          const [titleName, titleDesc] = t.computeTitle(this.winner === tid);
          const sx = x + 22 + idx * 394;
          const sy = y + 96;
          fillRoundRect(ctx, sx, sy, 382, 154, 12, COL.PANEL);
          strokeRoundRect(ctx, sx, sy, 382, 154, 12, st.primary, 2);

          drawText(ctx, st.name, sx + 14, sy + 12, 16, st.light, { bold: true });
          drawText(ctx, `称号「${titleName}」`, sx + 14, sy + 42, 22, COL.GOLD, { bold: true });
          drawText(ctx, titleDesc, sx + 14, sy + 78, 13, COL.TEXT_MAIN);
          drawText(
            ctx,
            `シンクロ率: ${t.overallSyncPct}%  |  最大連: ${t.maxSyncStreak}  |  ため: ${t.chargedHits}  |  必殺: ${t.burstSuccesses}`,
            sx + 14,
            sy + 118,
            12.5,
            COL.TEXT_MUTED
          );
        });

        this._drawButton(cx - 246, y + 266, 166, 36, "もう一番！ [SPACE]", () => this.startMatch(), {
          bg: [98, 42, 30],
          border: COL.GOLD,
          fontSize: 13,
        });
        this._drawButton(cx - 66, y + 266, 146, 36, "待機画面 [R]", () => this.resetToReady(), {
          bg: [36, 46, 70],
          border: COL.PANEL_BORDER,
          fontSize: 13,
        });
        this._drawButton(cx + 94, y + 266, 152, 36, "ホームへ [ESC]", () => this.switchScreen("HOME"), {
          bg: [30, 36, 54],
          border: COL.PANEL_BORDER,
          fontSize: 13,
        });
      }
    }

    // =========================================================
    // 9. トースト通知 & メインループ
    // =========================================================
    _drawToast() {
      if (this.toastTimer <= 0 || !this.toastText) return;
      const ctx = this.ctx;
      const tw = measureTextW(ctx, this.toastText, 14, true);
      const bw = Math.max(260, tw + 36);
      const bh = 38;
      const bx = (W - bw) * 0.5;
      const by = H - 58;
      const alpha = Math.min(1, this.toastTimer * 2.5);
      fillRoundRect(ctx, bx, by, bw, bh, 10, [16, 22, 36], 0.94 * alpha);
      strokeRoundRect(ctx, bx, by, bw, bh, 10, COL.GOLD, 1.8, alpha);
      drawText(ctx, this.toastText, W * 0.5, by + bh * 0.5, 14, COL.GOLD, {
        bold: true,
        align: "center",
        baseline: "middle",
        alpha,
      });
    }

    draw() {
      this.clickables = [];
      if (this.screenMode === "HOME") {
        this._drawHomeScreen();
      } else if (this.screenMode === "MONITOR") {
        this._drawMonitorScreen();
      } else {
        this._drawGameScreen();
      }
      this._drawToast();
    }

    _loop(ts) {
      const dt = (ts - this._lastFrameMs) / 1000;
      this._lastFrameMs = ts;
      this.update(dt);
      this.draw();
      requestAnimationFrame((nextTs) => this._loop(nextTs));
    }
  }

  window.addEventListener("DOMContentLoaded", () => {
    const canvas = document.getElementById("gameCanvas");
    if (canvas) {
      global.__tontonsumoApp = new TontonSumoWebApp(canvas);
    }
  });
})(window);
