// Prueba de la Etapa 1: carga el PMX, cambia el tablero, anima en reposo y usa física.
import { ArcRotateCamera } from "@babylonjs/core/Cameras/arcRotateCamera";
import { Engine } from "@babylonjs/core/Engines/engine";
import { DirectionalLight } from "@babylonjs/core/Lights/directionalLight";
import { LoadAssetContainerAsync } from "@babylonjs/core/Loading/sceneLoader";
import { Color3, Color4 } from "@babylonjs/core/Maths/math.color";
import { Matrix, Quaternion, Vector3 } from "@babylonjs/core/Maths/math.vector";
import { Scene } from "@babylonjs/core/scene";
import { RegisterMmdOutlineRenderer } from "babylon-mmd/esm/Loader/mmdOutlineRenderer.pure";
import { MmdStandardMaterialBuilder } from "babylon-mmd/esm/Loader/mmdStandardMaterialBuilder";
import { RegisterPmxLoader } from "babylon-mmd/esm/Loader/pmxLoader.pure";
import { VmdLoader } from "babylon-mmd/esm/Loader/vmdLoader";
import "babylon-mmd/esm/Runtime/Animation/mmdRuntimeModelAnimation";
import type { IMmdRuntimeBone } from "babylon-mmd/esm/Runtime/IMmdRuntimeBone";
import type { MmdMesh } from "babylon-mmd/esm/Runtime/mmdMesh";
import { MmdRuntime } from "babylon-mmd/esm/Runtime/mmdRuntime";
import { MmdStandardMaterialProxy } from "babylon-mmd/esm/Runtime/mmdStandardMaterialProxy";
import { MmdWasmInstanceTypeMPR } from "babylon-mmd/esm/Runtime/Optimized/InstanceType/multiPhysicsRelease";
import { GetMmdWasmInstance } from "babylon-mmd/esm/Runtime/Optimized/mmdWasmInstance";
import { MultiPhysicsRuntime } from "babylon-mmd/esm/Runtime/Optimized/Physics/Bind/Impl/multiPhysicsRuntime";
import { MmdBulletPhysics } from "babylon-mmd/esm/Runtime/Optimized/Physics/mmdBulletPhysics";

import { BoardController, FACES } from "./board";
import "./avatar.css";
import { RinaBoard } from "./boardUi";
import { dotIcon } from "./dotFont";
import { Chat, type RinaState } from "./chat";
import { Motion, MOTION_BONES, type GestureName } from "./motion";
import { EXPRESSION_POSES, POSES, type Euler, type Pose } from "./poses";
import { WindowShape, type ShapeRect } from "./shape";

const MODEL_URLS: Record<string, string> = {
  tokimeki: "rina://app/model/TOKIMEKI%20Runners%20Rina%20SR/TOKIMEKI%20Runners%20Rina.pmx",
  uniforme: "rina://app/model/Nijigasaki%20School%20Uniform/Rina.pmx",
};
// Puntas con física y un hueso de control sin física, medidos respecto a su ancla.
const PROBE_BONES: [string, string][] = [
  ["HairE1_Dyna", "頭"],
  ["LeftHairC1_Dyna", "頭"],
  ["SkirtA1_Dyna", "下半身"],
  ["LeftSkirtD1_Dyna", "下半身"],
  ["TieA2_Dyna", "上半身2"],
  ["TailA1_Dyna", "下半身"],
  ["Head_End", "頭"],
];
// Huesos cuyo recorrido mide la prueba: el cuerpo debe moverse y los pies, no.
const MOTION_PROBE_BONES = ["頭", "上半身2", "左手首", "右手首", "左足首", "右足首"];
const GREET_DELAY_MS = 1500;
const MAX_FRAME_MS = 100;
// La silueta de la ventana solo se ajusta con el cuerpo quieto y el pelo ya asentado.
const SHAPE_SETTLE_S = 0.5;
const POSE_SETTLED = 0.01;
const TARGET_FPS = 60;
// En XWayland, sin fotogramas de WebGL la ventana deja de presentar los cambios de la página y la pantalla se queda atrás.
const BOARD_FPS = 10;
// Velocidad del cambio de pose: mayor es más rápido.
const POSE_SMOOTHING = 5;
// Medidos en el modelo: la antena sobresale del hueso 頭先 y las suelas quedan bajo el origen.
const HEAD_TOP_MARGIN = 0.6;
const FLOOR_Y = -0.8;
// Vista de busto: de la antena al pecho, dejando sitio al subtítulo abajo.
const BUST_DROP_FROM_HEAD = 1.25;
const BUST_VISIBLE_HEIGHT = 9.6;
const SCALE_STEP = 1.15;

