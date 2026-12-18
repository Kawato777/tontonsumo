"use strict";

/**
 * 外部WAV不要の和太鼓・拍子木・SEシンセサイザー (Web Audio API)
 * および ブラウザ実マイク入力アナライザー (getUserMedia + AnalyserNode)
 */
(function (global) {
  const BEAT_KEYS = new Set(["beat_strong", "beat_weak", "burst_cue"]);
  const TAU = Math.PI * 2;

  class SoundBank {
    constructor() {
      this.ctx = null;
      this.muted = false;
      this.beatVolume = 1.0;
      this.seVolume = 0.85;
      this.buffers = {};
      this._initialized = false;
    }

    ensureContext() {
      if (!this.ctx) {
        const AC = global.AudioContext || global.webkitAudioContext;
        if (!AC) return false;
        this.ctx = new AC();
      }
      if (this.ctx.state === "suspended") {
        this.ctx.resume().catch(() => {});
      }
      if (!this._initialized) {
        this._buildAll();
        this._initialized = true;
      }
      return true;
    }

    setVolumes(beatPct, sePct) {
      this.beatVolume = Math.max(0, Math.min(1, beatPct / 100));
      this.seVolume = Math.max(0, Math.min(1, sePct / 100));
    }

    _makeBuffer(samples, sampleRate) {
      const buf = this.ctx.createBuffer(1, samples.length, sampleRate);
      const ch = buf.getChannelData(0);
      for (let i = 0; i < samples.length; i++) {
        ch[i] = Math.max(-1, Math.min(1, samples[i]));
      }
      return buf;
    }

    _buildAll() {
      const sr = this.ctx.sampleRate || 44100;

      const woodblock = (freq, dur, vol) => {
        const n = Math.floor(sr * dur);
        const out = new Float32Array(n);
        for (let i = 0; i < n; i++) {
          const t = i / sr;
          const env = Math.exp(-t * 24.0);
          const wave = (Math.sin(TAU * freq * t) + 0.45 * Math.sin(TAU * freq * 2.13 * t)) / 1.45;
          out[i] = wave * env * vol;
        }
        return this._makeBuffer(out, sr);
      };

      const taiko = (fStart, fEnd, dur, vol) => {
        const n = Math.floor(sr * dur);
        const out = new Float32Array(n);
        let phase = 0;
        for (let i = 0; i < n; i++) {
          const t = i / sr;
          const frac = Math.min(1, t / dur);
          const freq = fStart + (fEnd - fStart) * Math.sqrt(frac);
          phase += (TAU * freq) / sr;
          const env = Math.exp(-t * (dur < 0.25 ? 10.5 : 5.5));
          const punch = Math.sin(TAU * 320.0 * t) * Math.exp(-t * 65.0) * 0.35;
          out[i] = (Math.sin(phase) + punch) * env * vol;
        }
        return this._makeBuffer(out, sr);
      };

      const chime = (freqs, dur, vol) => {
        const n = Math.floor(sr * dur);
        const out = new Float32Array(n);
        for (let i = 0; i < n; i++) {
          const t = i / sr;
          const env = Math.exp(-t * 9.0);
          let val = 0;
          for (let idx = 0; idx < freqs.length; idx++) {
            const start = idx * 0.045;
            if (t >= start) {
              const shift = t - start;
              val += Math.sin(TAU * freqs[idx] * shift) * Math.exp(-shift * 11.0);
            }
          }
          out[i] = (val / Math.max(1, freqs.length)) * env * vol;
        }
        return this._makeBuffer(out, sr);
      };

      this.buffers = {
        beat_strong: woodblock(1040.0, 0.11, 0.92),
        beat_weak: woodblock(780.0, 0.09, 0.68),
        tap: taiko(160.0, 68.0, 0.16, 0.48),
        tap_strong: taiko(185.0, 58.0, 0.22, 0.62),
        sync: chime([587.3, 880.0, 1174.7], 0.28, 0.45),
        charge: chime([440.0, 659.3], 0.2, 0.28),
        burst_cue: woodblock(1320.0, 0.13, 0.96),
        burst_hit: taiko(220.0, 46.0, 0.45, 0.85),
        burst_fail: taiko(110.0, 48.0, 0.25, 0.35),
        guard: chime([392.0, 523.3, 784.0], 0.3, 0.5),
        win: chime([523.3, 659.3, 784.0, 1046.5], 0.65, 0.55),
      };
    }

    play(name) {
      if (this.muted) return;
      if (!this.ensureContext()) return;
      const buf = this.buffers[name];
      if (!buf) return;
      try {
        const src = this.ctx.createBufferSource();
        src.buffer = buf;
        const gain = this.ctx.createGain();
        gain.gain.value = BEAT_KEYS.has(name) ? this.beatVolume : this.seVolume;
        src.connect(gain);
        gain.connect(this.ctx.destination);
        src.start();
      } catch (_e) {
        // Ignore audio scheduling failures
      }
    }
  }

  /**
   * ブラウザの実マイク入力を Arduino MEMSマイク相当の 0..1000 / micP2P へ変換するクラス
   */
  class BrowserMicInput {
    constructor() {
      this.active = false;
      this.connecting = false;
      this.error = "";
      // 'off' | 'team1' | 'team2' | 'both'
      this.target = "off";
      this.stream = null;
      this.ctx = null;
      this.analyser = null;
      this.timeBuf = null;
      this.rawP2p = 0; // Arduino 12-bit 相当の 0..3800 スケール
      this.normalized = 0; // 0..1000
      this.gainBoost = 1.0;
    }

    async enable(target = "team1") {
      if (this.active) {
        this.target = target;
        return true;
      }
      if (this.connecting) return false;
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        this.error = "このブラウザはマイク入力に非対応です";
        return false;
      }
      this.connecting = true;
      this.error = "";
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: false,
            autoGainControl: false,
          },
          video: false,
        });
        const AC = global.AudioContext || global.webkitAudioContext;
        const ctx = new AC();
        const source = ctx.createMediaStreamSource(stream);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 1024;
        analyser.smoothingTimeConstant = 0.25;
        source.connect(analyser);

        this.stream = stream;
        this.ctx = ctx;
        this.analyser = analyser;
        this.timeBuf = new Float32Array(analyser.fftSize);
        this.active = true;
        this.target = target;
        this.connecting = false;
        return true;
      } catch (err) {
        this.connecting = false;
        this.active = false;
        this.target = "off";
        this.error = err && err.name === "NotAllowedError"
          ? "マイク権限が拒否されました"
          : "マイクを開始できませんでした";
        return false;
      }
    }

    disable() {
      this.active = false;
      this.target = "off";
      this.rawP2p = 0;
      this.normalized = 0;
      if (this.stream) {
        for (const track of this.stream.getTracks()) {
          track.stop();
        }
        this.stream = null;
      }
      if (this.ctx) {
        this.ctx.close().catch(() => {});
        this.ctx = null;
      }
      this.analyser = null;
      this.timeBuf = null;
    }

    sample(noiseFloorRaw = 60, maxRawP2p = 1600) {
      if (!this.active || !this.analyser || !this.timeBuf) {
        this.rawP2p = 0;
        this.normalized = 0;
        return { rawP2p: 0, level: 0 };
      }
      this.analyser.getFloatTimeDomainData(this.timeBuf);
      let minV = 1.0;
      let maxV = -1.0;
      let sumSq = 0.0;
      for (let i = 0; i < this.timeBuf.length; i++) {
        const v = this.timeBuf[i];
        if (v < minV) minV = v;
        if (v > maxV) maxV = v;
        sumSq += v * v;
      }
      const p2p = maxV - minV; // 0..2
      const rms = Math.sqrt(sumSq / this.timeBuf.length);
      // 掛け声に反応しやすいよう Peak-to-Peak と RMS を合成して 12-bit 相当へスケール
      const combined = (p2p * 0.65 + rms * 2.4) * 1450 * this.gainBoost;
      this.rawP2p = Math.max(0, Math.min(4095, Math.round(combined)));
      const effective = Math.max(0, this.rawP2p - noiseFloorRaw);
      const span = Math.max(200, maxRawP2p - noiseFloorRaw);
      this.normalized = Math.max(0, Math.min(1000, (effective / span) * 1000));
      return { rawP2p: this.rawP2p, level: this.normalized };
    }
  }

  global.SoundBank = SoundBank;
  global.BrowserMicInput = BrowserMicInput;
})(window);
