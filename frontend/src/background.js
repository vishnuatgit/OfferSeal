// HireProof's background: a slow field of points in the brand blue, with a scan line that sweeps across it
// ("checking") and a soft ripple under the pointer. Decoration only, so it never gets in the way:
// - loaded by app.js after the page is ready, never on Save-Data or very low-memory phones;
// - all motion runs on the GPU (one shader), the CPU only updates a few numbers per frame;
// - stops when the tab is hidden, calms down while you type, and drops quality on slow devices;
// - a single still frame for "reduce motion"; if WebGL fails or the context is lost, the CSS backdrop stays.
import {
  AdditiveBlending,
  BufferGeometry,
  Color,
  Float32BufferAttribute,
  NormalBlending,
  PerspectiveCamera,
  Plane,
  Points,
  Raycaster,
  Scene,
  ShaderMaterial,
  Vector2,
  Vector3,
  WebGLRenderer,
} from "three";

const VERTEX = /* glsl */ `
  uniform float uTime;
  uniform float uScan;
  uniform float uSize;
  uniform float uPixelRatio;
  uniform vec2 uPointer;
  uniform float uPointerStrength;
  attribute float aRand;
  varying float vAlpha;
  varying float vGlow;
  varying float vShade;

  void main() {
    vec3 p = position;
    float t = uTime;
    float wave = sin(p.x * 0.32 + t * 0.55) * 0.34
               + cos(p.z * 0.41 - t * 0.42) * 0.30
               + sin((p.x + p.z) * 0.17 + t * 0.27) * 0.48;
    float d = distance(p.xz, uPointer);
    float ripple = uPointerStrength * exp(-d * d * 0.16) * (0.85 + 0.35 * sin(d * 2.4 - t * 3.2));
    p.y += wave + ripple;
    vShade = smoothstep(-1.0, 1.3, wave + ripple);

    float band = p.x * 0.86 + p.z * 0.5 - uScan;
    vGlow = exp(-band * band * 0.55);

    vec4 mv = modelViewMatrix * vec4(p, 1.0);
    gl_Position = projectionMatrix * mv;
    float depth = -mv.z;
    gl_PointSize = uSize * uPixelRatio * (0.8 + 0.6 * aRand + 1.4 * vGlow) * (10.0 / depth);
    vAlpha = smoothstep(34.0, 13.0, depth) * smoothstep(1.0, 4.0, depth) * (0.5 + 0.5 * aRand);
  }
`;

const FRAGMENT = /* glsl */ `
  uniform vec3 uColor;
  uniform vec3 uGlow;
  uniform float uOpacity;
  varying float vAlpha;
  varying float vGlow;
  varying float vShade;

  void main() {
    float r = length(gl_PointCoord - 0.5);
    if (r > 0.5) discard;
    float soft = smoothstep(0.5, 0.05, r);
    vec3 colour = mix(uColor, uGlow, vGlow);
    gl_FragColor = vec4(colour, soft * vAlpha * uOpacity * (0.35 + 0.85 * vShade + 1.4 * vGlow));
  }
`;

const THEMES = {
  dark: { color: "#2b6bff", glow: "#a9c2ff", opacity: 0.95, blending: AdditiveBlending },
  light: { color: "#0057ff", glow: "#002fa3", opacity: 0.5, blending: NormalBlending },
};

function isDark() {
  return getComputedStyle(document.documentElement).colorScheme.includes("dark");
}

function field(columns, rows, width, depth) {
  const positions = new Float32Array(columns * rows * 3);
  const rand = new Float32Array(columns * rows);
  let i = 0;
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < columns; c++) {
      const jitter = 0.18;
      positions[i * 3] = (c / (columns - 1) - 0.5) * width + (Math.random() - 0.5) * jitter;
      positions[i * 3 + 1] = 0;
      positions[i * 3 + 2] = 4 - (r / (rows - 1)) * depth + (Math.random() - 0.5) * jitter;
      rand[i] = Math.random();
      i++;
    }
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(positions, 3));
  geometry.setAttribute("aRand", new Float32BufferAttribute(rand, 1));
  return geometry;
}

