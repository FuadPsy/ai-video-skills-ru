// Серый превиз камеры для Remotion. Кадр зависит только от номера кадра, поэтому одинаков на всех машинах Lambda.
// Положить в src/, рядом scene.json. Root.tsx: <Composition id="Previz" component={Previz} {...previzMeta(scene)} defaultProps={{scene}} />
import React, {useLayoutEffect, useRef} from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig} from 'remotion';
import * as THREE from 'three';

type V3 = number[];
type Key = {t: number; pos: V3; turn?: number};
type Item = {id: string; kind?: 'box' | 'ball' | 'person'; size?: V3; height?: number; pos: V3; turn?: number; tone?: number; keys?: Key[]};
type Shot = {t0: number; t1: number; lens: number; focus: string; move: string; path?: 'line' | 'arc'; from: {pos: V3; look: V3}; to: {pos: V3; look: V3}};
export type Scene = {fps: number; w: number; h: number; sky?: number; floor?: number; items: Item[]; shots: Shot[]};

export const previzMeta = (s: Scene) => ({
  fps: s.fps, width: s.w, height: s.h,
  durationInFrames: Math.round(s.shots[s.shots.length - 1].t1 * s.fps),
});

const smooth = (p: number) => p * p * (3 - 2 * p);
const mix = (a: V3, b: V3, p: number) => a.map((v, i) => v + (b[i] - v) * p);

export const cameraAt = (s: Scene, t: number) => {
  const shot = s.shots.find((x) => t < x.t1) ?? s.shots[s.shots.length - 1];
  const p = smooth(Math.min(1, Math.max(0, (t - shot.t0) / (shot.t1 - shot.t0))));
  const look = mix(shot.from.look, shot.to.look, p);
  let pos = mix(shot.from.pos, shot.to.pos, p);
  if (shot.path === 'arc') {
    const polar = (k: {pos: V3; look: V3}) => {
      const x = k.pos[0] - k.look[0], z = k.pos[2] - k.look[2];
      return [Math.atan2(z, x), Math.hypot(x, z)];
    };
    const [a0, r0] = polar(shot.from), [a1, r1] = polar(shot.to);
    let d = a1 - a0;
    while (d > Math.PI) d -= 2 * Math.PI;
    while (d < -Math.PI) d += 2 * Math.PI;
    const a = a0 + d * p, r = r0 + (r1 - r0) * p;
    pos = [look[0] + r * Math.cos(a), pos[1], look[2] + r * Math.sin(a)];
  }
  return {pos, look, lens: shot.lens};
};

const place = (it: Item, t: number) => {
  const k = it.keys;
  if (!k || !k.length) return {pos: it.pos, turn: it.turn ?? 0};
  if (t <= k[0].t) return {pos: k[0].pos, turn: k[0].turn ?? it.turn ?? 0};
  for (let i = 1; i < k.length; i++) {
    if (t <= k[i].t) {
      const p = smooth((t - k[i - 1].t) / (k[i].t - k[i - 1].t));
      const a = k[i - 1].turn ?? it.turn ?? 0, b = k[i].turn ?? it.turn ?? 0;
      return {pos: mix(k[i - 1].pos, k[i].pos, p), turn: a + (b - a) * p};
    }
  }
  const last = k[k.length - 1];
  return {pos: last.pos, turn: last.turn ?? it.turn ?? 0};
};

const grey = (v: number) => new THREE.Color().setRGB(v, v, v, THREE.SRGBColorSpace);

const build = (s: Scene) => {
  const world = new THREE.Scene();
  world.background = grey(s.sky ?? 0.82);
  world.add(new THREE.HemisphereLight(0xffffff, 0x999999, 2.4));
  const sun = new THREE.DirectionalLight(0xffffff, 0.9); // различает грани, не задаёт свет ролика
  sun.position.set(3, 6, 5);
  world.add(sun);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(200, 200), new THREE.MeshLambertMaterial({color: grey(s.floor ?? 0.6)}));
  floor.rotation.x = -Math.PI / 2;
  world.add(floor);
  const groups = s.items.map((it) => {
    const g = new THREE.Group();
    const mat = new THREE.MeshLambertMaterial({color: grey(it.tone ?? 0.45)});
    if (it.kind === 'person') {
      const h = it.height ?? 1.7;
      const body = new THREE.Mesh(new THREE.CapsuleGeometry(h * 0.13, h * 0.58, 6, 16), mat);
      body.position.y = h * 0.42;
      const head = new THREE.Mesh(new THREE.SphereGeometry(h * 0.075, 20, 16), mat);
      head.position.y = h * 0.925;
      const nose = new THREE.Mesh(new THREE.BoxGeometry(h * 0.025, h * 0.025, h * 0.05), mat); // куда смотрит
      nose.position.set(0, h * 0.92, h * 0.085);
      g.add(body, head, nose);
    } else if (it.kind === 'ball') {
      const r = (it.size ?? [1])[0] / 2;
      const m = new THREE.Mesh(new THREE.SphereGeometry(r, 24, 18), mat);
      m.position.y = r;
      g.add(m);
    } else {
      const [x, y, z] = it.size ?? [1, 1, 1];
      const m = new THREE.Mesh(new THREE.BoxGeometry(x, y, z), mat);
      m.position.y = y / 2; // pos это точка на полу под предметом
      g.add(m);
    }
    world.add(g);
    return g;
  });
  return {world, groups};
};

export const Previz: React.FC<{scene: Scene}> = ({scene}) => {
  const frame = useCurrentFrame();
  const {fps, width, height} = useVideoConfig();
  const canvas = useRef<HTMLCanvasElement>(null);
  const kit = useRef<{r: THREE.WebGLRenderer; cam: THREE.PerspectiveCamera; world: THREE.Scene; groups: THREE.Group[]} | null>(null);

  useLayoutEffect(() => {
    const r = new THREE.WebGLRenderer({canvas: canvas.current!, antialias: true, preserveDrawingBuffer: true});
    r.setPixelRatio(1);
    r.setSize(width, height, false);
    kit.current = {r, cam: new THREE.PerspectiveCamera(40, width / height, 0.05, 300), ...build(scene)};
    return () => {
      r.dispose();
      kit.current = null;
    };
  }, [scene, width, height]);

  useLayoutEffect(() => {
    const k = kit.current;
    if (!k) return;
    const t = frame / fps;
    scene.items.forEach((it, i) => {
      const p = place(it, t);
      k.groups[i].position.set(p.pos[0], p.pos[1], p.pos[2]);
      k.groups[i].rotation.y = (p.turn * Math.PI) / 180;
    });
    const c = cameraAt(scene, t);
    // длинная сторона кадра = 36 мм, как у полного кадра; в вертикали камера повёрнута
    const sensorV = height > width ? 36 : (36 * height) / width;
    k.cam.fov = (2 * Math.atan(sensorV / 2 / c.lens) * 180) / Math.PI;
    k.cam.position.set(c.pos[0], c.pos[1], c.pos[2]);
    k.cam.lookAt(c.look[0], c.look[1], c.look[2]);
    k.cam.updateProjectionMatrix();
    k.r.render(k.world, k.cam);
  }, [frame, fps, scene, width, height]);

  return (
    <AbsoluteFill>
      <canvas ref={canvas} width={width} height={height} style={{width: '100%', height: '100%'}} />
    </AbsoluteFill>
  );
};
