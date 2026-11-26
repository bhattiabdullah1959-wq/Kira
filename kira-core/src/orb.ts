/**
 * The KIRA orb: a particle sphere inside two tilted rings, with a waveform that
 * only exists while speaking.
 *
 * Deliberately no post-processing pass. Bloom would look marginally better and
 * cost a full-screen render on a tablet that has to stay at 60 fps; the glow is
 * additive materials plus the CSS shadow on the panel instead.
 *
 * States come from the Assist pipeline (see /api/events on the bridge):
 *   idle       slow pulse, slow ring rotation
 *   wake       rings expand outward once
 *   listening  radius reacts to mic level when one is supplied
 *   thinking   fast spin, tighter particles
 *   speaking   waveform amplitude follows the level
 *   alert      red, faster pulse, no waveform
 */

import * as THREE from 'three';
import type { OrbState } from './types';

const STATE_CONFIG: Record<
  OrbState,
  {
    color: number;
    ringSpeed: number;
    pulse: number;
    particle: number;
    waveform: number;
    spread: number;
  }
> = {
  idle: { color: 0x38f6ff, ringSpeed: 0.12, pulse: 0.06, particle: 1.0, waveform: 0, spread: 1.0 },
  wake: { color: 0x7dfbff, ringSpeed: 0.55, pulse: 0.16, particle: 1.25, waveform: 0, spread: 1.18 },
  listening: { color: 0x38f6ff, ringSpeed: 0.25, pulse: 0.1, particle: 1.1, waveform: 0.18, spread: 1.04 },
  thinking: { color: 0x9a7dff, ringSpeed: 1.5, pulse: 0.04, particle: 0.85, waveform: 0, spread: 0.94 },
  speaking: { color: 0x38f6ff, ringSpeed: 0.4, pulse: 0.08, particle: 1.15, waveform: 0.5, spread: 1.06 },
  alert: { color: 0xff4752, ringSpeed: 0.9, pulse: 0.22, particle: 1.3, waveform: 0, spread: 1.1 },
};

export class Orb {
  private renderer: THREE.WebGLRenderer | null = null;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
  private group = new THREE.Group();
  private particles: THREE.Points | null = null;
  private rings: THREE.LineLoop[] = [];
  private waveform: THREE.Line | null = null;
  private waveformBase: Float32Array = new Float32Array(0);
  private material: THREE.PointsMaterial | null = null;
  private ringMaterials: THREE.LineBasicMaterial[] = [];
  private frame = 0;
  private state: OrbState = 'idle';
  private level = 0;
  private suppliedLevel = false;
  private lowPower = false;
  private disposed = false;
  private resizeObserver: ResizeObserver | null = null;
  private boundResize = () => this.resize();
  private lastTime = performance.now();
  private wakeBurst = 0;

  constructor(private host: HTMLElement, private fallback: HTMLElement) {
    this.camera.position.set(0, 0, 4.6);
    this.group.position.set(0, 0, 0);
    this.scene.add(this.group);
    this.build();
  }