interface RinaDebug {
  ready: boolean;
  error: string | null;
  faces(): string[];
  setFace(name: string): void;
  setMouth(name: string | null): void;
  startPhysicsProbe(sway: boolean): void;
  setPose(name: string): void;
  poses(): string[];
  stopPhysicsProbe(): { grados: Record<string, number>; muestras: number };
  gestures(): { name: GestureName; duration: number }[];
  playGesture(name: GestureName, side?: "izquierda" | "derecha"): void;
  holdGesture(name: GestureName | null, time?: number): void;
  setMotionState(state: RinaState | null, mouth: boolean): void;
  startMotionProbe(): void;
  stopMotionProbe(): Record<string, number>;
  focusHead(on: boolean): void;
  stats(): Record<string, unknown>;
  chat: Chat;
  rinaBoard: RinaBoard;
  selectView(view: View): Promise<void>;
  playMotion(name: string): Promise<{ duracion: number; fotogramas: number }>;
}

type View = "busto" | "cuerpo";

interface WindowState {
  debugKeys: boolean;
  outfit: string;
  view: View;
  scale: number;
  pinned: boolean;
}

declare global {
  interface Window {
    __rina?: Partial<RinaDebug>;
    rinaWindow: {
      getState(): Promise<WindowState>;
      setView(view: View): Promise<WindowState>;
      scaleBy(factor: number): Promise<WindowState>;
      togglePin(): Promise<WindowState>;
      setPresent(present: boolean, focus?: boolean): void;
      setBoard(open: boolean): Promise<unknown>;
      setShape(rects: ShapeRect[]): void;
      setOutfit(outfit: string): void;
      openLink(url: string): void;
      moveBy(dx: number, dy: number): void;
      close(): void;
      takeShow(): boolean;
      onShowRequested(listener: () => void): void;
    };
  }
}

function findBone(bones: readonly IMmdRuntimeBone[], name: string): IMmdRuntimeBone {
  const bone = bones.find((candidate) => candidate.name === name);
  if (!bone) throw new Error(`Hueso no encontrado: ${name}`);
  return bone;
}

