/**
 * TraceabilityBackdrop — ES6 OOP canvas backdrop animation controller.
 * Replaces legacy global script traceability_bg.js (zero window.* globals).
 */
function quadPoint(p0, cp, p1, t) {
  const mt = 1 - t;
  return {
    x: mt * mt * p0.x + 2 * mt * t * cp.x + t * t * p1.x,
    y: mt * mt * p0.y + 2 * mt * t * cp.y + t * t * p1.y,
  };
}

export class TraceabilityBackdrop {
  constructor(canvasId = 'masar-traceability-canvas', options = {}) {
    this.canvasId = canvasId;
    this.options = {
      density: options.density || 1.0,
      showFlowStreams: options.showFlowStreams !== false,
    };
    this.canvas = null;
    this.ctx = null;
    this.reducedMotion = Boolean(
      window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches
    );
    this.width = 0;
    this.height = 0;
    this.dpr = 1;
    this.rafId = null;
    this.running = false;
    this.lastTs = 0;
    this.elapsed = 0;
    this.waveTimer = 0;
    this.waves = [];
    this._onResize = () => this.resize();
    this._onTick = (ts) => this._tick(ts);

    const dotCount = Math.round(210 * this.options.density);
    const dotPalette = [
      '255, 255, 255',
      '191, 219, 254',
      '147, 197, 253',
      '165, 180, 252',
      '153, 246, 228',
    ];
    this.dots = Array.from({ length: dotCount }, (_, i) => {
      const layer = i % 3;
      const isWhite = i % 2 === 0;
      return {
        x: Math.random(),
        y: Math.random(),
        vx: -(layer === 0 ? 0.008 + Math.random() * 0.007
          : layer === 1 ? 0.015 + Math.random() * 0.011
          : 0.023 + Math.random() * 0.015),
        vy: layer === 0 ? 0.006 + Math.random() * 0.005
          : layer === 1 ? 0.011 + Math.random() * 0.008
          : 0.016 + Math.random() * 0.010,
        swayAmp: 0.005 + Math.random() * 0.009,
        swayFreq: 0.55 + Math.random() * 0.75,
        phase: Math.random() * Math.PI * 2,
        r: layer === 0 ? 1.1 + Math.random() * 0.55
          : layer === 1 ? 1.8 + Math.random() * 0.85
          : 2.6 + Math.random() * 1.2,
        alpha: isWhite
          ? (layer === 0 ? 0.45 + Math.random() * 0.25 : layer === 1 ? 0.55 + Math.random() * 0.25 : 0.65 + Math.random() * 0.22)
          : (layer === 0 ? 0.20 + Math.random() * 0.14 : layer === 1 ? 0.26 + Math.random() * 0.16 : 0.32 + Math.random() * 0.18),
        rgb: isWhite ? dotPalette[0] : dotPalette[1 + (i % (dotPalette.length - 1))],
        isWhite,
        softHalo: layer === 2,
      };
    });

    this.streams = [
      { from: { x: 0.78, y: 0.74 }, cp: { x: 0.48, y: 0.56 }, to: { x: 0.21, y: 0.69 }, color: '147, 197, 253' },
      { from: { x: 0.70, y: 0.78 }, cp: { x: 0.46, y: 0.68 }, to: { x: 0.22, y: 0.74 }, color: '153, 246, 228' },
      { from: { x: 0.88, y: 0.71 }, cp: { x: 0.54, y: 0.48 }, to: { x: 0.20, y: 0.64 }, color: '165, 180, 252' },
    ];
    this.streamPackets = this.streams.map((_, idx) => ({
      streamIdx: idx,
      t: (idx * 0.33) % 1,
      speed: 0.11 + idx * 0.015,
      size: 2.6,
    }));
  }

  resize() {
    if (!this.canvas || !this.ctx) return;
    const rect = this.canvas.parentElement
      ? this.canvas.parentElement.getBoundingClientRect()
      : { width: window.innerWidth, height: window.innerHeight };
    this.width = Math.max(320, rect.width || window.innerWidth);
    this.height = Math.max(280, rect.height || window.innerHeight);
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.canvas.width = Math.round(this.width * this.dpr);
    this.canvas.height = Math.round(this.height * this.dpr);
    this.canvas.style.width = `${this.width}px`;
    this.canvas.style.height = `${this.height}px`;
    this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
  }

  _spawnWave() {
    const cx = this.width * 0.5;
    const cy = this.height * 0.5;
    const cornerDist = Math.hypot(cx, cy) * 1.06;
    this.waves.push({
      radius: 24,
      maxRadius: cornerDist,
      speed: cornerDist / 9.8,
      baseAlpha: 0.14,
    });
    if (this.waves.length > 3) this.waves.shift();
  }

