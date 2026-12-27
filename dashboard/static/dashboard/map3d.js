import * as THREE from "three";
import { OrbitControls } from "orbit";

const data = JSON.parse(document.getElementById("timeline").textContent);
const holder = document.getElementById("map3d"), tip = document.getElementById("map-tip");
const slider = document.getElementById("month"), play = document.getElementById("play"), readout = document.getElementById("readout");
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
const BASE = 0.35, PEAK = 11;
const top = Math.max(...Object.values(data.units).flat());
const low = new THREE.Color("#b9d0c8"), high = new THREE.Color("#00594f"), blank = new THREE.Color("#cbd8d3");
let month = data.months.length - 1, position = month, timer = null, dirty = true, hovered = null;

function label() {
  const i = Math.round(position);
  readout.children[0].textContent = data.months[i];
  readout.children[1].textContent = `${data.totals[i].toLocaleString("en-US")} units`;
  slider.value = i; slider.setAttribute("aria-valuetext", `${data.months[i]}, ${data.totals[i]} units`);
}

let renderer;
try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); } catch { holder.firstElementChild.hidden = false; }
label();

if (renderer) {
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.domElement.setAttribute("role", "img");
  renderer.domElement.setAttribute("aria-label", "3D map of Brazil. Taller states ordered more units.");
  holder.append(renderer.domElement);

  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(30, 1, 1, 400);
  scene.add(new THREE.HemisphereLight("#ffffff", "#9fb5ad", 1.9));
  const sun = new THREE.DirectionalLight("#fff4e2", 2.6);
  sun.position.set(-26, 42, 14); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -0.0006; sun.shadow.normalBias = 0.05; sun.shadow.radius = 5;
  Object.assign(sun.shadow.camera, { left: -30, right: 30, top: 30, bottom: -30, near: 1, far: 110 });
  scene.add(sun);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(400, 400), new THREE.ShadowMaterial({ opacity: 0.16 }));
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);

  const meshes = data.states.map((s) => {
    const shapes = s.rings.map((r) => new THREE.Shape(r.map(([x, y]) => new THREE.Vector2(x, y))));
    const geometry = new THREE.ExtrudeGeometry(shapes, { depth: 1, bevelEnabled: false }).rotateX(-Math.PI / 2);
    const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ roughness: 0.85, color: blank }));
    mesh.castShadow = mesh.receiveShadow = true; mesh.userData = s; scene.add(mesh);
    mesh.add(...s.rings.map((r) => new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(r.map(([x, y]) => new THREE.Vector3(x, 1.002, -y))), new THREE.LineBasicMaterial({ color: "#f4f7f5" }))));
    return mesh;
  });

  const labels = ["SP", "RJ", "MG", "BA", "RS"].map((code) => {
    const mesh = meshes.find((m) => m.userData.code === code), ring = mesh.userData.rings.reduce((a, b) => (b.length > a.length ? b : a)), el = document.createElement("div");
    el.className = "map-label"; el.append(document.createElement("b"), document.createElement("span"));
    el.children[0].textContent = mesh.userData.name; el.setAttribute("aria-hidden", "true"); holder.append(el);
    return { code, mesh, el, x: ring.reduce((s, p) => s + p[0], 0) / ring.length, z: -ring.reduce((s, p) => s + p[1], 0) / ring.length };
  });
  const spot = new THREE.Vector3(), sight = new THREE.Raycaster();
  const placeLabels = () => {
    const taken = [];
    for (const l of labels) {
      spot.set(l.x, l.mesh.scale.y, l.z);
      sight.set(camera.position, spot.clone().sub(camera.position).normalize());
      l.el.hidden = (sight.intersectObjects(meshes, false)[0]?.object ?? l.mesh) !== l.mesh;
      spot.project(camera);
      const x = ((spot.x + 1) / 2) * holder.clientWidth, y = ((1 - spot.y) / 2) * holder.clientHeight;
      l.el.children[1].textContent = data.units[l.code][Math.round(position)].toLocaleString("en-US");
      l.el.style.transform = `translate(${x}px, ${y}px) translate(-50%, -110%)`;
      if (l.el.hidden) continue;
      const w = l.el.offsetWidth / 2 + 3, h = l.el.offsetHeight + 4;
      l.el.hidden = taken.some((t) => Math.abs(t.x - x) < t.w + w && Math.abs(t.y - y) < h);
      if (!l.el.hidden) taken.push({ x, y, w });
    }
  };

  const controls = new OrbitControls(camera, renderer.domElement);
  Object.assign(controls, { enableZoom: false, enablePan: false, enableDamping: true, dampingFactor: 0.08, minPolarAngle: 0.35, maxPolarAngle: 1.25 });
  renderer.domElement.style.touchAction = "pan-y";
  controls.addEventListener("change", () => (dirty = true));

  const fit = () => {
    const w = holder.clientWidth, h = holder.clientHeight, narrow = w < 800;
    renderer.setSize(w, h); camera.aspect = w / h;
    const distance = narrow ? Math.max(88, 76 / camera.aspect) : 80;
    controls.target.set(0, 1, 0);
    camera.position.setFromSphericalCoords(distance, 0.74, 0.42);
    if (narrow) camera.setViewOffset(w, h, 0, -h * 0.13, w, h); else camera.setViewOffset(w, h, -w * 0.13, 0, w, h);
    camera.updateProjectionMatrix(); controls.update(); dirty = true;
  };
  new ResizeObserver(fit).observe(holder);

  const setHeights = () => {
    const a = Math.floor(position), b = Math.min(a + 1, data.months.length - 1), t = position - a;
    for (const m of meshes) {
      const u = data.units[m.userData.code], v = u ? (u[a] * (1 - t) + u[b] * t) / top : 0;
      m.scale.y = BASE + v * PEAK;
      if (u) m.material.color.lerpColors(low, high, Math.sqrt(v));
      m.material.emissive.set(m === hovered ? "#3a2200" : "#000000");
    }
  };

  const ray = new THREE.Raycaster(), pointer = new THREE.Vector2();
  renderer.domElement.addEventListener("pointermove", (e) => {
    const box = renderer.domElement.getBoundingClientRect();
    pointer.set(((e.clientX - box.left) / box.width) * 2 - 1, -((e.clientY - box.top) / box.height) * 2 + 1);
    ray.setFromCamera(pointer, camera);
    const hit = ray.intersectObjects(meshes, false)[0]?.object ?? null, next = hit?.userData.code ? hit : null;
    if (next !== hovered) { hovered = next; dirty = true; }
    tip.hidden = !hovered;
    if (hovered) {
      tip.textContent = `${hovered.userData.name}: ${(data.units[hovered.userData.code]?.[Math.round(position)] ?? 0).toLocaleString("en-US")} units`;
      tip.style.left = `${Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8)}px`; tip.style.top = `${e.clientY + 16}px`;
    }
  });
  renderer.domElement.addEventListener("pointerleave", () => { hovered = null; tip.hidden = true; dirty = true; });

  let last = 0;
  renderer.setAnimationLoop((now) => {
    const step = Math.min(0.05, (now - last) / 1000); last = now;
    controls.update();
    if (Math.abs(month - position) > 0.002) { position = still ? month : position + (month - position) * Math.min(1, step * 7); dirty = true; label(); }
    else if (position !== month) { position = month; dirty = true; }
    if (dirty) { setHeights(); renderer.render(scene, camera); placeLabels(); dirty = false; }
  });
}

const go = (i) => { month = i; if (!renderer || still) { position = i; } label(); };
const stop = () => { clearInterval(timer); timer = null; play.textContent = "Play"; play.setAttribute("aria-label", "Play the months"); };
play.addEventListener("click", () => {
  if (timer) return stop();
  if (month === data.months.length - 1) go(0);
  play.textContent = "Pause"; play.setAttribute("aria-label", "Pause");
  timer = setInterval(() => (month < data.months.length - 1 ? go(month + 1) : stop()), 650);
});
slider.addEventListener("input", () => { const v = Number(slider.value); stop(); go(v); slider.value = v; });
