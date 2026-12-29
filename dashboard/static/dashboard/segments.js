import * as THREE from "three";
import { OrbitControls } from "orbit";

const data = JSON.parse(document.getElementById("segment-plot-data").textContent);
const holder = document.getElementById("segment-plot");
const fallback = holder.querySelector(".map-fallback");
let renderer;
try {
  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
} catch {
  fallback.hidden = false;
}

if (renderer) {
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.domElement.setAttribute("role", "img");
  renderer.domElement.setAttribute("aria-label", "3D scatter of customers coloured by cluster. Drag to rotate.");
  holder.append(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
  const palette = [new THREE.Color("#00594f"), new THREE.Color("#d17a22")];

  function addCloud(points, size) {
    const positions = new Float32Array(points.length * 3);
    const colors = new Float32Array(points.length * 3);
    points.forEach((point, index) => {
      positions[index * 3] = point[0];
      positions[index * 3 + 1] = point[1];
      positions[index * 3 + 2] = point[2];
      palette[point[3]].toArray(colors, index * 3);
    });
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    scene.add(new THREE.Points(geometry, new THREE.PointsMaterial({
      size, vertexColors: true, sizeAttenuation: true,
    })));
  }

  addCloud(data.points, 0.07);
  if (data.customer) {
    const marker = new THREE.Mesh(
      new THREE.SphereGeometry(0.22, 18, 14),
      new THREE.MeshBasicMaterial({ color: "#111111" }),
    );
    marker.position.set(data.customer[0], data.customer[1], data.customer[2]);
    scene.add(marker);
  }

  const bounds = new THREE.Box3().setFromObject(scene);
  const center = bounds.getCenter(new THREE.Vector3());
  const span = bounds.getSize(new THREE.Vector3()).length();
  camera.position.copy(center).add(new THREE.Vector3(span * 0.45, span * 0.3, span * 0.75));
  camera.near = Math.max(span / 200, 0.01);
  camera.far = span * 10;
  camera.lookAt(center);
  camera.updateProjectionMatrix();

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(center);
  controls.enableDamping = true;

  function resize() {
    const width = holder.clientWidth;
    const height = holder.clientHeight;
    renderer.setSize(width, height, false);
    camera.aspect = width / Math.max(height, 1);
    camera.updateProjectionMatrix();
  }
  resize();
  addEventListener("resize", resize);
  renderer.setAnimationLoop(() => {
    controls.update();
    renderer.render(scene, camera);
  });
}