  _drawFrame(dt) {
    const ctx = this.ctx;
    const width = this.width;
    const height = this.height;
    this.elapsed += dt;
    const t = this.elapsed;

    this.waveTimer += dt;
    if (this.waveTimer >= 5.8) {
      this.waveTimer = 0;
      this._spawnWave();
    }

    ctx.clearRect(0, 0, width, height);

    const veil = ctx.createLinearGradient(0, 0, width, height);
    veil.addColorStop(0, 'rgba(11, 19, 43, 0.30)');
    veil.addColorStop(0.5, 'rgba(23, 37, 84, 0.22)');
    veil.addColorStop(1, 'rgba(12, 24, 62, 0.32)');
    ctx.fillStyle = veil;
    ctx.fillRect(0, 0, width, height);

    const cx = width * 0.5;
    const cy = height * 0.5;

    for (let i = this.waves.length - 1; i >= 0; i--) {
      const w = this.waves[i];
      w.radius += w.speed * dt;
      const progress = w.radius / w.maxRadius;
      if (progress >= 1) {
        this.waves.splice(i, 1);
        continue;
      }
      const easeIn = Math.min(1, progress * 6);
      const fadeOut = Math.pow(1 - progress, 1.35);
      const alpha = w.baseAlpha * easeIn * fadeOut;

      ctx.save();
      ctx.strokeStyle = `rgba(2, 132, 199, ${(alpha * 0.35).toFixed(3)})`;
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.arc(cx, cy, w.radius, 0, Math.PI * 2);
      ctx.stroke();

      ctx.strokeStyle = `rgba(255, 255, 255, ${(alpha * 1.35).toFixed(3)})`;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.arc(cx, cy, w.radius, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    if (this.options.showFlowStreams) {
      for (const st of this.streams) {
        const p0 = { x: st.from.x * width, y: st.from.y * height };
        const cp = { x: st.cp.x * width, y: st.cp.y * height };
        const p1 = { x: st.to.x * width, y: st.to.y * height };
        ctx.save();
        ctx.beginPath();
        ctx.moveTo(p0.x, p0.y);
        ctx.quadraticCurveTo(cp.x, cp.y, p1.x, p1.y);
        ctx.setLineDash([4, 10]);
        ctx.lineDashOffset = -t * 18;
        ctx.strokeStyle = `rgba(${st.color}, 0.22)`;
        ctx.lineWidth = 1.3;
        ctx.stroke();
        ctx.restore();
      }

      for (const pk of this.streamPackets) {
        pk.t += pk.speed * dt;
        if (pk.t >= 1) pk.t -= 1;
        const st = this.streams[pk.streamIdx];
        const p0 = { x: st.from.x * width, y: st.from.y * height };
        const cp = { x: st.cp.x * width, y: st.cp.y * height };
        const p1 = { x: st.to.x * width, y: st.to.y * height };

        const trailSteps = 8;
        for (let s = trailSteps; s >= 1; s--) {
          const tt = Math.max(0, pk.t - s * 0.015);
          const pt = quadPoint(p0, cp, p1, tt);
          const frac = 1 - s / (trailSteps + 1);
          ctx.fillStyle = `rgba(${st.color}, ${(frac * 0.26).toFixed(3)})`;
          ctx.beginPath();
          ctx.arc(pt.x, pt.y, pk.size * (0.4 + frac * 0.55), 0, Math.PI * 2);
          ctx.fill();
        }

        const head = quadPoint(p0, cp, p1, pk.t);
        const halo = ctx.createRadialGradient(head.x, head.y, 0, head.x, head.y, pk.size * 5);
        halo.addColorStop(0, `rgba(${st.color}, 0.45)`);
        halo.addColorStop(0.5, `rgba(${st.color}, 0.14)`);
        halo.addColorStop(1, `rgba(${st.color}, 0)`);
        ctx.fillStyle = halo;
        ctx.beginPath();
        ctx.arc(head.x, head.y, pk.size * 5, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle = '#ffffff';
        ctx.beginPath();
        ctx.arc(head.x, head.y, pk.size * 0.85, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    for (const d of this.dots) {
      d.x += d.vx * dt;
      d.y += (d.vy + Math.sin(t * d.swayFreq + d.phase) * d.swayAmp) * dt;
      if (d.x < -0.03) {
        d.x = 1.03;
        d.y = Math.random();
      } else if (d.x > 1.03) {
        d.x = -0.03;
      }
      if (d.y > 1.03) {
        d.y = -0.03;
        d.x = Math.random();
      } else if (d.y < -0.03) {
        d.y = 1.03;
      }

      const px = d.x * width;
      const py = d.y * height;
      const twinkle = 0.78 + 0.22 * Math.sin(t * 1.7 + d.phase);
      const a = d.alpha * twinkle;

      if (d.softHalo) {
        const sg = ctx.createRadialGradient(px, py, 0, px, py, d.r * 3.0);
        sg.addColorStop(0, `rgba(255, 255, 255, ${(a * 0.90).toFixed(3)})`);
        sg.addColorStop(0.55, `rgba(${d.rgb}, ${(a * 0.42).toFixed(3)})`);
        sg.addColorStop(1, `rgba(${d.rgb}, 0)`);
        ctx.fillStyle = sg;
        ctx.beginPath();
        ctx.arc(px, py, d.r * 3.0, 0, Math.PI * 2);
        ctx.fill();
      }

      ctx.fillStyle = `rgba(${d.rgb}, ${a.toFixed(3)})`;
      ctx.beginPath();
      ctx.arc(px, py, d.r, 0, Math.PI * 2);
      ctx.fill();

      if (!d.isWhite && d.r >= 1.7) {
        ctx.fillStyle = `rgba(255, 255, 255, ${(a * 0.75).toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(px, py, d.r * 0.45, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }

  _tick(ts) {
    if (!this.running) return;
    if (!this.lastTs) this.lastTs = ts;
    const dt = Math.min(0.05, Math.max(0.001, (ts - this.lastTs) / 1000));
    this.lastTs = ts;
    this._drawFrame(dt);
    this.rafId = window.requestAnimationFrame(this._onTick);
  }

  start() {
    if (this.running) return;
    this.canvas = document.getElementById(this.canvasId);
    if (!this.canvas) return;
    this.ctx = this.canvas.getContext('2d');
    if (!this.ctx) return;
    this.resize();
    window.addEventListener('resize', this._onResize);
    this._spawnWave();
    if (this.reducedMotion) {
      this._drawFrame(0.016);
      return;
    }
    this.running = true;
    this.lastTs = 0;
    this.rafId = window.requestAnimationFrame(this._onTick);
  }

  stop() {
    this.running = false;
    if (this.rafId) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    window.removeEventListener('resize', this._onResize);
  }
}
