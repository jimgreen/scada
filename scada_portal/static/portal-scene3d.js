/* 南极秦岭站综合能源微电网 · 3D 数字孪生站区（Three.js 离线 ESM，零外网依赖）
 * - 全部功率、风速、辐照、SOC、储氢压力及能流粒子方向均由秦岭站真实数据库实时驱动
 * - 离开 3D 视图自动暂停渲染循环，零后台 GPU 损耗
 */
import * as THREE from "./vendor/three/three.module.js";
import { OrbitControls } from "./vendor/three/addons/OrbitControls.js";
import { CSS2DRenderer, CSS2DObject } from "./vendor/three/addons/CSS2DRenderer.js";

const tr = (text) =>
  window.scadaI18n && typeof window.scadaI18n.translateText === "function"
    ? window.scadaI18n.translateText(String(text))
    : String(text);

const fmtNum = (val, digits = 1) => {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
  return Number(val).toFixed(digits);
};

// 区域配色（与 SCADA 全站语义色一致）
const ZONE_COLORS = {
  station: 0xf43f5e,
  wind: 0x38bdf8,
  pv: 0xfbbf24,
  bess: 0x34d399,
  hydrogen: 0xa78bfa,
  diesel: 0xfb923c,
  router: 0x22d3ee,
};

// 预设机位
const CAMERA_PRESETS = {
  overview: { pos: [34, 24, 42], target: [0, 3.2, 0] },
  station: { pos: [14, 11, 18], target: [0, 3.5, 1] },
  wind: { pos: [-16, 16, 16], target: [-18, 8.5, -12] },
  pv: { pos: [26, 11, 14], target: [16, 1.8, -6] },
  bess: { pos: [-20, 9, 20], target: [-14, 2.2, 10] },
  hydrogen: { pos: [22, 10, 22], target: [14, 2.5, 11] },
  diesel: { pos: [6, 11, -26], target: [2, 2.2, -16] },
};

const TOUR_ORDER = ["overview", "station", "wind", "pv", "bess", "hydrogen", "diesel"];

/**
 * 程序化风蚀雪垄法线贴图（无需外部贴图文件）
 */