/** Starts the background inside `host`. Returns a stop function, or null when WebGL isn't available. */
export function start(host, { still = false, small = false } = {}) {
  let renderer;
  try {
    renderer = new WebGLRenderer({ antialias: false, alpha: true, powerPreference: "low-power" });
  } catch (e) {
    return null;
  }
  const canvas = renderer.domElement;
  canvas.setAttribute("aria-hidden", "true");
  let pixelRatio = Math.min(window.devicePixelRatio || 1, small ? 1.5 : 1.75);
  renderer.setPixelRatio(pixelRatio);
  renderer.setClearColor(0x000000, 0);

  const scene = new Scene();
  const camera = new PerspectiveCamera(52, 1, 0.1, 80);
  const geometry = small ? field(96, 96, 30, 40) : field(210, 140, 64, 44);
  const uniforms = {
    uTime: { value: 6 },
    uScan: { value: -40 },
    uSize: { value: small ? 3.0 : 2.6 },
    uPixelRatio: { value: pixelRatio },
    uPointer: { value: new Vector2(0, -100) },
    uPointerStrength: { value: 0 },
    uColor: { value: new Color() },
    uGlow: { value: new Color() },
    uOpacity: { value: 1 },
  };
  const material = new ShaderMaterial({
    uniforms,
    vertexShader: VERTEX,
    fragmentShader: FRAGMENT,
    transparent: true,
    depthWrite: false,
  });
  scene.add(new Points(geometry, material));

  const applyTheme = () => {
    const theme = THEMES[isDark() ? "dark" : "light"];
    uniforms.uColor.value.set(theme.color);
    uniforms.uGlow.value.set(theme.glow);
    uniforms.uOpacity.value = theme.opacity;
    material.blending = theme.blending;
    material.needsUpdate = true;
  };
  applyTheme();

  // Eye level: low, so the waves read as rolling hills and the field stays below the headline.
  const eye = () => (camera.aspect < 0.8 ? 2.3 : 1.9);
  const resize = () => {
    const width = window.innerWidth;
    const height = window.innerHeight;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    // Phones are tall: step back so the field still fills the lower part of the screen.
    camera.position.set(0, eye(), camera.aspect < 0.8 ? 10 : 8);
    camera.lookAt(0, eye() - 0.35, -6);
    camera.updateProjectionMatrix();
  };
  resize();

  // Pointer ripple (mouse and pen only): where the pointer meets the field.
  const raycaster = new Raycaster();
  const ground = new Plane(new Vector3(0, 1, 0), 0);
  const hit = new Vector3();
  const pointerTarget = new Vector2(0, -100);
  let pointerActive = 0;
  const onPointer = (event) => {
    if (event.pointerType === "touch") return;
    const ndc = new Vector2((event.clientX / window.innerWidth) * 2 - 1, -(event.clientY / window.innerHeight) * 2 + 1);
    raycaster.setFromCamera(ndc, camera);
    if (raycaster.ray.intersectPlane(ground, hit)) {
      pointerTarget.set(hit.x, hit.z);
      pointerActive = 1;
    }
  };
  const onLeave = () => { pointerActive = 0; };

  // Calm while someone is typing or pasting an offer.
  let calm = 1;
  const onFocus = (event) => { if (event.target.matches("textarea, input")) calm = 0.25; };
  const onBlur = () => { calm = 1; };

  let running = false;
  let frame = 0;
  let last = performance.now();
  let time = 6;
  let slowFrames = 0;
  let scanClock = 0;

  const render = () => renderer.render(scene, camera);

  const tick = (now) => {
    if (!running) return;
    frame = requestAnimationFrame(tick);
    const dt = Math.min((now - last) / 1000, 0.1);
    last = now;
    // Adaptive quality: a device that keeps missing frames gets a lighter canvas.
    slowFrames = dt > 0.034 ? slowFrames + 1 : Math.max(0, slowFrames - 1);
    if (slowFrames > 90 && pixelRatio > 1) {
      pixelRatio = 1;
      renderer.setPixelRatio(1);
      uniforms.uPixelRatio.value = 1;
      resize();
      slowFrames = 0;
    }
    time += dt * calm;
    uniforms.uTime.value = time;
    // One sweep every 9 seconds, then a pause.
    scanClock = (scanClock + dt * calm) % 9;
    uniforms.uScan.value = -34 + scanClock * 10;
    uniforms.uPointer.value.lerp(pointerTarget, 0.08);
    uniforms.uPointerStrength.value += (pointerActive * 0.9 - uniforms.uPointerStrength.value) * 0.05;
    // A little parallax as the page scrolls.
    camera.position.y += (eye() + Math.min(window.scrollY, 1200) * 0.0006 - camera.position.y) * 0.1;
    render();
  };

  const play = () => {
    if (still || running || document.hidden) return;
    running = true;
    last = performance.now();
    frame = requestAnimationFrame(tick);
  };
  const pause = () => {
    running = false;
    cancelAnimationFrame(frame);
  };
  const onVisibility = () => (document.hidden ? pause() : play());

  const stop = () => {
    pause();
    window.removeEventListener("resize", onResizeEvent);
    window.removeEventListener("pointermove", onPointer);
    document.removeEventListener("pointerleave", onLeave);
    document.removeEventListener("visibilitychange", onVisibility);
    document.removeEventListener("focusin", onFocus);
    document.removeEventListener("focusout", onBlur);
    themeWatch.disconnect();
    scheme.removeEventListener("change", onTheme);
    geometry.dispose();
    material.dispose();
    renderer.dispose();
    canvas.remove();
  };

  let resizeTimer = 0;
  const onResizeEvent = () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { resize(); if (!running) render(); }, 120);
  };
  const onTheme = () => { applyTheme(); if (!running) render(); };
  const themeWatch = new MutationObserver(onTheme);
  themeWatch.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  const scheme = window.matchMedia("(prefers-color-scheme: dark)");
  scheme.addEventListener("change", onTheme);

  canvas.addEventListener("webglcontextlost", (event) => {
    event.preventDefault();
    stop();
    document.documentElement.classList.add("bg-off");
  });
  window.addEventListener("resize", onResizeEvent, { passive: true });
  if (!still) {
    window.addEventListener("pointermove", onPointer, { passive: true });
    document.addEventListener("pointerleave", onLeave);
    document.addEventListener("focusin", onFocus);
    document.addEventListener("focusout", onBlur);
  }
  document.addEventListener("visibilitychange", onVisibility);

  host.append(canvas);
  render();
  requestAnimationFrame(() => canvas.classList.add("is-on"));
  play();
  return stop;
}