async function start(): Promise<void> {
  window.__rina = { ready: false, error: null };
  const canvas = document.getElementById("stage") as HTMLCanvasElement;
  const caption = document.getElementById("face") as HTMLElement;

  RegisterPmxLoader();
  RegisterMmdOutlineRenderer();

  const engine = new Engine(
    canvas,
    true,
    { alpha: true, premultipliedAlpha: true, powerPreference: "high-performance", preserveDrawingBuffer: true, stencil: true },
    false,
  );
  engine.setHardwareScalingLevel(1 / window.devicePixelRatio);

  const scene = new Scene(engine);
  scene.clearColor = new Color4(0, 0, 0, 0);
  scene.ambientColor = new Color3(0.5, 0.5, 0.5);

  const light = new DirectionalLight("luz", new Vector3(0.3, -0.8, 1), scene);
  light.intensity = 1;

  const camera = new ArcRotateCamera("camara", -Math.PI / 2, Math.PI / 2, 40, new Vector3(0, 10, 0), scene);
  camera.fov = 0.6;
  camera.minZ = 0.5;

  const wasm = await GetMmdWasmInstance(new MmdWasmInstanceTypeMPR());
  const physics = new MultiPhysicsRuntime(wasm);
  physics.setGravity(new Vector3(0, -98, 0));
  physics.register(scene);

  const runtime = new MmdRuntime(scene, new MmdBulletPhysics(physics));
  runtime.register(scene);

  const loadStart = performance.now();
  const initialState = await window.rinaWindow.getState();
  const container = await LoadAssetContainerAsync(MODEL_URLS[initialState.outfit] ?? MODEL_URLS.tokimeki, scene, {
    pluginOptions: { mmdmodel: { materialBuilder: new MmdStandardMaterialBuilder(), loggingEnabled: true } },
  });
  container.addAllToScene();
  const root = container.rootNodes[0] as MmdMesh;
  const loadMs = performance.now() - loadStart;

  const model = runtime.createMmdModel(root, { materialProxyConstructor: MmdStandardMaterialProxy });
  const board = new BoardController(model.morph);

  const bones = model.runtimeBones;
  const head = findBone(bones, "頭");
  const headTop = findBone(bones, "頭先");

  // El encuadre sale de los huesos: las piezas ocultas del tablero desvían las cajas de las mallas.
  let height = 0;
  const fullTarget = new Vector3();
  let fullRadius = camera.radius;
  const bustTarget = new Vector3();
  let bustRadius = camera.radius;
  let view: View = "busto";
  const applyCamera = (): void => {
    camera.target.copyFrom(view === "busto" ? bustTarget : fullTarget);
    camera.radius = view === "busto" ? bustRadius : fullRadius;
  };
  scene.onAfterRenderObservable.addOnce(() => {
    const top = new Vector3();
    headTop.getWorldTranslationToRef(top);
    height = top.y + HEAD_TOP_MARGIN - FLOOR_Y;
    fullTarget.set(0, FLOOR_Y + height / 2, 0);
    fullRadius = (height * 1.1) / 2 / Math.tan(camera.fov / 2);
    bustTarget.set(0, top.y - BUST_DROP_FROM_HEAD - BUST_VISIBLE_HEIGHT / 2 + 1.6, 0);
    bustRadius = BUST_VISIBLE_HEIGHT / 2 / Math.tan(camera.fov / 2);
    applyCamera();
  });

  const bonesByName = new Map(bones.map((bone) => [bone.name, bone]));
  // Solo se animan los huesos que alguna pose o el reposo usan, para no pisar los demás.
  const animated = new Map<string, { bone: IMmdRuntimeBone; rest: Vector3; rotation: Euler; position: Euler }>();
  const track = (name: string) => {
    const bone = bonesByName.get(name);
    if (bone && !animated.has(name)) {
      animated.set(name, { bone, rest: bone.linkedBone.position.clone(), rotation: [0, 0, 0], position: [0, 0, 0] });
    }
  };
  MOTION_BONES.forEach(track);
  for (const pose of Object.values(POSES)) {
    Object.keys(pose.rotations).forEach(track);
    Object.keys(pose.positions ?? {}).forEach(track);
  }
  let currentPose: Pose = POSES.reposo;
  const offset = (values: Euler | undefined, axis: number): number => values?.[axis] ?? 0;
  const motion = new Motion();
  const tempQuaternion = new Quaternion();

  let probing = false;
  let probeSway = false;
  let probeSamples = 0;
  // Cada traje tiene sus piezas: las que no existan en este se omiten.
  const probes = PROBE_BONES.filter(([name]) => bones.some((bone) => bone.name === name)).map(([name, anchor]) => ({
    name,
    bone: findBone(bones, name),
    anchor: findBone(bones, anchor),
    reference: null as Quaternion | null,
    maxAngle: 0,
  }));
  const probeBoneMatrix = new Matrix();
  const probeAnchorMatrix = new Matrix();
  const probeHead = new Vector3();
  let motionProbe: { bone: IMmdRuntimeBone; low: Vector3; high: Vector3 }[] | null = null;
  const probePoint = new Vector3();

  let time = 0;
  let nextBlink = 2.5;
  let blinkUntil = 0;
  let rinaState: RinaState = "idle";
  // Solo para las pruebas: sin backend, el chat devuelve el estado a «idle» al reintentar la conexión.
  let forcedState: RinaState | null = null;
  let bodyMovedAt = 0;
  let chat: Chat | null = null;
  let present = true;
  // Con el tablero abierto el modelo no se ve, pero sigue dibujándose despacio (ver BOARD_FPS).
  let modelVisible = true;

  // Va primero para que el runtime y la física vean la pose de este fotograma.
  scene.onBeforeAnimationsObservable.add(
    () => {
      const delta = Math.min(engine.getDeltaTime() / 1000, 0.1);
      time += delta;

      const motionState = forcedState ?? rinaState;
      const listening = document.body.classList.contains("listening");
      const frame = motion.update(delta, motionState, listening);
      let moving = motionState !== "idle" || listening || !motion.calm() || (probing && probeSway);
      if (probing && probeSway) frame.position["グルーブ"][0] = Math.sin(time * 4) * 1.2;

      const blend = 1 - Math.exp(-delta * POSE_SMOOTHING);
      for (const [name, state] of animated) {
        const rotationTarget = currentPose.rotations[name];
        const positionTarget = currentPose.positions?.[name];
        for (let axis = 0; axis < 3; axis++) {
          const turn = offset(rotationTarget, axis) - state.rotation[axis];
          const shift = offset(positionTarget, axis) - state.position[axis];
          state.rotation[axis] += turn * blend;
          state.position[axis] += shift * blend;
          if (Math.abs(turn) > POSE_SETTLED || Math.abs(shift) > POSE_SETTLED) moving = true;
        }
        Quaternion.FromEulerAnglesToRef(
          state.rotation[0] + offset(frame.rotation[name], 0),
          state.rotation[1] + offset(frame.rotation[name], 1),
          state.rotation[2] + offset(frame.rotation[name], 2),
          tempQuaternion,
        );
        state.bone.linkedBone.rotationQuaternion.copyFrom(tempQuaternion);
        state.bone.linkedBone.position.set(
          state.rest.x + state.position[0] + offset(frame.position[name], 0),
          state.rest.y + state.position[1] + offset(frame.position[name], 1),
          state.rest.z + state.position[2] + offset(frame.position[name], 2),
        );
      }

      if (moving) bodyMovedAt = time;

      if (time > nextBlink) {
        board.setBlink(true);
        blinkUntil = time + 0.11;
        nextBlink = time + 2.2 + Math.random() * 3.5;
      } else if (blinkUntil && time > blinkUntil) {
        board.setBlink(false);
        blinkUntil = 0;
      }

      chat?.update();
    },
    undefined,
    true,
  );

  scene.onAfterRenderObservable.add(() => {
    for (const item of motionProbe ?? []) {
      item.bone.getWorldTranslationToRef(probePoint);
      Vector3.CheckExtends(probePoint, item.low, item.high);
    }
    if (!probing) return;
    // Ángulo entre la pieza y su ancla: si no hay balanceo, se mantiene constante.
    for (const probe of probes) {
      probe.bone.getWorldMatrixToRef(probeBoneMatrix);
      probe.anchor.getWorldMatrixToRef(probeAnchorMatrix);
      const relative = Quaternion.Inverse(Quaternion.FromRotationMatrix(probeAnchorMatrix.getRotationMatrix())).multiply(
        Quaternion.FromRotationMatrix(probeBoneMatrix.getRotationMatrix()),
      );
      if (!probe.reference) probe.reference = relative;
      const dot = Math.min(1, Math.abs(Quaternion.Dot(probe.reference, relative)));
      probe.maxAngle = Math.max(probe.maxAngle, 2 * Math.acos(dot));
    }
    probeSamples++;
  });

  const faceNames = Object.keys(FACES);
  const setFace = (name: string): void => {
    const face = FACES[name];
    if (!face) throw new Error(`Cara desconocida: ${name}`);
    board.setFace(face);
  };
  setFace("neutral");
  const poseNames = Object.keys(POSES);
  const setPose = (name: string): void => {
    const pose = POSES[name];
    if (!pose) throw new Error(`Pose desconocida: ${name}`);
    currentPose = pose;
    setFace(pose.face ?? "neutral");
  };

  const rinaBoard = new RinaBoard({
    setBoard: (open) => window.rinaWindow.setBoard(open),
    moveBy: (dx, dy) => window.rinaWindow.moveBy(dx, dy),
    openLink: (url) => window.rinaWindow.openLink(url),
    send: (text) => chat?.send(text),
    request: (message) => chat?.request(message),
    holdToTalk: (button) => chat?.holdToTalk(button),
    changed: (open) => chat?.boardChanged(open),
    modelVisible(visible) {
      modelVisible = visible;
    },
  });
  (document.getElementById("board-open") as HTMLButtonElement).onclick = () => void rinaBoard.open();
  (document.getElementById("quiet") as HTMLButtonElement).onclick = () => chat?.toggleQuiet();
  (document.getElementById("outfit") as HTMLButtonElement).onclick = () => window.rinaWindow.setOutfit(initialState.outfit === "uniforme" ? "tokimeki" : "uniforme");

  chat = new Chat(
    {
      setState(state) {
        rinaState = state;
      },
      setExpression(name) {
        rinaBoard.setExpression(name);
        setFace(FACES[name] ? name : "neutral");
        currentPose = POSES[EXPRESSION_POSES[name] ?? "reposo"];
        motion.react(name, document.body.classList.contains("listening"));
      },
      setSpeechMouth(name) {
        rinaBoard.setTalking(name !== null && name !== "ん");
        motion.setMouth(name !== null && name !== "ん");
        board.setSpeechMouth(name);
      },
      setPresent(next, focus) {
        present = next;
        window.rinaWindow.setPresent(next, focus);
      },
      setOutfit: (outfit) => window.rinaWindow.setOutfit(outfit),
    },
    {
      es: document.getElementById("es") as HTMLElement,
      ja: document.getElementById("ja") as HTMLElement,
      panel: document.getElementById("subtitle") as HTMLElement,
      input: document.getElementById("input") as HTMLInputElement,
    },
    rinaBoard,
  );

  const vmdLoader = new VmdLoader(scene);
  vmdLoader.loggingEnabled = true;
  const playMotion = async (name: string) => {
    const animation = await vmdLoader.loadAsync(name, `rina://app/motions/${name}.vmd`);
    const handle = model.createRuntimeAnimation(animation);
    motion.setMuted(true);
    model.setRuntimeAnimation(handle);
    await runtime.seekAnimation(0, true);
    const finished = new Promise<void>((resolve) => runtime.onPauseAnimationObservable.addOnce(() => resolve()));
    await runtime.playAnimation();
    await finished;
    model.setRuntimeAnimation(null);
    model.destroyRuntimeAnimation(handle);
    motion.setMuted(false);
    board.refresh();
    return { duracion: animation.endFrame / 30, fotogramas: animation.endFrame };
  };

  // Teclas de prueba: números para caras, P para poses, M para el VMD y F para la física. Con RINA_DEBUG_KEYS=1;
  // si no, una «p» escrita sin el foco en el cuadro de texto cambiaba la pose y dejaba su nombre encima de Rina.
  window.addEventListener("keydown", (event) => {
    if (!initialState.debugKeys || event.target instanceof HTMLInputElement) return;
    if (event.key === "p") {
      const index = poseNames.findIndex((name) => POSES[name] === currentPose);
      const next = poseNames[(index + 1) % poseNames.length];
      setPose(next);
      caption.textContent = next;
    } else if (event.key === "m") {
      void playMotion("prueba_saludo");
    } else if (event.key === "f") {
      probing = !probing;
      probeSway = probing;
      caption.textContent = probing ? "física" : "";
    } else if (/^[0-9]$/.test(event.key)) {
      const name = faceNames[Number(event.key)];
      if (name) {
        setFace(name);
        caption.textContent = name;
      }
    }
  });

  // Controles de la ventana.
  for (const [id, icon] of [["board-open", "board"], ["quiet", "quiet"], ["outfit", "outfit"], ["larger", "plus"], ["smaller", "minus"], ["pin", "pin"], ["close", "close"]]) {
    (document.getElementById(id) as HTMLElement).append(dotIcon(icon, 2));
  }
  const viewButton = document.getElementById("view") as HTMLButtonElement;
  const pinButton = document.getElementById("pin") as HTMLButtonElement;
  const showWindowState = (state: WindowState): void => {
    view = state.view;
    document.body.dataset.view = view;
    const viewLabel = view === "busto" ? "Ver cuerpo entero" : "Ver busto";
    viewButton.replaceChildren(dotIcon(view === "busto" ? "body" : "bust", 2));
    viewButton.title = viewLabel;
    viewButton.setAttribute("aria-label", viewLabel);
    pinButton.setAttribute("aria-pressed", String(state.pinned));
    pinButton.title = state.pinned ? "Siempre visible: activado" : "Siempre visible: desactivado";
    applyCamera();
  };
  const selectView = async (next: View): Promise<void> => showWindowState(await window.rinaWindow.setView(next));
  viewButton.onclick = () => void selectView(view === "busto" ? "cuerpo" : "busto");
  (document.getElementById("smaller") as HTMLButtonElement).onclick = () => void window.rinaWindow.scaleBy(1 / SCALE_STEP).then(showWindowState);
  (document.getElementById("larger") as HTMLButtonElement).onclick = () => void window.rinaWindow.scaleBy(SCALE_STEP).then(showWindowState);
  pinButton.onclick = () => void window.rinaWindow.togglePin().then(showWindowState);
  (document.getElementById("close") as HTMLButtonElement).onclick = () => window.rinaWindow.close();
  showWindowState(await window.rinaWindow.getState());

  // Arrastrar a Rina mueve la ventana. Se hace aquí porque las zonas de arrastre del sistema ocultan el cursor a la página.
  canvas.addEventListener("pointerdown", (event) => {
    canvas.setPointerCapture(event.pointerId);
    let lastX = event.screenX;
    let lastY = event.screenY;
    const onMove = (move: PointerEvent): void => {
      window.rinaWindow.moveBy(move.screenX - lastX, move.screenY - lastY);
      lastX = move.screenX;
      lastY = move.screenY;
    };
    const onEnd = (): void => {
      canvas.removeEventListener("pointermove", onMove);
      canvas.removeEventListener("pointerup", onEnd);
      canvas.removeEventListener("pointercancel", onEnd);
    };
    canvas.addEventListener("pointermove", onMove);
    canvas.addEventListener("pointerup", onEnd);
    canvas.addEventListener("pointercancel", onEnd);
  });

  const shape = new WindowShape(engine._gl as WebGL2RenderingContext, (rects) => window.rinaWindow.setShape(rects), () => modelVisible && time - bodyMovedAt > SHAPE_SETTLE_S);
  let lastFrame = 0;
  let renderedFrames = 0;
  // Babylon mide el tiempo entre vueltas del bucle, no entre dibujos: en una pantalla de 165 Hz con límite de 60 FPS,
  // el reposo, la física y los VMD iban al 36 % de su velocidad. Todos leen este valor.
  let frameMs = 0;
  engine.getDeltaTime = () => frameMs;
  engine.runRenderLoop(() => {
    if (!present) return; // En modo juego no gasta GPU.
    const now = performance.now();
    if (now - lastFrame < 1000 / (modelVisible ? TARGET_FPS : BOARD_FPS) - 1) return;
    frameMs = Math.min(now - lastFrame, MAX_FRAME_MS);
    lastFrame = now;
    renderedFrames++;
    scene.render();
    shape.afterRender(now);
  });
  window.addEventListener("resize", () => engine.resize());
  window.setTimeout(() => {
    if (present) motion.play("saludo");
  }, GREET_DELAY_MS);

  const gl = engine._gl as WebGL2RenderingContext;
  const debugInfo = gl.getExtension("WEBGL_debug_renderer_info");
  Object.assign(window.__rina, {
    faces: () => faceNames,
    setFace,
    setMouth: (name: string | null) => board.setMouth(name),
    poses: () => poseNames,
    setPose,
    chat,
    rinaBoard,
    playMotion,
    selectView,
    renderedFrames: () => renderedFrames,
    startPhysicsProbe(sway: boolean) {
      probeSway = sway;
      for (const probe of probes) {
        probe.reference = null;
        probe.maxAngle = 0;
      }
      probeSamples = 0;
      probing = true;
    },
    stopPhysicsProbe() {
      probing = false;
      const grados = Object.fromEntries(
        probes.map((probe) => [probe.name, Number(((probe.maxAngle * 180) / Math.PI).toFixed(1))]),
      );
      return { grados, muestras: probeSamples };
    },
    focusHead(on: boolean) {
      head.getWorldTranslationToRef(probeHead);
      if (on) {
        camera.target.copyFrom(probeHead.add(new Vector3(0, 0.35, 0)));
        camera.radius = 8.5;
      } else {
        applyCamera();
      }
      caption.style.display = on ? "none" : "";
    },
    gestures: () => motion.gestureNames().map((name) => ({ name, duration: motion.gestureDuration(name) })),
    playGesture: (name: GestureName, side?: "izquierda" | "derecha") => motion.play(name, side ?? "izquierda"),
    holdGesture: (name: GestureName | null, at?: number) => motion.hold(name, at),
    setMotionState(state: RinaState | null, mouth: boolean) {
      forcedState = state;
      motion.setMouth(mouth);
    },
    startMotionProbe() {
      motionProbe = MOTION_PROBE_BONES.map((name) => ({
        bone: findBone(bones, name),
        low: new Vector3(Infinity, Infinity, Infinity),
        high: new Vector3(-Infinity, -Infinity, -Infinity),
      }));
    },
    stopMotionProbe() {
      const measured = (motionProbe ?? []).map(({ bone, low, high }) => [bone.name, Number(high.subtract(low).length().toFixed(2))]);
      motionProbe = null;
      return Object.fromEntries(measured);
    },
    stats: () => ({
      fps: Math.round(engine.getFps()),
      gpu: debugInfo ? gl.getParameter(debugInfo.UNMASKED_RENDERER_WEBGL) : "desconocida",
      webgl: engine.webGLVersion,
      cargaMs: Math.round(loadMs),
      huesos: bones.length,
      materiales: scene.materials.length,
      malla: scene.meshes.length,
      altura: Number(height.toFixed(2)),
      cuerposRigidos: model.rigidBodyStates.length,
      lienzo: [canvas.width, canvas.height],
    }),
    ready: true,
  });
}

start().catch((error: unknown) => {
  const message = error instanceof Error ? `${error.message}\n${error.stack}` : String(error);
  console.error(message);
  window.__rina = { ...window.__rina, error: message };
});