  private build(): void {
    try {
      this.renderer = new THREE.WebGLRenderer({
        antialias: !this.lowPower,
        alpha: true,
        powerPreference: 'high-performance',
      });
    } catch (error) {
      console.warn('[kira] WebGL unavailable, using the CSS orb', error);
      this.showFallback();
      return;
    }
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setClearColor(0x000000, 0);
    this.host.appendChild(this.renderer.domElement);

    const count = this.lowPower ? 1400 : 4600;
    const positions = new Float32Array(count * 3);
    for (let i = 0; i < count; i += 1) {
      // Fibonacci sphere: even coverage, no clumping at the poles.
      const y = 1 - (i / (count - 1)) * 2;
      const radius = Math.sqrt(Math.max(0, 1 - y * y));
      const theta = i * 2.399963229728653;
      const shell = 0.92 + Math.random() * 0.11;
      positions[i * 3] = Math.cos(theta) * radius * shell;
      positions[i * 3 + 1] = y * shell;
      positions[i * 3 + 2] = Math.sin(theta) * radius * shell;
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    this.material = new THREE.PointsMaterial({
      color: STATE_CONFIG.idle.color,
      size: 0.021,
      transparent: true,
      opacity: 0.9,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      sizeAttenuation: true,
    });
    this.particles = new THREE.Points(geometry, this.material);
    this.group.add(this.particles);

    // Three rings at different tilts, drawn as thin line art.
    const ringSpec: [number, number, number, number][] = [
      [1.32, 0.35, 0.6, 0.55],
      [1.52, 1.15, -0.35, 0.4],
      [1.75, -0.5, 1.25, 0.28],
    ];
    for (const [radius, tiltX, tiltY, opacity] of ringSpec) {
      const segments = this.lowPower ? 96 : 180;
      const points: THREE.Vector3[] = [];
      for (let i = 0; i < segments; i += 1) {
        const angle = (i / segments) * Math.PI * 2;
        points.push(new THREE.Vector3(Math.cos(angle) * radius, Math.sin(angle) * radius, 0));
      }
      const ringGeometry = new THREE.BufferGeometry().setFromPoints(points);
      const ringMaterial = new THREE.LineBasicMaterial({
        color: STATE_CONFIG.idle.color,
        transparent: true,
        opacity,
      });
      const ring = new THREE.LineLoop(ringGeometry, ringMaterial);
      ring.rotation.x = tiltX;
      ring.rotation.y = tiltY;
      this.group.add(ring);
      this.rings.push(ring);
      this.ringMaterials.push(ringMaterial);
    }

    // Waveform: a flat line of 64 points that the animation displaces.
    const bars = 64;
    const wavePositions = new Float32Array(bars * 3);
    for (let i = 0; i < bars; i += 1) {
      const x = (i / (bars - 1) - 0.5) * 3.1;
      wavePositions[i * 3] = x;
      wavePositions[i * 3 + 1] = 0;
      wavePositions[i * 3 + 2] = 0.35;
    }
    this.waveformBase = wavePositions;
    const waveGeometry = new THREE.BufferGeometry();
    waveGeometry.setAttribute('position', new THREE.BufferAttribute(wavePositions.slice(), 3));
    this.waveform = new THREE.Line(
      waveGeometry,
      new THREE.LineBasicMaterial({ color: STATE_CONFIG.speaking.color, transparent: true, opacity: 0 }),
    );
    this.group.add(this.waveform);

    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(this.host);
    window.addEventListener('resize', this.boundResize);
    document.addEventListener('visibilitychange', this.boundResize);
    this.resize();
    this.loop();
  }

  private showFallback(): void {
    this.fallback.hidden = false;
    this.renderer = null;
  }

  private resize(): void {
    if (this.disposed) return;
    const rect = this.host.getBoundingClientRect();
    const width = Math.max(1, rect.width);
    const height = Math.max(1, rect.height);
    if (this.renderer) {
      this.renderer.setSize(width, height, false);
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, this.lowPower ? 1 : 2));
    }
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    // Fit the outermost ring (1.75, plus room for the breathing spread) inside
    // the *smaller* of the two visible dimensions. On the tall narrow core panel
    // the width is the constraint, which is why a height-based scale overflowed.
    const halfFov = (this.camera.fov * Math.PI) / 360;
    const visibleHeight = 2 * Math.tan(halfFov) * this.camera.position.z;
    const visibleWidth = visibleHeight * this.camera.aspect;
    const outerRing = 1.75 * 1.12;
    const scale = Math.min(
      1.6,
      Math.max(0.2, (0.9 * Math.min(visibleWidth, visibleHeight)) / (2 * outerRing)),
    );
    this.group.scale.setScalar(scale);
  }

  setLowPower(lowPower: boolean): void {
    this.lowPower = lowPower;
    if (this.renderer) this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, lowPower ? 1 : 2));
    this.resize();
  }

  setState(state: OrbState): void {
    if (state === this.state) return;
    this.state = state;
    if (state === 'wake') this.wakeBurst = 1;
    const config = STATE_CONFIG[state];
    this.material?.color.setHex(config.color);
    this.ringMaterials.forEach((material) => material.color.setHex(config.color));
    if (this.waveform) {
      (this.waveform.material as THREE.LineBasicMaterial).color.setHex(config.color);
    }
  }

  /** 0..1. Fed by the bridge when a satellite reports a mic level. */
  setLevel(level: number): void {
    if (Number.isFinite(level)) {
      this.suppliedLevel = true;
      this.level = Math.max(0, Math.min(1, level));
    }
  }

  private loop = (): void => {
    if (this.disposed) return;
    this.frame = requestAnimationFrame(this.loop);
    if (!this.renderer) return;

    const now = performance.now();
    const delta = Math.min(0.05, (now - this.lastTime) / 1000);
    this.lastTime = now;
    const config = STATE_CONFIG[this.state];
    const t = now / 1000;

    // Rings rotate on their own axes; speed is the state's mood.
    this.rings.forEach((ring, index) => {
      ring.rotation.z += delta * config.ringSpeed * (index % 2 === 0 ? 1 : -1.35);
      ring.rotation.y += delta * config.ringSpeed * 0.22;
    });

    // Particle sphere: slow roll plus a breathing scale.
    const breathe = 1 + Math.sin(t * (Math.PI * 2) / 4.2) * config.pulse;
    const spread = config.spread + (this.wakeBurst > 0 ? this.wakeBurst * 0.22 : 0);
    this.group.rotation.y += delta * config.ringSpeed * 0.35;
    if (this.particles) {
      this.particles.scale.setScalar(breathe * spread);
      const material = this.particles.material as THREE.PointsMaterial;
      material.size = 0.021 * config.particle;
    }
    this.wakeBurst = Math.max(0, this.wakeBurst - delta * 0.9);

    // Waveform only while speaking (or quietly while listening).
    if (this.waveform) {
      const material = this.waveform.material as THREE.LineBasicMaterial;
      const target = this.state === 'speaking' ? 0.85 : this.state === 'listening' ? 0.35 : 0;
      material.opacity += (target - material.opacity) * Math.min(1, delta * 6);
      const amplitude = this.suppliedLevel ? this.level : 0.35 + Math.sin(t * 2.2) * 0.12;
      const attribute = this.waveform.geometry.getAttribute('position') as THREE.BufferAttribute;
      const array = attribute.array as Float32Array;
      const bars = array.length / 3;
      for (let i = 0; i < bars; i += 1) {
        const x = this.waveformBase[i * 3];
        const envelope = Math.cos((i / (bars - 1) - 0.5) * Math.PI);
        const wobble =
          Math.sin(i * 0.55 + t * 9) * 0.5 + Math.sin(i * 0.21 - t * 5.5) * 0.5;
        array[i * 3] = x;
        array[i * 3 + 1] = wobble * envelope * amplitude * config.waveform * 1.6;
        array[i * 3 + 2] = 0.35;
      }
      attribute.needsUpdate = true;
    }

    if (document.hidden) return;
    this.renderer.render(this.scene, this.camera);
  };

  dispose(): void {
    this.disposed = true;
    cancelAnimationFrame(this.frame);
    this.resizeObserver?.disconnect();
    window.removeEventListener('resize', this.boundResize);
    document.removeEventListener('visibilitychange', this.boundResize);
    this.particles?.geometry.dispose();
    this.rings.forEach((ring) => ring.geometry.dispose());
    this.waveform?.geometry.dispose();
    this.material?.dispose();
    this.ringMaterials.forEach((material) => material.dispose());
    this.renderer?.dispose();
    this.renderer?.domElement.remove();
  }
}