function createSnowNormalTexture() {
  const N = 256;
  const H = new Float32Array(N * N);
  const hash = (x, z) => {
    let h = (Math.imul(x, 374761393) + Math.imul(z, 668265263)) | 0;
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967295;
  };
  const noise = (x, z, p) => {
    const ix = Math.floor(x);
    const iz = Math.floor(z);
    const fx = x - ix;
    const fz = z - iz;
    const ux = fx * fx * (3 - 2 * fx);
    const uz = fz * fz * (3 - 2 * fz);
    const w = (a) => ((a % p) + p) % p;
    const a = hash(w(ix), w(iz));
    const b = hash(w(ix + 1), w(iz));
    const c = hash(w(ix), w(iz + 1));
    const d = hash(w(ix + 1), w(iz + 1));
    return a + (b - a) * ux + (c - a) * uz + (a - b - c + d) * ux * uz;
  };
  for (let j = 0; j < N; j += 1) {
    for (let i = 0; i < N; i += 1) {
      const u = i / N;
      const v = j / N;
      const r1 = 1 - Math.abs(noise(u * 4, v * 14, 14) * 2 - 1);
      const r2 = noise(u * 28, v * 28, 28);
      H[j * N + i] = r1 * r1 * 0.78 + r2 * 0.22;
    }
  }
  const c = document.createElement("canvas");
  c.width = N;
  c.height = N;
  const ctx = c.getContext("2d");
  const img = ctx.createImageData(N, N);
  for (let j = 0; j < N; j += 1) {
    for (let i = 0; i < N; i += 1) {
      const hx = H[j * N + ((i + 1) % N)] - H[j * N + ((i + N - 1) % N)];
      const hy = H[((j + 1) % N) * N + i] - H[((j + N - 1) % N) * N + i];
      let nx = -hx * 2.1;
      let ny = hy * 2.1;
      let nz = 1.0;
      const len = Math.hypot(nx, ny, nz);
      nx /= len;
      ny /= len;
      nz /= len;
      const o = (j * N + i) * 4;
      img.data[o] = (nx * 0.5 + 0.5) * 255;
      img.data[o + 1] = (ny * 0.5 + 0.5) * 255;
      img.data[o + 2] = (nz * 0.5 + 0.5) * 255;
      img.data[o + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(22, 22);
  return tex;
}

class QinlingScene3D {
  constructor(container, callbacks = {}) {
    this.container = container;
    this.callbacks = callbacks;
    this.active = false;
    this.disposed = false;
    this.dayMode = "night"; // 默认极夜极光风格与门户暗色主题统一
    this.labelsVisible = true;
    this.selectedZone = null;
    this.tourActive = false;
    this.tourIdx = 0;
    this.tourTimer = 0;
    this.camLerp = null;
    this.keys = new Set();
    this.snapshot = null;
    this.rafId = null;
    this.clock = new THREE.Clock();

    this.rotors = [];
    this.zoneGroups = new Map();
    this.zoneLabels = new Map();
    this.pickables = [];
    this.flows = [];
    this.auroraMeshes = [];
    this.bessSocBars = [];
    this.hydroSocRing = null;
    this.dieselBeacons = [];
    this.windowMats = [];

    this._initRenderer();
    this._initLightingAndSky();
    this._buildTerrainAndSnow();
    this._buildQinlingStation();
    this._buildWindFarm();
    this._buildPvArray();
    this._buildBessStation();
    this._buildHydrogenStation();
    this._buildDieselStation();
    this._buildEnergyRouterAndFlows();
    this._initInteractions();
    this.setDayMode(this.dayMode);
    this._resize();
  }

  _initRenderer() {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.08;
    this.renderer.domElement.className = "s3d-webgl";
    this.container.appendChild(this.renderer.domElement);

    this.labelRenderer = new CSS2DRenderer();
    Object.assign(this.labelRenderer.domElement.style, {
      position: "absolute",
      inset: "0",
      pointerEvents: "none",
      overflow: "hidden",
    });
    this.container.appendChild(this.labelRenderer.domElement);

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(46, 1, 0.2, 800);
    const p = CAMERA_PRESETS.overview;
    this.camera.position.set(...p.pos);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.target.set(...p.target);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = Math.PI * 0.485;
    this.controls.minDistance = 8;
    this.controls.maxDistance = 120;
    this.controls.autoRotateSpeed = 0.55;
    this.controls.update();

    this._ro = new ResizeObserver(() => this._resize());
    this._ro.observe(this.container);
  }

  _initLightingAndSky() {
    this.hemiLight = new THREE.HemisphereLight(0xbbe1ff, 0x16253b, 0.75);
    this.scene.add(this.hemiLight);

    this.sunLight = new THREE.DirectionalLight(0xfff5e0, 1.9);
    this.sunLight.position.set(42, 34, 24);
    this.sunLight.castShadow = true;
    this.sunLight.shadow.mapSize.set(2048, 2048);
    this.sunLight.shadow.camera.near = 5;
    this.sunLight.shadow.camera.far = 160;
    const d = 42;
    this.sunLight.shadow.camera.left = -d;
    this.sunLight.shadow.camera.right = d;
    this.sunLight.shadow.camera.top = d;
    this.sunLight.shadow.camera.bottom = -d;
    this.sunLight.shadow.bias = -0.0005;
    this.scene.add(this.sunLight);

    this.rimLight = new THREE.DirectionalLight(0x38bdf8, 0.45);
    this.rimLight.position.set(-36, 18, -28);
    this.scene.add(this.rimLight);

    // 极昼太阳圆盘
    this.sunMesh = new THREE.Mesh(
      new THREE.SphereGeometry(3.2, 24, 16),
      new THREE.MeshBasicMaterial({ color: 0xfffbeb })
    );
    this.sunMesh.position.set(85, 32, -75);
    this.scene.add(this.sunMesh);

    // 极夜星空
    const starCount = 900;
    const starPos = new Float32Array(starCount * 3);
    for (let i = 0; i < starCount; i += 1) {
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.random() * Math.PI * 0.42;
      const r = 220 + Math.random() * 80;
      starPos[i * 3] = Math.sin(phi) * Math.cos(theta) * r;
      starPos[i * 3 + 1] = Math.cos(phi) * r + 10;
      starPos[i * 3 + 2] = Math.sin(phi) * Math.sin(theta) * r;
    }
    const starGeo = new THREE.BufferGeometry();
    starGeo.setAttribute("position", new THREE.BufferAttribute(starPos, 3));
    this.stars = new THREE.Points(
      starGeo,
      new THREE.PointsMaterial({ color: 0xdbeafe, size: 1.15, transparent: true, opacity: 0.85, fog: false })
    );
    this.scene.add(this.stars);

    // 极夜动态极光带（双层半透明丝带）
    for (let k = 0; k < 2; k += 1) {
      const geo = new THREE.PlaneGeometry(180, 26, 48, 4);
      const mat = new THREE.MeshBasicMaterial({
        color: k === 0 ? 0x34d399 : 0x38bdf8,
        transparent: true,
        opacity: k === 0 ? 0.24 : 0.16,
        side: THREE.DoubleSide,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        fog: false,
      });
      const m = new THREE.Mesh(geo, mat);
      m.position.set(k === 0 ? -10 : 18, 46 + k * 8, -95 - k * 15);
      m.rotation.x = 0.18;
      this.scene.add(m);
      this.auroraMeshes.push({ mesh: m, basePos: geo.attributes.position.array.slice(), phase: k * 2.1 });
    }
  }

  _buildTerrainAndSnow() {
    const snowNormal = createSnowNormalTexture();
    const groundGeo = new THREE.PlaneGeometry(280, 280, 64, 64);
    groundGeo.rotateX(-Math.PI / 2);
    const pos = groundGeo.attributes.position;
    for (let i = 0; i < pos.count; i += 1) {
      const x = pos.getX(i);
      const z = pos.getZ(i);
      const dist = Math.hypot(x, z);
      // 站区中心平坦，外围缓慢隆起形成南极冰丘
      const flatMask = Math.max(0, Math.min(1, (dist - 30) / 36));
      const h = flatMask * (Math.sin(x * 0.045) * Math.cos(z * 0.05) * 4.2 + Math.sin((x + z) * 0.025) * 2.8 + 1.6);
      pos.setY(i, h);
    }
    groundGeo.computeVertexNormals();
    this.groundMat = new THREE.MeshStandardMaterial({
      color: 0xdbeafe,
      roughness: 0.78,
      metalness: 0.05,
      normalMap: snowNormal,
      normalScale: new THREE.Vector2(0.45, 0.45),
    });
    const ground = new THREE.Mesh(groundGeo, this.groundMat);
    ground.receiveShadow = true;
    this.scene.add(ground);

    // 站区微弱网格底环（工程空间尺度参考）
    const ringGeo = new THREE.RingGeometry(24.6, 25.0, 72);
    ringGeo.rotateX(-Math.PI / 2);
    const ring = new THREE.Mesh(
      ringGeo,
      new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.22, side: THREE.DoubleSide })
    );
    ring.position.y = 0.04;
    this.scene.add(ring);

    // 飘雪粒子
    const nSnow = 650;
    const sPos = new Float32Array(nSnow * 3);
    for (let i = 0; i < nSnow; i += 1) {
      sPos[i * 3] = (Math.random() - 0.5) * 90;
      sPos[i * 3 + 1] = Math.random() * 32 + 0.5;
      sPos[i * 3 + 2] = (Math.random() - 0.5) * 90;
    }
    const sGeo = new THREE.BufferGeometry();
    sGeo.setAttribute("position", new THREE.BufferAttribute(sPos, 3));
    this.snowPoints = new THREE.Points(
      sGeo,
      new THREE.PointsMaterial({ color: 0xf0f9ff, size: 0.24, transparent: true, opacity: 0.65 })
    );
    this.scene.add(this.snowPoints);
  }

  _registerZone(zoneKey, title, anchorPos) {
    const group = new THREE.Group();
    group.userData.zoneKey = zoneKey;
    this.scene.add(group);
    this.zoneGroups.set(zoneKey, group);

    const el = document.createElement("button");
    el.type = "button";
    el.className = `s3d-tag s3d-tag-${zoneKey}`;
    el.innerHTML = `<span class="s3d-tag-dot"></span><span class="s3d-tag-name">${tr(title)}</span><strong class="s3d-tag-val">—</strong>`;
    el.addEventListener("click", (e) => {
      e.stopPropagation();
      this.selectZone(zoneKey);
    });
    const labelObj = new CSS2DObject(el);
    labelObj.position.set(anchorPos[0], anchorPos[1], anchorPos[2]);
    group.add(labelObj);
    this.zoneLabels.set(zoneKey, { obj: labelObj, el, title });
    return group;
  }

  _markPickable(obj, zoneKey) {
    obj.traverse((child) => {
      if (child.isMesh) {
        child.userData.zoneKey = zoneKey;
        child.castShadow = true;
        child.receiveShadow = true;
        this.pickables.push(child);
      }
    });
  }

  _buildQinlingStation() {
    // 南十字星秦岭站主楼（三翼架空防积雪造型）
    const g = this._registerZone("station", "秦岭主楼负荷", [0, 8.2, 1]);
    const shellMat = new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.36, metalness: 0.32 });
    const trimMat = new THREE.MeshStandardMaterial({ color: 0x1e3a5f, roughness: 0.45, metalness: 0.45 });
    const legMat = new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.5, metalness: 0.7 });
    const winMat = new THREE.MeshStandardMaterial({
      color: 0xfef3c7,
      emissive: 0xf59e0b,
      emissiveIntensity: 0.9,
      roughness: 0.2,
    });
    this.windowMats.push(winMat);

    // 中心六棱核心舱
    const core = new THREE.Mesh(new THREE.CylinderGeometry(3.4, 3.8, 3.6, 6), shellMat);
    core.position.set(0, 3.4, 1);
    g.add(core);
    // 顶部科研观测穹顶
    const dome = new THREE.Mesh(
      new THREE.SphereGeometry(1.75, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2),
      new THREE.MeshStandardMaterial({ color: 0x38bdf8, roughness: 0.2, metalness: 0.5, emissive: 0x0284c7, emissiveIntensity: 0.35 })
    );
    dome.position.set(0, 5.2, 1);
    g.add(dome);

    // 3 翼建筑（呈南十字星放射形态）
    const wingAngles = [0.22, 2.32, 4.42];
    wingAngles.forEach((ang) => {
      const wing = new THREE.Group();
      wing.position.set(0, 0, 1);
      wing.rotation.y = ang;
      const body = new THREE.Mesh(new THREE.BoxGeometry(8.2, 3.1, 3.2), shellMat);
      body.position.set(5.4, 3.25, 0);
      wing.add(body);
      // 深蓝屋脊装饰带
      const roof = new THREE.Mesh(new THREE.BoxGeometry(8.5, 0.38, 3.45), trimMat);
      roof.position.set(5.4, 4.95, 0);
      wing.add(roof);
      // 两侧暖光舷窗条
      [-1.62, 1.62].forEach((zOff) => {
        const win = new THREE.Mesh(new THREE.BoxGeometry(6.8, 0.72, 0.08), winMat);
        win.position.set(5.6, 3.35, zOff);
        wing.add(win);
      });
      // 架空防风雪钢支腿
      [3.2, 6.2, 8.8].forEach((lx) => {
        [-1.1, 1.1].forEach((lz) => {
          const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.2, 1.8, 8), legMat);
          leg.position.set(lx, 0.9, lz);
          wing.add(leg);
        });
      });
      g.add(wing);
    });
    this._markPickable(g, "station");
  }

  _buildWindFarm() {
    // 站区西北侧风电场（5 台标志风机代表全站 11 台交流风电）
    const g = this._registerZone("wind", "风电阵列", [-18, 16.5, -12]);
    const towerMat = new THREE.MeshStandardMaterial({ color: 0xf1f5f9, roughness: 0.38, metalness: 0.28 });
    const nacelleMat = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.35, metalness: 0.4 });
    const bladeMat = new THREE.MeshStandardMaterial({ color: 0xe0f2fe, roughness: 0.32, metalness: 0.15 });
    const tipMat = new THREE.MeshStandardMaterial({ color: 0xef4444, roughness: 0.4, emissive: 0x7f1d1d, emissiveIntensity: 0.3 });

    const coords = [
      [-24, -10],
      [-20, -16],
      [-14, -18],
      [-22, -3],
      [-13, -10],
    ];
    coords.forEach(([x, z], idx) => {
      const turb = new THREE.Group();
      turb.position.set(x, 0, z);
      const h = 11.2 + (idx % 2) * 1.4;
      const base = new THREE.Mesh(new THREE.CylinderGeometry(0.95, 1.25, 0.7, 10), nacelleMat);
      base.position.y = 0.35;
      turb.add(base);
      const tower = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.46, h, 12), towerMat);
      tower.position.y = h / 2 + 0.4;
      turb.add(tower);
      const nac = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.9, 2.2), nacelleMat);
      nac.position.set(0, h + 0.65, -0.2);
      turb.add(nac);

      const hub = new THREE.Group();
      hub.position.set(0, h + 0.65, 0.95);
      const nose = new THREE.Mesh(new THREE.ConeGeometry(0.36, 0.85, 12), bladeMat);
      nose.rotation.x = Math.PI / 2;
      nose.position.z = 0.35;
      hub.add(nose);
      for (let b = 0; b < 3; b += 1) {
        const bPivot = new THREE.Group();
        bPivot.rotation.z = (b * Math.PI * 2) / 3;
        const blade = new THREE.Mesh(new THREE.BoxGeometry(0.32, 4.3, 0.08), bladeMat);
        blade.position.y = 2.25;
        bPivot.add(blade);
        const tip = new THREE.Mesh(new THREE.BoxGeometry(0.26, 0.55, 0.09), tipMat);
        tip.position.y = 4.45;
        bPivot.add(tip);
        hub.add(bPivot);
      }
      hub.rotation.z = idx * 0.9;
      turb.add(hub);
      this.rotors.push(hub);
      g.add(turb);
    });
    this._markPickable(g, "wind");
  }

  _buildPvArray() {
    // 东侧光伏方阵（4 组交/直流光伏）
    const g = this._registerZone("pv", "光伏方阵", [17, 5.2, -7]);
    const frameMat = new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.5, metalness: 0.7 });
    this.pvPanelMat = new THREE.MeshStandardMaterial({
      color: 0x1d4ed8,
      emissive: 0x1e3a8a,
      emissiveIntensity: 0.25,
      roughness: 0.18,
      metalness: 0.65,
    });
    for (let r = 0; r < 3; r += 1) {
      for (let c = 0; c < 4; c += 1) {
        const unit = new THREE.Group();
        unit.position.set(12.5 + c * 3.1, 0, -11.5 + r * 3.8);
        const post = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.12, 1.4, 8), frameMat);
        post.position.y = 0.7;
        unit.add(post);
        const panel = new THREE.Mesh(new THREE.BoxGeometry(2.6, 0.08, 1.85), this.pvPanelMat);
        panel.position.y = 1.55;
        panel.rotation.x = 0.42;
        unit.add(panel);
        g.add(unit);
      }
    }
    this._markPickable(g, "pv");
  }

  _buildBessStation() {
    // 西南侧电化学储能舱（2 座集装箱代表 8 套交/直流储能单元 + 发光 SOC 柱）
    const g = this._registerZone("bess", "电化学储能舱", [-14, 5.8, 11]);
    const bodyMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.45, metalness: 0.5 });
    const accentMat = new THREE.MeshStandardMaterial({ color: 0x0f766e, roughness: 0.4, metalness: 0.3 });

    [-16.2, -11.6].forEach((x) => {
      const box = new THREE.Mesh(new THREE.BoxGeometry(3.4, 2.8, 6.8), bodyMat);
      box.position.set(x, 1.65, 11);
      g.add(box);
      const stripe = new THREE.Mesh(new THREE.BoxGeometry(3.52, 0.32, 6.9), accentMat);
      stripe.position.set(x, 2.85, 11);
      g.add(stripe);
      // 外部 SOC 发光柱
      const socMat = new THREE.MeshStandardMaterial({
        color: 0x34d399,
        emissive: 0x10b981,
        emissiveIntensity: 0.9,
        roughness: 0.25,
      });
      const socBar = new THREE.Mesh(new THREE.BoxGeometry(0.45, 2.1, 0.18), socMat);
      socBar.position.set(x, 1.5, 14.48);
      g.add(socBar);
      this.bessSocBars.push({ mesh: socBar, mat: socMat, baseY: 0.45, maxH: 2.1 });
    });
    this._markPickable(g, "bess");
  }

  _buildHydrogenStation() {
    // 东南侧氢能站（电解制氢舱 + 6 瓶高压储氢罐 + 燃料电池舱）
    const g = this._registerZone("hydrogen", "氢能与储氢站", [14, 6.2, 11]);
    const cabMat = new THREE.MeshStandardMaterial({ color: 0x312e81, roughness: 0.42, metalness: 0.45 });
    const tankMat = new THREE.MeshStandardMaterial({ color: 0xc4b5fd, roughness: 0.25, metalness: 0.6 });
    const pipeMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.3, metalness: 0.8 });

    // 电解制氢舱
    const elCab = new THREE.Mesh(new THREE.BoxGeometry(3.2, 2.6, 5.2), cabMat);
    elCab.position.set(10.8, 1.5, 11);
    g.add(elCab);

    // 6 联高压储氢瓶组
    for (let i = 0; i < 6; i += 1) {
      const tx = 13.6 + (i % 3) * 0.95;
      const tz = 9.5 + Math.floor(i / 3) * 1.4;
      const cyl = new THREE.Mesh(new THREE.CapsuleGeometry(0.36, 2.6, 8, 12), tankMat);
      cyl.position.set(tx, 1.85, tz);
      g.add(cyl);
    }
    // 储氢液位光环
    const ringMat = new THREE.MeshStandardMaterial({
      color: 0xa78bfa,
      emissive: 0x8b5cf6,
      emissiveIntensity: 1.0,
    });
    this.hydroSocRing = new THREE.Mesh(new THREE.TorusGeometry(1.75, 0.1, 8, 32), ringMat);
    this.hydroSocRing.rotation.x = Math.PI / 2;
    this.hydroSocRing.position.set(14.55, 2.0, 10.2);
    g.add(this.hydroSocRing);

    // 燃料电池发电舱
    const fcCab = new THREE.Mesh(new THREE.BoxGeometry(3.2, 2.6, 5.2), cabMat);
    fcCab.position.set(18.0, 1.5, 11);
    g.add(fcCab);

    // 供氢总管
    const pipe = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, 7.6, 8), pipeMat);
    pipe.rotation.z = Math.PI / 2;
    pipe.position.set(14.4, 3.05, 11);
    g.add(pipe);
    this._markPickable(g, "hydrogen");
  }

  _buildDieselStation() {
    // 正北侧柴油保供发电舱（4 台柴发机组）
    const g = this._registerZone("diesel", "柴发保供舱", [2, 6.0, -16]);
    const bodyMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.5, metalness: 0.55 });
    const orangeMat = new THREE.MeshStandardMaterial({ color: 0xea580c, roughness: 0.4, metalness: 0.3 });
    const stackMat = new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.4, metalness: 0.8 });

    const house = new THREE.Mesh(new THREE.BoxGeometry(9.2, 3.0, 4.4), bodyMat);
    house.position.set(2, 1.65, -16);
    g.add(house);
    const band = new THREE.Mesh(new THREE.BoxGeometry(9.35, 0.42, 4.55), orangeMat);
    band.position.set(2, 2.85, -16);
    g.add(band);

    for (let i = 0; i < 4; i += 1) {
      const sx = -1.2 + i * 2.15;
      const pipe = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.2, 1.8, 10), stackMat);
      pipe.position.set(sx, 3.9, -16.8);
      g.add(pipe);
      const bMat = new THREE.MeshStandardMaterial({
        color: 0xfb923c,
        emissive: 0xf97316,
        emissiveIntensity: 0.15,
      });
      const lamp = new THREE.Mesh(new THREE.SphereGeometry(0.22, 12, 8), bMat);
      lamp.position.set(sx, 3.35, -13.75);
      g.add(lamp);
      this.dieselBeacons.push(bMat);
    }
    this._markPickable(g, "diesel");
  }

  _buildEnergyRouterAndFlows() {
    // 交直流母线能源中枢
    const g = this._registerZone("router", "交直流母线中枢", [0, 4.0, -6.5]);
    const hubMat = new THREE.MeshStandardMaterial({
      color: 0x0e7490,
      emissive: 0x06b6d4,
      emissiveIntensity: 0.35,
      roughness: 0.3,
      metalness: 0.65,
    });
    const hub = new THREE.Mesh(new THREE.BoxGeometry(3.6, 2.2, 2.6), hubMat);
    hub.position.set(0, 1.25, -6.5);
    g.add(hub);
    this._markPickable(g, "router");

    const hubPos = new THREE.Vector3(0, 0.35, -6.5);
    const defs = [
      { key: "wind", from: new THREE.Vector3(-18, 0.35, -12), to: hubPos, color: ZONE_COLORS.wind },
      { key: "pv", from: new THREE.Vector3(16, 0.35, -7), to: hubPos, color: ZONE_COLORS.pv },
      { key: "diesel", from: new THREE.Vector3(2, 0.35, -15), to: hubPos, color: ZONE_COLORS.diesel },
      { key: "bess", from: new THREE.Vector3(-14, 0.35, 10), to: hubPos, color: ZONE_COLORS.bess },
      { key: "hydrogen", from: new THREE.Vector3(14, 0.35, 10), to: hubPos, color: ZONE_COLORS.hydrogen },
      { key: "station", from: hubPos, to: new THREE.Vector3(0, 0.35, 1), color: ZONE_COLORS.station },
    ];

    defs.forEach((def) => {
      const mid = def.from.clone().add(def.to).multiplyScalar(0.5);
      mid.y += 0.35;
      const curve = new THREE.QuadraticBezierCurve3(def.from, mid, def.to);
      const tubeGeo = new THREE.TubeGeometry(curve, 24, 0.09, 6, false);
      const tubeMat = new THREE.MeshBasicMaterial({
        color: def.color,
        transparent: true,
        opacity: 0.36,
      });
      const tube = new THREE.Mesh(tubeGeo, tubeMat);
      this.scene.add(tube);

      const dots = [];
      const dotGeo = new THREE.SphereGeometry(0.24, 10, 8);
      const dotMat = new THREE.MeshBasicMaterial({ color: def.color });
      for (let i = 0; i < 4; i += 1) {
        const dot = new THREE.Mesh(dotGeo, dotMat);
        dot.visible = false;
        this.scene.add(dot);
        dots.push({ mesh: dot, phase: i / 4 });
      }
      this.flows.push({ key: def.key, curve, tubeMat, dots, dir: 1, speed: 0, active: false });
    });
  }

  _initInteractions() {
    this.raycaster = new THREE.Raycaster();
    this.pointerDownPos = { x: 0, y: 0 };
    const dom = this.renderer.domElement;

    this._onPointerDown = (e) => {
      this.pointerDownPos = { x: e.clientX, y: e.clientY };
      this.camLerp = null;
      this.tourActive = false;
      this.callbacks.onTourChange?.(false);
    };
    dom.addEventListener("pointerdown", this._onPointerDown);

    this._onPointerUp = (e) => {
      if (e.button !== 0) return;
      if (Math.hypot(e.clientX - this.pointerDownPos.x, e.clientY - this.pointerDownPos.y) > 5) return;
      const r = dom.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) return;
      const ndc = new THREE.Vector2(
        ((e.clientX - r.left) / r.width) * 2 - 1,
        -((e.clientY - r.top) / r.height) * 2 + 1
      );
      this.raycaster.setFromCamera(ndc, this.camera);
      const hits = this.raycaster.intersectObjects(this.pickables, false);
      if (hits.length > 0 && hits[0].object.userData.zoneKey) {
        this.selectZone(hits[0].object.userData.zoneKey);
      }
    };
    dom.addEventListener("pointerup", this._onPointerUp);

    this._onKeyDown = (e) => {
      if (!this.active) return;
      const tag = document.activeElement?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const k = e.key.toLowerCase();
      if (["w", "a", "s", "d", "q", "e"].includes(k)) {
        this.keys.add(k);
        this.camLerp = null;
        this.tourActive = false;
        this.callbacks.onTourChange?.(false);
      }
    };
    this._onKeyUp = (e) => {
      this.keys.delete(e.key.toLowerCase());
    };
    this._onBlur = () => {
      this.keys.clear();
    };
    window.addEventListener("keydown", this._onKeyDown);
    window.addEventListener("keyup", this._onKeyUp);
    window.addEventListener("blur", this._onBlur);
  }

  selectZone(zoneKey) {
    this.selectedZone = zoneKey;
    this.zoneLabels.forEach((item, key) => {
      item.el.classList.toggle("is-selected", key === zoneKey);
    });
    if (zoneKey && CAMERA_PRESETS[zoneKey]) {
      this.setCameraPreset(zoneKey);
    }
    this.callbacks.onSelectZone?.(zoneKey);
  }

  setCameraPreset(key) {
    const p = CAMERA_PRESETS[key];
    if (!p) return;
    this.camLerp = {
      fromPos: this.camera.position.clone(),
      toPos: new THREE.Vector3(...p.pos),
      fromTgt: this.controls.target.clone(),
      toTgt: new THREE.Vector3(...p.target),
      t: 0,
      dur: 0.75,
    };
  }

  setDayMode(mode) {
    this.dayMode = mode === "day" ? "day" : "night";
    const isDay = this.dayMode === "day";
    this.scene.background = new THREE.Color(isDay ? 0x8db7d8 : 0x050d1e);
    this.scene.fog = new THREE.FogExp2(isDay ? 0xa9cde6 : 0x071326, isDay ? 0.0055 : 0.0072);
    this.hemiLight.intensity = isDay ? 1.15 : 0.42;
    this.hemiLight.color.setHex(isDay ? 0xdbeafe : 0x38bdf8);
    this.hemiLight.groundColor.setHex(isDay ? 0x94a3b8 : 0x0b172a);
    this.sunLight.intensity = isDay ? 2.15 : 0.42;
    this.sunLight.color.setHex(isDay ? 0xfff8e7 : 0x93c5fd);
    this.groundMat.color.setHex(isDay ? 0xeef6ff : 0x3a5270);
    this.sunMesh.visible = isDay;
    this.stars.visible = !isDay;
    this.auroraMeshes.forEach((a) => { a.mesh.visible = !isDay; });
    this.windowMats.forEach((m) => { m.emissiveIntensity = isDay ? 0.35 : 1.25; });
  }

  setAutoRotate(enabled) {
    this.controls.autoRotate = Boolean(enabled);
  }

  toggleTour() {
    this.tourActive = !this.tourActive;
    if (this.tourActive) {
      this.tourIdx = 0;
      this.tourTimer = 0;
      this.setCameraPreset(TOUR_ORDER[0]);
    }
    this.callbacks.onTourChange?.(this.tourActive);
    return this.tourActive;
  }

  setLabelsVisible(visible) {
    this.labelsVisible = Boolean(visible);
    this.zoneLabels.forEach((item) => {
      item.obj.visible = this.labelsVisible;
    });
  }

  refreshI18n() {
    this.zoneLabels.forEach((item) => {
      const nameEl = item.el.querySelector(".s3d-tag-name");
      if (nameEl) nameEl.textContent = tr(item.title);
    });
  }

  updateData(snapshot) {
    this.snapshot = snapshot;
    const rt = snapshot?.realtime || {};
    const setTag = (key, text) => {
      const item = this.zoneLabels.get(key);
      if (!item) return;
      const valEl = item.el.querySelector(".s3d-tag-val");
      if (valEl) valEl.textContent = text;
    };

    const loadKw = rt.total_load_kw;
    const windKw = rt.wind_kw;
    const pvKw = rt.pv_kw;
    const dieselKw = rt.diesel_kw;
    const stKw = rt.storage_kw;
    const stSoc = rt.storage_soc_pct;
    const h2Gen = rt.hydrogen_gen_kw;
    const h2Prod = rt.hydrogen_prod_kw;
    const h2Soc = rt.hydro_soc_pct;
    const h2Pres = rt.hydro_pressure_mpa;

    setTag("station", loadKw != null ? `${fmtNum(loadKw, 1)} kW` : "—");
    setTag("wind", windKw != null ? `${fmtNum(windKw, 1)} kW` : "—");
    setTag("pv", pvKw != null ? `${fmtNum(pvKw, 1)} kW` : "—");
    setTag("diesel", dieselKw != null ? `${fmtNum(dieselKw, 1)} kW` : "—");
    setTag(
      "bess",
      `${stKw != null ? `${stKw >= 0 ? "+" : ""}${fmtNum(stKw, 1)} kW` : "—"} · ${stSoc != null ? `${fmtNum(stSoc, 0)}%` : "—"}`
    );
    const h2Net = (h2Gen || 0) - (h2Prod || 0);
    setTag(
      "hydrogen",
      `${h2Soc != null ? `${fmtNum(h2Soc, 0)}%` : "—"} · ${h2Pres != null ? `${fmtNum(h2Pres, 1)} MPa` : (h2Prod != null ? `${fmtNum(h2Net, 1)} kW` : "—")}`
    );
    setTag("router", rt.renewable_ratio_pct != null ? `${tr("绿电")} ${fmtNum(rt.renewable_ratio_pct, 1)}%` : "—");

    // 储能外部 SOC 发光柱高度与颜色
    const socRatio = stSoc != null ? Math.max(0.08, Math.min(1, Number(stSoc) / 100)) : 0.15;
    this.bessSocBars.forEach((b) => {
      b.mesh.scale.y = socRatio;
      b.mesh.position.y = b.baseY + (b.maxH * socRatio) / 2;
      const c = socRatio < 0.25 ? 0xf43f5e : (socRatio < 0.45 ? 0xfbbf24 : 0x34d399);
      b.mat.color.setHex(c);
      b.mat.emissive.setHex(c);
    });

    // 储氢液位光环高度
    if (this.hydroSocRing) {
      const hRatio = h2Soc != null ? Math.max(0.1, Math.min(1, Number(h2Soc) / 100)) : 0.3;
      this.hydroSocRing.position.y = 0.75 + hRatio * 2.15;
    }

    // 柴发运行指示灯
    const dieselRunning = Number(dieselKw || 0) > 0.5;
    this.dieselBeacons.forEach((m) => {
      m.emissiveIntensity = dieselRunning ? 1.5 : 0.1;
    });

    // 光伏板随真实辐照调光
    if (this.pvPanelMat) {
      const irr = Number(rt.irradiance || 0);
      this.pvPanelMat.emissiveIntensity = 0.15 + Math.min(0.65, (irr / 800) * 0.65);
    }

    // 更新 6 条真实能流粒子速度与方向
    const powerByFlow = {
      wind: Number(windKw || 0),
      pv: Number(pvKw || 0),
      diesel: Number(dieselKw || 0),
      bess: Number(stKw || 0), // >0 放电向母线，<0 充电流向储能
      hydrogen: Number(h2Gen || 0) - Number(h2Prod || 0), // >0 发电向母线，<0 制氢耗电
      station: Number(loadKw || 0),
    };
    this.flows.forEach((fl) => {
      const p = powerByFlow[fl.key] || 0;
      const mag = Math.abs(p);
      fl.active = mag > 0.2;
      fl.dir = p >= 0 ? 1 : -1;
      fl.speed = fl.active ? Math.min(0.75, 0.14 + Math.sqrt(mag) * 0.03) : 0;
      fl.tubeMat.opacity = fl.active ? 0.52 : 0.14;
      fl.dots.forEach((d) => { d.mesh.visible = fl.active; });
    });
  }

  _resize() {
    if (this.disposed) return;
    const w = this.container.clientWidth;
    const h = this.container.clientHeight;
    if (w < 40 || h < 40) return;
    this.renderer.setSize(w, h);
    this.labelRenderer.setSize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  setActive(active) {
    const next = Boolean(active);
    if (this.active === next) return;
    this.active = next;
    if (this.active) {
      this.clock.getDelta();
      this._resize();
      this._loop();
    } else if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
  }

  _loop() {
    if (!this.active || this.disposed) return;
    this.rafId = requestAnimationFrame(() => this._loop());
    const dt = Math.min(0.08, this.clock.getDelta());
    const elapsed = this.clock.elapsedTime;

    // 1. 风机旋转（由真实风速/有功驱动）
    const ws = Number(this.snapshot?.realtime?.wind_speed ?? 0);
    const wkw = Number(this.snapshot?.realtime?.wind_kw ?? 0);
    const omega = wkw > 0.2 || ws > 2.0 ? Math.min(4.2, 0.55 + (ws > 0 ? ws * 0.18 : Math.sqrt(wkw) * 0.12)) : 0;
    if (omega > 0) {
      for (const hub of this.rotors) hub.rotation.z -= omega * dt;
    }

    // 2. 极光波动
    if (this.dayMode === "night") {
      for (const a of this.auroraMeshes) {
        const attr = a.mesh.geometry.attributes.position;
        const base = a.basePos;
        for (let i = 0; i < attr.count; i += 1) {
          const x = base[i * 3];
          const y = base[i * 3 + 1];
          const zOff = Math.sin(x * 0.045 + elapsed * 0.65 + a.phase) * 7.5 + Math.cos(y * 0.1 + elapsed * 0.4) * 2.5;
          attr.setZ(i, zOff);
        }
        attr.needsUpdate = true;
      }
    }

    // 3. 飘雪动画
    const sAttr = this.snowPoints.geometry.attributes.position;
    const windDrift = Math.max(1.2, Math.min(8.5, ws * 0.45));
    for (let i = 0; i < sAttr.count; i += 1) {
      let x = sAttr.getX(i) + windDrift * dt;
      let y = sAttr.getY(i) - (1.8 + (i % 5) * 0.22) * dt;
      let z = sAttr.getZ(i) + Math.sin(elapsed + i) * 0.35 * dt;
      if (y < 0.2) y = 32;
      if (x > 45) x = -45;
      sAttr.setXYZ(i, x, y, z);
    }
    sAttr.needsUpdate = true;

    // 4. 实时能流粒子
    for (const fl of this.flows) {
      if (!fl.active) continue;
      for (const d of fl.dots) {
        d.phase = (d.phase + fl.dir * fl.speed * dt + 1) % 1;
        fl.curve.getPoint(d.phase, d.mesh.position);
      }
    }

    // 5. 自动巡游与相机补间
    if (this.tourActive) {
      this.tourTimer += dt;
      if (this.tourTimer >= 5.2) {
        this.tourTimer = 0;
        this.tourIdx = (this.tourIdx + 1) % TOUR_ORDER.length;
        this.setCameraPreset(TOUR_ORDER[this.tourIdx]);
      }
    }
    if (this.camLerp) {
      this.camLerp.t += dt / this.camLerp.dur;
      const k = Math.min(1, this.camLerp.t);
      const ease = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
      this.camera.position.lerpVectors(this.camLerp.fromPos, this.camLerp.toPos, ease);
      this.controls.target.lerpVectors(this.camLerp.fromTgt, this.camLerp.toTgt, ease);
      if (k >= 1) this.camLerp = null;
    }

    // 6. WASD + QE 自由漫游
    if (this.keys.size > 0) {
      const speed = 18 * dt;
      const forward = new THREE.Vector3();
      this.camera.getWorldDirection(forward);
      forward.y = 0;
      if (forward.lengthSq() > 1e-4) forward.normalize();
      const right = new THREE.Vector3().crossVectors(forward, new THREE.Vector3(0, 1, 0)).normalize();
      const delta = new THREE.Vector3();
      if (this.keys.has("w")) delta.addScaledVector(forward, speed);
      if (this.keys.has("s")) delta.addScaledVector(forward, -speed);
      if (this.keys.has("d")) delta.addScaledVector(right, speed);
      if (this.keys.has("a")) delta.addScaledVector(right, -speed);
      if (this.keys.has("e")) delta.y += speed * 0.7;
      if (this.keys.has("q")) delta.y -= speed * 0.7;
      this.camera.position.add(delta);
      this.controls.target.add(delta);
      if (this.camera.position.y < 1.5) this.camera.position.y = 1.5;
    }

    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    this.labelRenderer.render(this.scene, this.camera);
  }

  dispose() {
    this.disposed = true;
    this.setActive(false);
    this.keys.clear();
    this._ro?.disconnect();
    const dom = this.renderer?.domElement;
    if (dom) {
      if (this._onPointerDown) dom.removeEventListener("pointerdown", this._onPointerDown);
      if (this._onPointerUp) dom.removeEventListener("pointerup", this._onPointerUp);
    }
    window.removeEventListener("keydown", this._onKeyDown);
    window.removeEventListener("keyup", this._onKeyUp);
    window.removeEventListener("blur", this._onBlur);
    this.scene?.traverse((obj) => {
      if (obj.geometry) obj.geometry.dispose?.();
      if (obj.material) {
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        mats.forEach((m) => {
          ["map", "normalMap", "roughnessMap", "metalnessMap", "emissiveMap"].forEach((tk) => m[tk]?.dispose?.());
          m.dispose?.();
        });
      }
    });
    this.controls?.dispose();
    this.renderer?.dispose();
    this.renderer?.domElement?.remove();
    this.labelRenderer?.domElement?.remove();
    this.rotors.length = 0;
    this.pickables.length = 0;
    this.flows.clear();
    this.zoneLabels.clear();
  }
}

window.ScadaScene3D = {
  create(container, callbacks) {
    return new QinlingScene3D(container, callbacks);
  },
};
